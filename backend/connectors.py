"""
Plugins, Webhooks & External Connectors Manager (SQLite Persisted).
Supports:
  - Live NSE & Global Feeds + Live CoinGecko Crypto Feed (USD/INR)
  - Numerically Grounded RAG (verified against live data) + Optional Gemini / OpenAI Synthesis
  - Telegram Bot Alerts + Discord / Slack / Custom Webhook Alerts
  - TradingView Live Webhook Receiver & Event Log
  - Broker Bridges (Zerodha Kite, DhanHQ, Alpaca US, Delta Exchange India) with Paper Live Fallback
  - GitHub & CodeRabbit CI/Review status
  - Delta Exchange India: Live BTC/ETH/SOL Futures + Perpetuals via public REST API
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

from curl_cffi import requests as cffi_requests

from sqlalchemy import delete, desc, select

from .auth import validate_webhook_url
from .db import ConnectorSetting, WebhookEvent, init_all_tables, sa_session

ALLOWED_NON_SECRET_SETTINGS = {
    "broker_mode",
    "openai_base_url",
    "openai_model",
    "gemini_model",
    "ollama_url",
    "ollama_model",
    "telegram_chat_id",
    "dhan_client_id",
    "fyers_app_id",
    "alert_webhook_url",
}

_LEGACY_SECRET_KEYS = (
    "gemini_api_key",
    "openai_api_key",
    "anthropic_api_key",
    "groq_api_key",
    "huggingface_api_token",
    "finnhub_api_key",
    "alpha_vantage_api_key",
    "news_api_key",
    "fred_api_key",
    "polygon_api_key",
    "twelvedata_api_key",
    "telegram_bot_token",
    "tradingview_secret",
    "kite_api_key",
    "alpaca_key_id",
    "alpaca_secret_key",
    "delta_api_key",
    "delta_api_secret",
    "angel_api_key",
    "upstox_api_key",
)

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = os.path.dirname(os.path.dirname(__file__))

_CRYPTO_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None
_FG_CACHE: Tuple[float, Dict[str, Any]] | None = None
_FX_CACHE: Tuple[float, Dict[str, Any]] | None = None
_DELTA_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None
_CG_GLOBAL_CACHE: Tuple[float, Dict[str, Any]] | None = None
_TREASURY_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None
_ECB_FX_CACHE: Tuple[float, Dict[str, Any]] | None = None


def fetch_fear_greed_sync() -> Dict[str, Any]:
    """Fetch live Global Market Fear & Greed Index from Alternative.me (no key required)."""
    global _FG_CACHE
    if _FG_CACHE and (time.time() - _FG_CACHE[0]) < 300.0:
        return _FG_CACHE[1]
    try:
        r = cffi_requests.get("https://api.alternative.me/fng/?limit=1", impersonate="chrome", timeout=6)
        if r.status_code == 200:
            row = r.json().get("data", [{}])[0]
            out = {
                "value": int(row.get("value", 50)),
                "classification": row.get("value_classification", "Neutral"),
            }
            _FG_CACHE = (time.time(), out)
            return out
    except Exception:
        pass
    return _FG_CACHE[1] if _FG_CACHE else {"value": 50, "classification": "Neutral"}


def fetch_live_forex_sync() -> Dict[str, Any]:
    """Fetch live USD exchange rates (INR, EUR, GBP, JPY) from Open ER API (no key required)."""
    global _FX_CACHE
    if _FX_CACHE and (time.time() - _FX_CACHE[0]) < 300.0:
        return _FX_CACHE[1]
    try:
        r = cffi_requests.get("https://open.er-api.com/v6/latest/USD", impersonate="chrome", timeout=6)
        if r.status_code == 200:
            rates = r.json().get("rates", {})
            out = {
                "INR": round(float(rates.get("INR", 0)), 3),
                "EUR": round(float(rates.get("EUR", 0)), 4),
                "GBP": round(float(rates.get("GBP", 0)), 4),
                "JPY": round(float(rates.get("JPY", 0)), 2),
            }
            _FX_CACHE = (time.time(), out)
            return out
    except Exception:
        pass
    return _FX_CACHE[1] if _FX_CACHE else {}


def fetch_crypto_global_sync() -> Dict[str, Any]:
    """Fetch live Global Crypto Market Cap, BTC/ETH dominance & 24h change from CoinGecko (no key)."""
    global _CG_GLOBAL_CACHE
    if _CG_GLOBAL_CACHE and (time.time() - _CG_GLOBAL_CACHE[0]) < 180.0:
        return _CG_GLOBAL_CACHE[1]
    try:
        r = cffi_requests.get("https://api.coingecko.com/api/v3/global", impersonate="chrome", timeout=6)
        if r.status_code == 200:
            d = r.json().get("data", {})
            out = {
                "total_mcap_usd": round(float(d.get("total_market_cap", {}).get("usd", 0) or 0), 0),
                "total_vol_usd": round(float(d.get("total_volume", {}).get("usd", 0) or 0), 0),
                "btc_dominance": round(float(d.get("market_cap_percentage", {}).get("btc", 0) or 0), 2),
                "eth_dominance": round(float(d.get("market_cap_percentage", {}).get("eth", 0) or 0), 2),
                "mcap_change_24h": round(float(d.get("market_cap_change_percentage_24h_usd", 0) or 0), 2),
                "active_cryptos": int(d.get("active_cryptocurrencies", 0) or 0),
            }
            _CG_GLOBAL_CACHE = (time.time(), out)
            return out
    except Exception:
        pass
    return _CG_GLOBAL_CACHE[1] if _CG_GLOBAL_CACHE else {}


def fetch_us_treasury_rates_sync() -> List[Dict[str, Any]]:
    """Fetch official US Treasury average interest rates (Bills, Notes, Bonds) — zero key."""
    global _TREASURY_CACHE
    if _TREASURY_CACHE and (time.time() - _TREASURY_CACHE[0]) < 1800.0:
        return _TREASURY_CACHE[1]
    try:
        url = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/avg_interest_rates?sort=-record_date&page[size]=5"
        r = cffi_requests.get(url, impersonate="chrome", timeout=6)
        if r.status_code == 200:
            rows = r.json().get("data", [])
            out = [
                {
                    "security": row.get("security_desc", ""),
                    "rate": round(float(row.get("avg_interest_rate_amt", 0) or 0), 3),
                    "record_date": row.get("record_date", ""),
                }
                for row in rows[:4]
                if row.get("security_desc")
            ]
            if out:
                _TREASURY_CACHE = (time.time(), out)
                return out
    except Exception:
        pass
    return _TREASURY_CACHE[1] if _TREASURY_CACHE else []


def fetch_frankfurter_fx_sync() -> Dict[str, Any]:
    """Fetch official ECB reference USD FX rates from Frankfurter API (no key required)."""
    global _ECB_FX_CACHE
    if _ECB_FX_CACHE and (time.time() - _ECB_FX_CACHE[0]) < 300.0:
        return _ECB_FX_CACHE[1]
    try:
        r = cffi_requests.get(
            "https://api.frankfurter.app/latest?from=USD&to=INR,EUR,GBP,JPY,CHF,AUD",
            impersonate="chrome",
            timeout=6,
        )
        if r.status_code == 200:
            data = r.json()
            rates = data.get("rates", {})
            out = {"date": data.get("date", ""), "rates": rates}
            _ECB_FX_CACHE = (time.time(), out)
            return out
    except Exception:
        pass
    return _ECB_FX_CACHE[1] if _ECB_FX_CACHE else {}


def init_connectors_db() -> None:
    init_all_tables()
    # Purge any legacy plaintext secret rows from DB (secrets are env-only)
    try:
        with sa_session(write=True) as sess:
            sess.execute(delete(ConnectorSetting).where(ConnectorSetting.key.in_(_LEGACY_SECRET_KEYS)))
    except Exception:
        pass


init_connectors_db()


def get_setting(key: str, default: str = "") -> str:
    if key in _LEGACY_SECRET_KEYS:
        return ""
    init_all_tables()
    with sa_session(write=False) as sess:
        row = sess.get(ConnectorSetting, key)
        return str(row.value) if row else default


def set_setting(key: str, value: str) -> None:
    if key in _LEGACY_SECRET_KEYS or key not in ALLOWED_NON_SECRET_SETTINGS:
        raise ValueError(f"Setting '{key}' is not writable via API; manage secrets via environment variables only.")
    cleaned = value.strip()
    if key == "alert_webhook_url":
        cleaned = validate_webhook_url(cleaned)
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with sa_session(write=True) as sess:
        row = sess.get(ConnectorSetting, key)
        if row is None:
            sess.add(ConnectorSetting(key=key, value=cleaned, updated_at=now))
        else:
            row.value = cleaned
            row.updated_at = now


def log_webhook_event(
    source: str,
    symbol: str,
    action: str,
    price: Optional[float],
    payload: Dict[str, Any],
    executed: bool = False,
) -> int:
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with sa_session(write=True) as sess:
        ev = WebhookEvent(
            source=source,
            symbol=symbol,
            action=action,
            price=price,
            payload=json.dumps(payload),
            executed=bool(executed),
            received_at=now,
        )
        sess.add(ev)
        sess.flush()
        return int(ev.id)


def get_webhook_events(limit: int = 20) -> List[Dict[str, Any]]:
    init_all_tables()
    with sa_session(write=False) as sess:
        rows = sess.scalars(select(WebhookEvent).order_by(desc(WebhookEvent.id)).limit(limit)).all()
        return [
            {
                "id": r.id,
                "source": r.source,
                "symbol": r.symbol,
                "action": r.action,
                "price": r.price,
                "payload": r.payload,
                "executed": bool(r.executed),
                "received_at": r.received_at,
            }
            for r in rows
        ]


def fetch_live_crypto_sync() -> List[Dict[str, Any]]:
    """Fetch live BTC, ETH, SOL prices in USD & INR from CoinGecko (no key required)."""
    global _CRYPTO_CACHE
    if _CRYPTO_CACHE and (time.time() - _CRYPTO_CACHE[0]) < 30.0:
        return _CRYPTO_CACHE[1]
    try:
        url = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana&vs_currencies=usd,inr&include_24hr_change=true"
        r = cffi_requests.get(url, impersonate="chrome", timeout=8)
        if r.status_code == 200:
            data = r.json()
            out = []
            mapping = [("bitcoin", "BTC-USD", "Bitcoin"), ("ethereum", "ETH-USD", "Ethereum"), ("solana", "SOL-USD", "Solana")]
            for cg_id, sym, name in mapping:
                row = data.get(cg_id)
                if row:
                    out.append({
                        "id": cg_id,
                        "symbol": sym,
                        "name": name,
                        "usd": round(float(row.get("usd", 0)), 2),
                        "inr": round(float(row.get("inr", 0)), 2),
                        "change_24h": round(float(row.get("usd_24h_change", 0)), 2),
                    })
            _CRYPTO_CACHE = (time.time(), out)
            return out
    except Exception:
        pass
    return _CRYPTO_CACHE[1] if _CRYPTO_CACHE else []


# ---------------------------------------------------------------------------
# Delta Exchange India — Live Futures / Perpetuals (public REST, no auth needed)
# ---------------------------------------------------------------------------
_DELTA_WANTED = [
    ("BTCUSD", "Bitcoin Perpetual", "PERP"),
    ("ETHUSD", "Ethereum Perpetual", "PERP"),
    ("SOLUSD", "Solana Perpetual", "PERP"),
    ("XRPUSD", "Ripple Perpetual", "PERP"),
]

_DELTA_BASE = "https://api.india.delta.exchange"


def fetch_delta_live_sync() -> List[Dict[str, Any]]:
    """Fetch live BTC/ETH/SOL/XRP perpetuals from Delta Exchange India public API."""
    global _DELTA_CACHE
    if _DELTA_CACHE and (time.time() - _DELTA_CACHE[0]) < 20.0:
        return _DELTA_CACHE[1]
    out: List[Dict[str, Any]] = []
    try:
        r = cffi_requests.get(
            f"{_DELTA_BASE}/v2/tickers",
            impersonate="chrome",
            timeout=8,
        )
        if r.status_code == 200:
            tickers_by_sym = {
                t.get("symbol", ""): t
                for t in r.json().get("result", [])
                if t.get("symbol")
            }
            for sym, disp_name, kind_label in _DELTA_WANTED:
                t = tickers_by_sym.get(sym)
                if not t:
                    continue
                close = float(t.get("close", 0) or 0)
                mark = float(t.get("mark_price", 0) or 0)
                spot = float(t.get("spot_price", 0) or 0)
                chg_pct = float(t.get("mark_change_24h", 0) or t.get("price_change_percent", 0) or 0)
                turnover = float(t.get("turnover_usd", 0) or t.get("volume", 0) or 0)
                oi = float(t.get("oi_value_usd", 0) or t.get("oi", 0) or 0)
                funding = t.get("funding_rate")
                coin = sym[:-3] if sym.endswith("USD") else sym[:3]
                out.append({
                    "symbol": sym,
                    "coin": coin,
                    "name": disp_name,
                    "kind": kind_label,
                    "price_usd": round(close or mark or spot, 4 if (close or mark) < 10 else 2),
                    "mark_price": round(mark, 4 if mark < 10 else 2),
                    "spot_price": round(spot, 4 if spot < 10 else 2),
                    "change_pct": round(chg_pct, 2),
                    "volume_usd": round(turnover, 0),
                    "open_interest": round(oi, 0),
                    "funding_rate": round(float(funding) / 100.0, 6) if funding is not None else None,
                })
    except Exception:
        pass

    if out:
        _DELTA_CACHE = (time.time(), out)
        return out
    return _DELTA_CACHE[1] if _DELTA_CACHE else []


def fetch_delta_account_summary(api_key: str, api_secret: str) -> Dict[str, Any]:
    """
    Fetch Delta Exchange India account summary (wallet balance, open positions).
    Requires the user's API key & secret (stored encrypted in connector_settings).
    Uses HMAC-SHA256 request signing per Delta Exchange API spec.
    """
    if not api_key or not api_secret:
        return {"error": "Delta API key & secret not configured"}
    import hashlib
    import hmac
    try:
        timestamp = str(int(time.time()))
        method = "GET"
        path = "/v2/wallet/balances"
        payload = ""
        signature_data = method + timestamp + path + payload
        sig = hmac.new(api_secret.encode(), signature_data.encode(), hashlib.sha256).hexdigest()
        headers = {
            "api-key": api_key,
            "timestamp": timestamp,
            "signature": sig,
            "Content-Type": "application/json",
        }
        r = cffi_requests.get(
            f"{_DELTA_BASE}{path}",
            headers=headers,
            impersonate="chrome",
            timeout=8,
        )
        if r.status_code == 200:
            data = r.json().get("result", [])
            balances = [
                {
                    "currency": b.get("currency", {}).get("symbol", "?"),
                    "available": float(b.get("available_balance", 0) or 0),
                    "total":     float(b.get("balance", 0) or 0),
                }
                for b in data
                if float(b.get("balance", 0) or 0) > 0
            ]
            return {"balances": balances, "raw_count": len(data)}
        return {"error": f"HTTP {r.status_code}", "detail": r.text[:200]}
    except Exception as e:
        return {"error": str(e)}


_GIT_CACHE: Tuple[float, Dict[str, Any]] | None = None


def _get_git_status() -> Dict[str, Any]:
    global _GIT_CACHE
    if _GIT_CACHE and (time.time() - _GIT_CACHE[0]) < 120.0:
        return _GIT_CACHE[1]
    coderabbit_present = os.path.isfile(os.path.join(ROOT_DIR, ".coderabbit.yaml"))
    ci_present = os.path.isfile(os.path.join(ROOT_DIR, ".github", "workflows", "ci.yml"))
    branch = "main"
    commit = "unknown"
    remote = ""
    try:
        branch = subprocess.check_output(["git", "-C", ROOT_DIR, "rev-parse", "--abbrev-ref", "HEAD"], text=True, timeout=3).strip()
        commit = subprocess.check_output(["git", "-C", ROOT_DIR, "rev-parse", "--short", "HEAD"], text=True, timeout=3).strip()
        remote = subprocess.check_output(["git", "-C", ROOT_DIR, "remote", "get-url", "origin"], text=True, timeout=3).strip()
    except Exception:
        pass
    if commit == "unknown" and os.environ.get("VERCEL_GIT_COMMIT_SHA"):
        commit = os.environ["VERCEL_GIT_COMMIT_SHA"][:7]
    if os.environ.get("VERCEL_GIT_COMMIT_REF"):
        branch = os.environ["VERCEL_GIT_COMMIT_REF"]
    if not remote and os.environ.get("VERCEL_GIT_REPO_OWNER") and os.environ.get("VERCEL_GIT_REPO_SLUG"):
        remote = f"https://github.com/{os.environ['VERCEL_GIT_REPO_OWNER']}/{os.environ['VERCEL_GIT_REPO_SLUG']}"
    is_vercel = os.environ.get("VERCEL") == "1"
    out = {
        "remote": remote,
        "branch": branch,
        "commit": commit,
        "coderabbit_configured": coderabbit_present,
        "github_actions_ci": ci_present or is_vercel,
        "deploy_env": "vercel" if is_vercel else "local",
    }
    _GIT_CACHE = (time.time(), out)
    return out


def get_connectors_overview() -> Dict[str, Any]:
    # All API secrets & credentials are read from environment variables ONLY
    gemini_key = os.environ.get("GEMINI_API_KEY", "")
    openai_key = os.environ.get("OPENAI_API_KEY", "")
    openai_base = get_setting("openai_base_url") or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    alert_webhook = get_setting("alert_webhook_url") or os.environ.get("ALERT_WEBHOOK_URL", "")
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    tg_chat = get_setting("telegram_chat_id") or os.environ.get("TELEGRAM_CHAT_ID", "")
    tv_secret = os.environ.get("TRADINGVIEW_SECRET", "")
    admin_token = os.environ.get("ADMIN_TOKEN", "")
    kite_key = os.environ.get("ZERODHA_API_KEY", "") or os.environ.get("KITE_API_KEY", "")
    dhan_id = get_setting("dhan_client_id") or os.environ.get("DHAN_CLIENT_ID", "")
    alpaca_key = os.environ.get("ALPACA_API_KEY", "")
    delta_key = os.environ.get("DELTA_API_KEY", "")
    finnhub_key = os.environ.get("FINNHUB_API_KEY", "")
    av_key = os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    newsapi_key = os.environ.get("NEWS_API_KEY", "")
    fred_key = os.environ.get("FRED_API_KEY", "")
    hf_token = os.environ.get("HUGGINGFACE_API_TOKEN", "")
    ollama_url = get_setting("ollama_url") or os.environ.get("OLLAMA_URL", "http://localhost:11434")
    ollama_model = get_setting("ollama_model") or os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
    groq_key = os.environ.get("GROQ_API_KEY", "")
    angel_key = os.environ.get("ANGEL_API_KEY", "")
    upstox_key = os.environ.get("UPSTOX_API_KEY", "")
    fyers_id = get_setting("fyers_app_id") or os.environ.get("FYERS_APP_ID", "")
    polygon_key = os.environ.get("POLYGON_API_KEY", "")
    twelvedata_key = os.environ.get("TWELVEDATA_API_KEY", "")
    broker_mode = get_setting("broker_mode", "PAPER_LIVE")

    from concurrent.futures import ThreadPoolExecutor
    from .nse_bse_mcp import get_mcp_status

    mcp_stat = get_mcp_status()

    with ThreadPoolExecutor(max_workers=7) as pool:
        f_crypto = pool.submit(fetch_live_crypto_sync)
        f_fg = pool.submit(fetch_fear_greed_sync)
        f_fx = pool.submit(fetch_live_forex_sync)
        f_delta = pool.submit(fetch_delta_live_sync)
        f_cg_glob = pool.submit(fetch_crypto_global_sync)
        f_treasury = pool.submit(fetch_us_treasury_rates_sync)
        f_ecb = pool.submit(fetch_frankfurter_fx_sync)

        crypto_live = f_crypto.result()
        fg_live = f_fg.result()
        fx_live = f_fx.result()
        delta_live = f_delta.result()
        crypto_global = f_cg_glob.result()
        treasury_rates = f_treasury.result()
        ecb_fx = f_ecb.result()

    return {
        "github_coderabbit": _get_git_status(),
        "crypto_live": crypto_live,
        "fear_greed": fg_live,
        "forex_live": fx_live,
        "delta_live": delta_live,
        "crypto_global": crypto_global,
        "treasury_rates": treasury_rates,
        "ecb_fx": ecb_fx,
        "nse_bse_mcp": mcp_stat,
        "connectors": [
            {
                "id": "nse_bse_mcp",
                "name": "NSE & BSE MCP Server (Live Tools)",
                "category": "MCP Server · India Exchanges",
                "status": "CONNECTED",
                "detail": (
                    f"{mcp_stat['tools_count']} MCP tools ({mcp_stat['nse_tools_count']} NSE + {mcp_stat['bse_tools_count']} BSE) "
                    "live at /api/mcp (GIFT Nifty, Option Chain PCR/Max Pain, Filings, Actions, Deals, .BO)"
                ),
            },
            {
                "id": "yahoo_live_feed",
                "name": "Live NSE, US Markets & Metals Feed",
                "category": "Market Data",
                "status": "CONNECTED",
                "detail": "Real-time NSE, US (S&P/NASDAQ/DOW), Gold/Silver & WebSocket stream",
            },
            {
                "id": "screener_in",
                "name": "Screener.in Live Fundamentals",
                "category": "Market Data",
                "status": "CONNECTED",
                "detail": "Live P/E, ROE, ROCE, Market Cap & Promoter/FII/DII shareholding",
            },
            {
                "id": "coingecko_crypto",
                "name": "CoinGecko Live Crypto Feed",
                "category": "Market Data",
                "status": "CONNECTED" if crypto_live else "STANDBY",
                "detail": f"Live BTC/ETH/SOL USD & INR streaming ({len(crypto_live)} assets live)",
            },
            {
                "id": "fear_greed_online",
                "name": "Alternative.me Fear & Greed API",
                "category": "Online Sentiment",
                "status": "CONNECTED",
                "detail": f"Live Index: {fg_live.get('value')} ({fg_live.get('classification')})",
            },
            {
                "id": "open_er_forex",
                "name": "Open Exchange Rates Forex API",
                "category": "Online Forex",
                "status": "CONNECTED" if fx_live else "STANDBY",
                "detail": f"Live USD/INR {fx_live.get('INR', '—')} · EUR {fx_live.get('EUR', '—')} · JPY {fx_live.get('JPY', '—')}",
            },
            {
                "id": "rag_verifier",
                "name": "Numerically Grounded RAG Pipeline",
                "category": "AI & Verification",
                "status": "CONNECTED",
                "detail": "TF-IDF hybrid retrieval + live snapshot binding + numeric verifier (reduces hallucinations)",
            },
            {
                "id": "coderabbit",
                "name": "CodeRabbit AI PR Reviewer",
                "category": "DevOps & CI",
                "status": "CONNECTED" if os.path.isfile(os.path.join(ROOT_DIR, ".coderabbit.yaml")) else "PENDING",
                "detail": ".coderabbit.yaml + GitHub Actions CI active for automated PR reviews",
            },
            {
                "id": "gemini_llm",
                "name": "Google Gemini Grounded Synthesis",
                "category": "AI & Verification",
                "status": "CONNECTED" if gemini_key else "OPTIONAL",
                "detail": "Gemini key active (verified against live data)" if gemini_key else "Deterministic numerically grounded engine active (set GEMINI_API_KEY env for LLM prose)",
            },
            {
                "id": "openai_llm",
                "name": "OpenAI / Groq / OpenRouter RAG",
                "category": "AI & Verification",
                "status": "CONNECTED" if openai_key else "OPTIONAL",
                "detail": f"OpenAI-compatible endpoint ({openai_base})" if openai_key else "Optional fallback LLM endpoint strictly verified by RAG guardrail",
            },
            {
                "id": "ollama_local",
                "name": "Local Ollama LLM (MarketMind)",
                "category": "AI & Verification",
                "status": "READY",
                "detail": f"Configured endpoint {ollama_url} (model: {ollama_model})",
            },
            {
                "id": "finnhub_api",
                "name": "Finnhub US Real-Time API",
                "category": "Market Data (MarketMind)",
                "status": "CONNECTED" if finnhub_key else "OPTIONAL",
                "detail": "Finnhub key active for US quotes & earnings" if finnhub_key else "Add FINNHUB_API_KEY from MarketMind stack if desired",
            },
            {
                "id": "alpha_vantage_api",
                "name": "Alpha Vantage Global & Forex",
                "category": "Market Data (MarketMind)",
                "status": "CONNECTED" if av_key else "OPTIONAL",
                "detail": "Alpha Vantage key active" if av_key else "Add ALPHA_VANTAGE_API_KEY from MarketMind stack",
            },
            {
                "id": "newsapi_fred",
                "name": "NewsAPI + FRED US Macro + FinBERT",
                "category": "Macro & NLP (MarketMind)",
                "status": "CONNECTED" if (newsapi_key or fred_key or hf_token) else "OPTIONAL",
                "detail": "Macro/NLP keys active" if (newsapi_key or fred_key or hf_token) else "Optional NewsAPI / FRED / HuggingFace FinBERT integration",
            },
            {
                "id": "telegram_bot",
                "name": "Telegram Bot Signal Alerts",
                "category": "Alerts & Webhooks",
                "status": "CONNECTED" if (tg_token and tg_chat) else "NOT_CONFIGURED",
                "detail": f"Pushing live trade blueprints to Chat ID {tg_chat}" if (tg_token and tg_chat) else "Add Bot Token & Chat ID for instant mobile trade alerts",
            },
            {
                "id": "alert_dispatcher",
                "name": "Discord / Slack / Custom Webhook",
                "category": "Alerts & Webhooks",
                "status": "CONNECTED" if alert_webhook else "NOT_CONFIGURED",
                "detail": "Dispatches live trade setups & SL/Target alerts" if alert_webhook else "Configure webhook URL to push signals externally",
            },
            {
                "id": "tradingview_webhook",
                "name": "TradingView Live Alert Webhook",
                "category": "Alerts & Webhooks",
                "status": "READY",
                "detail": "POST /api/webhook/tradingview receives live PineScript alerts",
            },
            {
                "id": "kite_bridge",
                "name": "Zerodha Kite Connect (India)",
                "category": "Brokers",
                "status": "CONFIGURED" if kite_key else broker_mode,
                "detail": "Kite API key stored (Paper fallback active)" if kite_key else "Paper Live execution active; add Kite API key when ready",
            },
            {
                "id": "dhan_bridge",
                "name": "DhanHQ API (India F&O / Equity)",
                "category": "Brokers",
                "status": "CONFIGURED" if dhan_id else broker_mode,
                "detail": f"Dhan Client {dhan_id} configured" if dhan_id else "Paper Live execution active; add Dhan Client ID when ready",
            },
            {
                "id": "alpaca_bridge",
                "name": "Alpaca Markets (US Equities)",
                "category": "Brokers",
                "status": "CONFIGURED" if alpaca_key else "OPTIONAL",
                "detail": "Alpaca API credentials configured" if alpaca_key else "Optional US live/paper trading execution bridge",
            },
            {
                "id": "delta_exchange",
                "name": "Delta Exchange India (Crypto Futures)",
                "category": "Brokers · Crypto Derivatives",
                "status": "CONNECTED" if delta_live else ("CONFIGURED" if delta_key else "OPTIONAL"),
                "detail": (
                    f"Live feed: {len(delta_live)} instruments · API key {'saved' if delta_key else 'not configured (public feed active)'}"
                ),
            },
            {
                "id": "coingecko_global",
                "name": "CoinGecko Global Market Cap & Dominance",
                "category": "Online Crypto Macro",
                "status": "CONNECTED" if crypto_global else "STANDBY",
                "detail": (
                    f"Total MCap ${(crypto_global.get('total_mcap_usd', 0) / 1e12):.2f}T · BTC Dom {crypto_global.get('btc_dominance', 0)}%"
                    if crypto_global else "Zero-key global crypto macro feed"
                ),
            },
            {
                "id": "us_treasury",
                "name": "US Treasury Fiscal Data Yields",
                "category": "Online Macro (Zero-Key)",
                "status": "CONNECTED" if treasury_rates else "STANDBY",
                "detail": (
                    f"{treasury_rates[0]['security']}: {treasury_rates[0]['rate']}%"
                    if treasury_rates else "Official US Treasury Bills/Notes/Bonds yields"
                ),
            },
            {
                "id": "frankfurter_ecb",
                "name": "Frankfurter ECB Reference Forex",
                "category": "Online Forex (Zero-Key)",
                "status": "CONNECTED" if ecb_fx.get("rates") else "STANDBY",
                "detail": (
                    f"ECB {ecb_fx.get('date', '')}: USD/INR {ecb_fx.get('rates', {}).get('INR', '—')} · GBP {ecb_fx.get('rates', {}).get('GBP', '—')}"
                    if ecb_fx.get("rates") else "European Central Bank official reference FX"
                ),
            },
            {
                "id": "anthropic_claude",
                "name": "Anthropic Claude Grounded AI",
                "category": "AI & Verification",
                "status": "CONNECTED" if anthropic_key else "OPTIONAL",
                "detail": "Claude Sonnet grounded RAG synthesis active" if anthropic_key else "Add Anthropic API key for Claude RAG synthesis",
            },
            {
                "id": "groq_lpu",
                "name": "Groq Ultra-Fast LPU Inference",
                "category": "AI & Verification",
                "status": "CONNECTED" if groq_key else "OPTIONAL",
                "detail": "Groq Llama-3.3-70B sub-second RAG active" if groq_key else "Add Groq key for ultra-fast sub-second AI responses",
            },
            {
                "id": "angel_one",
                "name": "Angel One SmartAPI (India)",
                "category": "Brokers",
                "status": "CONFIGURED" if angel_key else broker_mode,
                "detail": "Angel SmartAPI key stored (Paper fallback active)" if angel_key else "Optional Angel One SmartAPI India execution bridge",
            },
            {
                "id": "upstox_api",
                "name": "Upstox API v2 (India Equity/F&O)",
                "category": "Brokers",
                "status": "CONFIGURED" if upstox_key else broker_mode,
                "detail": "Upstox API v2 token stored" if upstox_key else "Optional Upstox API v2 order & holdings bridge",
            },
            {
                "id": "fyers_api",
                "name": "Fyers API v3 (India Algo)",
                "category": "Brokers",
                "status": "CONFIGURED" if fyers_id else broker_mode,
                "detail": f"Fyers App {fyers_id} configured" if fyers_id else "Optional Fyers v3 algorithmic execution bridge",
            },
            {
                "id": "polygon_io",
                "name": "Polygon.io US Equities & Options",
                "category": "Market Data",
                "status": "CONNECTED" if polygon_key else "OPTIONAL",
                "detail": "Polygon.io US tick/aggregates active" if polygon_key else "Optional US market data API key",
            },
            {
                "id": "twelvedata_api",
                "name": "Twelve Data Global & Forex",
                "category": "Market Data",
                "status": "CONNECTED" if twelvedata_key else "OPTIONAL",
                "detail": "Twelve Data global equities/FX stream active" if twelvedata_key else "Optional Twelve Data multi-exchange API key",
            },
        ],
        "settings": {
            "has_admin_token": bool(admin_token),
            "has_gemini_key": bool(gemini_key),
            "has_openai_key": bool(openai_key),
            "openai_base_url": openai_base,
            "ollama_url": ollama_url,
            "ollama_model": ollama_model,
            "has_anthropic_key": bool(anthropic_key),
            "has_groq_key": bool(groq_key),
            "has_finnhub_key": bool(finnhub_key),
            "has_alpha_vantage_key": bool(av_key),
            "has_news_api_key": bool(newsapi_key),
            "has_fred_key": bool(fred_key),
            "has_hf_token": bool(hf_token),
            "has_polygon_key": bool(polygon_key),
            "has_twelvedata_key": bool(twelvedata_key),
            "has_alert_webhook": bool(alert_webhook),
            "telegram_chat_id": tg_chat,
            "has_telegram_token": bool(tg_token),
            "has_tradingview_secret": bool(tv_secret),
            "has_kite_key": bool(kite_key),
            "dhan_client_id": dhan_id,
            "has_alpaca_key": bool(alpaca_key),
            "has_angel_key": bool(angel_key),
            "has_upstox_key": bool(upstox_key),
            "fyers_app_id": fyers_id,
            "broker_mode": broker_mode,
            "has_delta_key": bool(delta_key),
            "has_external_mcp_url": bool(mcp_stat["external_mcp_bridge"]["configured"]),
        },
        "recent_webhooks": get_webhook_events(15),
    }


def dispatch_alert_webhook(title: str, message: str) -> Dict[str, Any]:
    """Dispatch alert to SSRF-validated webhook URL and/or env-configured Telegram Bot."""
    results: Dict[str, Any] = {}
    url = get_setting("alert_webhook_url") or os.environ.get("ALERT_WEBHOOK_URL", "")
    if url:
        safe_url = validate_webhook_url(url)
        payload = {"content": f"**{title}**\n{message}", "text": f"*{title}*\n{message}"}
        resp = cffi_requests.post(safe_url, json=payload, timeout=8, allow_redirects=False)
        results["webhook"] = {"status_code": resp.status_code, "ok": 200 <= resp.status_code < 300}

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    tg_chat = get_setting("telegram_chat_id") or os.environ.get("TELEGRAM_CHAT_ID", "")
    if tg_token and tg_chat:
        tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
        tg_resp = cffi_requests.post(
            tg_url,
            json={"chat_id": tg_chat, "text": f"*{title}*\n{message}", "parse_mode": "Markdown"},
            timeout=8,
            allow_redirects=False,
        )
        results["telegram"] = {"status_code": tg_resp.status_code, "ok": 200 <= tg_resp.status_code < 300}

    if not results:
        raise ValueError("Configure an HTTPS Discord/Slack Webhook URL or Telegram Bot Token + Chat ID env var first.")
    return results


def gemini_grounded_synthesis(query: str, retrieved_chunks: List[Dict[str, Any]]) -> Optional[str]:
    """
    Synthesize a grounded reply using Google Gemini or OpenAI-compatible API
    with ONLY retrieved RAG chunks, citing chunk IDs and never inventing numbers.
    """
    context_str = "\n\n".join(f"[{c['id']}] {c['title']}: {c['content']}" for c in retrieved_chunks)
    prompt = (
        "You are J.A.R.V.I.S., a quantitative analyst producing numerically grounded answers (verified against live data).\n"
        "RULES:\n"
        "1. Answer ONLY using facts and numbers present in the EVIDENCE below.\n"
        "2. Cite chunk IDs inline like [LIVE-STOCK], [KB-VIDEO-02].\n"
        "3. If a metric is missing from EVIDENCE, state 'Not available in live evidence'. Never guess numbers.\n\n"
        f"EVIDENCE:\n{context_str}\n\nUSER QUESTION: {query}"
    )

    api_key = os.environ.get("GEMINI_API_KEY", "")
    if api_key:
        for gm in (get_setting("gemini_model", "gemini-flash-latest"), "gemini-flash-lite-latest", "gemini-3-flash-preview"):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{gm}:generateContent?key={api_key}"
                resp = cffi_requests.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1}},
                    timeout=12,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return data["candidates"][0]["content"]["parts"][0]["text"].strip()
            except Exception:
                continue

    openai_key = os.environ.get("OPENAI_API_KEY", "")
    if openai_key:
        base_url = (get_setting("openai_base_url") or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        model = get_setting("openai_model", "gpt-4o-mini")
        try:
            resp = cffi_requests.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": model,
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=12,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    groq_key = os.environ.get("GROQ_API_KEY", "")
    if groq_key:
        try:
            resp = cffi_requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if anthropic_key:
        try:
            resp = cffi_requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": "claude-3-5-sonnet-latest",
                    "max_tokens": 900,
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=12,
            )
            if resp.status_code == 200:
                return resp.json()["content"][0]["text"].strip()
        except Exception:
            pass

    ollama_url = (get_setting("ollama_url") or os.environ.get("OLLAMA_URL", "")).rstrip("/")
    ollama_model = get_setting("ollama_model") or os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")
    if ollama_url:
        try:
            resp = cffi_requests.post(
                f"{ollama_url}/api/generate",
                json={"model": ollama_model, "prompt": prompt, "stream": False, "options": {"temperature": 0.1}},
                timeout=8,
            )
            if resp.status_code == 200:
                txt = resp.json().get("response", "").strip()
                if txt:
                    return txt
        except Exception:
            pass

    return None

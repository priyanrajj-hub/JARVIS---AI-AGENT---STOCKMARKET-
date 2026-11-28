"""
Plugins, Webhooks & External Connectors Manager (SQLite Persisted).
Supports:
  - Live NSE & Global Feeds + Live CoinGecko Crypto Feed (USD/INR)
  - Zero-Hallucination RAG + Optional Google Gemini / OpenAI-compatible LLM Synthesis
  - Telegram Bot Alerts + Discord / Slack / Custom Webhook Alerts
  - TradingView Live Webhook Receiver & Event Log
  - Broker Bridges (Zerodha Kite, DhanHQ, Alpaca US) with Paper Live Fallback
  - GitHub & CodeRabbit CI/Review status
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

from curl_cffi import requests as cffi_requests

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.path.join(ROOT_DIR, "data", "jarvis_trading.db")

_CRYPTO_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None


def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_connectors_db() -> None:
    conn = _get_conn()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS connector_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS webhook_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                symbol TEXT NOT NULL,
                action TEXT NOT NULL,
                price REAL,
                payload TEXT NOT NULL,
                executed INTEGER DEFAULT 0,
                received_at TEXT NOT NULL
            )
        """)
        conn.commit()
    finally:
        conn.close()


init_connectors_db()


def get_setting(key: str, default: str = "") -> str:
    conn = _get_conn()
    try:
        row = conn.execute("SELECT value FROM connector_settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default
    finally:
        conn.close()


def set_setting(key: str, value: str) -> None:
    conn = _get_conn()
    try:
        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        conn.execute(
            """
            INSERT INTO connector_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )
        conn.commit()
    finally:
        conn.close()


def log_webhook_event(
    source: str,
    symbol: str,
    action: str,
    price: Optional[float],
    payload: Dict[str, Any],
    executed: bool = False,
) -> int:
    conn = _get_conn()
    try:
        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        cur = conn.execute(
            """
            INSERT INTO webhook_events (source, symbol, action, price, payload, executed, received_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (source, symbol, action, price, json.dumps(payload), 1 if executed else 0, now),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_webhook_events(limit: int = 20) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute("SELECT * FROM webhook_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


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


def _get_git_status() -> Dict[str, Any]:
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
    return {
        "remote": remote,
        "branch": branch,
        "commit": commit,
        "coderabbit_configured": coderabbit_present,
        "github_actions_ci": ci_present,
    }


def get_connectors_overview() -> Dict[str, Any]:
    gemini_key = get_setting("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
    openai_key = get_setting("openai_api_key") or os.environ.get("OPENAI_API_KEY", "")
    openai_base = get_setting("openai_base_url", "https://api.openai.com/v1")
    alert_webhook = get_setting("alert_webhook_url")
    tg_token = get_setting("telegram_bot_token")
    tg_chat = get_setting("telegram_chat_id")
    tv_secret = get_setting("tradingview_secret", "jarvis-live-secret")
    kite_key = get_setting("kite_api_key")
    dhan_id = get_setting("dhan_client_id")
    alpaca_key = get_setting("alpaca_key_id")
    broker_mode = get_setting("broker_mode", "PAPER_LIVE")

    crypto_live = fetch_live_crypto_sync()

    return {
        "github_coderabbit": _get_git_status(),
        "crypto_live": crypto_live,
        "connectors": [
            {
                "id": "yahoo_live_feed",
                "name": "Live NSE & Global Market Feed",
                "category": "Market Data",
                "status": "CONNECTED",
                "detail": "Real-time 1m/5m/15m OHLCV, WebSocket tick streaming & RSS news",
            },
            {
                "id": "coingecko_crypto",
                "name": "CoinGecko Live Crypto Feed",
                "category": "Market Data",
                "status": "CONNECTED" if crypto_live else "STANDBY",
                "detail": f"Live BTC/ETH/SOL USD & INR streaming ({len(crypto_live)} assets live)",
            },
            {
                "id": "rag_verifier",
                "name": "Zero-Hallucination RAG Pipeline",
                "category": "AI & Verification",
                "status": "CONNECTED",
                "detail": "TF-IDF hybrid retrieval + live snapshot binding + numeric verifier",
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
                "detail": "Gemini key active (bound to RAG verifier)" if gemini_key else "Deterministic zero-hallucination engine active (add key for LLM prose)",
            },
            {
                "id": "openai_llm",
                "name": "OpenAI / Groq / OpenRouter RAG",
                "category": "AI & Verification",
                "status": "CONNECTED" if openai_key else "OPTIONAL",
                "detail": f"OpenAI-compatible endpoint ({openai_base})" if openai_key else "Optional fallback LLM endpoint strictly verified by RAG guardrail",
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
        ],
        "settings": {
            "has_gemini_key": bool(gemini_key),
            "has_openai_key": bool(openai_key),
            "openai_base_url": openai_base,
            "alert_webhook_url": alert_webhook,
            "telegram_chat_id": tg_chat,
            "has_telegram_token": bool(tg_token),
            "tradingview_secret": tv_secret,
            "has_kite_key": bool(kite_key),
            "dhan_client_id": dhan_id,
            "has_alpaca_key": bool(alpaca_key),
            "broker_mode": broker_mode,
        },
        "recent_webhooks": get_webhook_events(15),
    }


def dispatch_alert_webhook(title: str, message: str) -> Dict[str, Any]:
    """Dispatch alert to all configured channels (Discord/Slack webhook and/or Telegram Bot)."""
    results: Dict[str, Any] = {}
    url = get_setting("alert_webhook_url")
    if url:
        payload = {"content": f"**{title}**\n{message}", "text": f"*{title}*\n{message}"}
        resp = cffi_requests.post(url, json=payload, timeout=8)
        results["webhook"] = {"status_code": resp.status_code, "ok": 200 <= resp.status_code < 300}

    tg_token = get_setting("telegram_bot_token")
    tg_chat = get_setting("telegram_chat_id")
    if tg_token and tg_chat:
        tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
        tg_resp = cffi_requests.post(
            tg_url,
            json={"chat_id": tg_chat, "text": f"*{title}*\n{message}", "parse_mode": "Markdown"},
            timeout=8,
        )
        results["telegram"] = {"status_code": tg_resp.status_code, "ok": 200 <= tg_resp.status_code < 300}

    if not results:
        raise ValueError("Configure a Discord/Slack Webhook URL or Telegram Bot Token + Chat ID first.")
    return results


def gemini_grounded_synthesis(query: str, retrieved_chunks: List[Dict[str, Any]]) -> Optional[str]:
    """
    Synthesize a grounded reply using Google Gemini or OpenAI-compatible API
    with ONLY retrieved RAG chunks, citing chunk IDs and never inventing numbers.
    """
    context_str = "\n\n".join(f"[{c['id']}] {c['title']}: {c['content']}" for c in retrieved_chunks)
    prompt = (
        "You are J.A.R.V.I.S., a strict zero-hallucination trading analyst.\n"
        "RULES:\n"
        "1. Answer ONLY using facts and numbers present in the EVIDENCE below.\n"
        "2. Cite chunk IDs inline like [LIVE-STOCK], [KB-VIDEO-02].\n"
        "3. If a metric is missing from EVIDENCE, state 'Not available in live evidence'. Never guess numbers.\n\n"
        f"EVIDENCE:\n{context_str}\n\nUSER QUESTION: {query}"
    )

    api_key = get_setting("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
    if api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
            resp = cffi_requests.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1}},
                timeout=12,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            pass

    openai_key = get_setting("openai_api_key") or os.environ.get("OPENAI_API_KEY", "")
    if openai_key:
        base_url = get_setting("openai_base_url", "https://api.openai.com/v1").rstrip("/")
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

    return None

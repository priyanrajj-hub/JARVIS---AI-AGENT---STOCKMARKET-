"""
J.A.R.V.I.S. AI Agent — Live Trading & Stock Market Predictor API Server.
Serves live NSE/Global market feeds, 15-sector top-down rotation, intraday
scanner, walk-forward ML forecasts, paper trading desk, and WebSocket stream.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import os
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .auth import (
    extract_client_ip,
    generate_signed_session,
    get_optional_session_id,
    require_admin,
    require_paper_session_or_admin,
    sign_session_id,
)

from .connectors import (
    dispatch_alert_webhook,
    fetch_delta_live_sync,
    fetch_fear_greed_sync,
    fetch_live_forex_sync,
    get_connectors_overview,
    get_setting,
    log_webhook_event,
    set_setting,
)
from .jarvis_agent import answer_jarvis_query
from .langchain_pipeline import get_langchain_status
from .market_data import (
    fetch_52w_and_opportunities,
    fetch_all_quotes,
    fetch_chart,
    fetch_live_news,
    fetch_macro_political_news,
    get_nse_market_status,
    get_us_market_status,
    search_symbols,
)
from .auto_trader import get_autobot_status, maybe_autobot_tick, run_autobot_cycle, set_autobot_enabled
from .db import get_db_health, get_recent_prediction_calibration, get_session_prediction
from .early_warning import compute_early_warning
from .paper_trader import close_position, get_portfolio, place_order, reset_account
from .predictor import run_ml_prediction
from .ai_insights import compute_ai_insights
from .backtest import run_vectorized_backtest
from .quant_algos import compute_all_strategies
from .screener_tools import compute_trading_tools, fetch_screener
from .sectors import BENCHMARK_INDICES, CORE_SECTOR_IDS, GLOBAL_WATCHLIST, SECTORS, SYMBOL_LOOKUP, US_BENCHMARK_INDICES
from .sharks_intel import fetch_sharks_intel
from .technicals import compute_technicals
from .tradingview_fiscal import build_fiscal_scorecard, fetch_tradingview_technicals_sync
from .video_logic import analyze_video_market_logic

app = FastAPI(title="J.A.R.V.I.S. Live Trading & AI Predictor", version="2.1.0")
_logger = logging.getLogger("jarvis.api")

_METRICS: Dict[str, Any] = {
    "started_at": time.time(),
    "requests_total": 0,
    "requests_2xx": 0,
    "requests_4xx": 0,
    "requests_5xx": 0,
    "rate_limited_total": 0,
    "chat_total": 0,
    "guardrail_blocks_total": 0,
    "langchain_llm_total": 0,
    "latency_ms_sum": 0.0,
}

_RATE_LIMIT_PER_MIN = int(os.environ.get("JARVIS_RATE_LIMIT_PER_MIN", "60"))
_WRITE_RATE_LIMIT_PER_MIN = int(os.environ.get("JARVIS_WRITE_RATE_LIMIT_PER_MIN", "20"))
_AI_RATE_LIMIT_PER_MIN = int(os.environ.get("JARVIS_AI_RATE_LIMIT_PER_MIN", "15"))

# NOTE: In-memory sliding-window buckets are per serverless instance on Vercel.
# Set ENABLE_REDIS_RATE_LIMIT=1 with UPSTASH_REDIS_REST_URL + UPSTASH_REDIS_REST_TOKEN
# for shared cross-instance rate limiting across serverless workers.
_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)
_RATE_PROTECTED_PREFIXES = ("/api/jarvis/chat", "/api/paper/", "/api/connectors/", "/api/webhook/")


def _check_redis_rate_limit(key: str, limit: int) -> Optional[int]:
    if os.environ.get("ENABLE_REDIS_RATE_LIMIT") != "1":
        return None
    upstash_url = os.environ.get("UPSTASH_REDIS_REST_URL", "").rstrip("/")
    upstash_token = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "")
    if not upstash_url or not upstash_token:
        return None
    try:
        from curl_cffi import requests as cffi_requests

        r = cffi_requests.post(
            f"{upstash_url}/pipeline",
            headers={"Authorization": f"Bearer {upstash_token}"},
            json=[["INCR", f"jarvis:rl:{key}"], ["EXPIRE", f"jarvis:rl:{key}", 60, "NX"]],
            timeout=1.5,
        )
        if r.status_code == 200:
            count = int((r.json() or [{}])[0].get("result", 0) or 0)
            if count > limit:
                return 60
            return 0
    except Exception:
        pass
    return None


def _check_rate_limit(client_ip: str, path: str, method: str = "GET") -> Optional[int]:
    if _RATE_LIMIT_PER_MIN <= 0 or not path.startswith(_RATE_PROTECTED_PREFIXES):
        return None
    if path.startswith("/api/jarvis/chat"):
        limit = max(1, _AI_RATE_LIMIT_PER_MIN)
    elif method.upper() == "POST" or path.startswith("/api/webhook/"):
        limit = max(1, _WRITE_RATE_LIMIT_PER_MIN)
    else:
        limit = _RATE_LIMIT_PER_MIN

    bucket_key = f"{client_ip}:{path.split('/')[2]}:{'W' if method.upper() == 'POST' else 'R'}"
    redis_res = _check_redis_rate_limit(bucket_key, limit)
    if redis_res is not None:
        return redis_res if redis_res > 0 else None

    now = time.time()
    bucket = _RATE_BUCKETS[bucket_key]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        retry_after = max(1, int(60 - (now - bucket[0])))
        return retry_after
    bucket.append(now)
    return None


_DEFAULT_CORS_ORIGINS = (
    "https://jarvis-ai-stockmarket.vercel.app,"
    "http://localhost:5173,"
    "http://127.0.0.1:8000,"
    "http://127.0.0.1:5173"
)
_CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", _DEFAULT_CORS_ORIGINS).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Token", "X-Session-Token", "X-Request-ID"],
)

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https: wss: ws:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


@app.middleware("http")
async def observability_and_security_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    client_ip = extract_client_ip(request)

    if request.url.path.startswith("/api/webhook/"):
        cl_hdr = request.headers.get("content-length")
        if cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > 16384:
            return JSONResponse(status_code=413, content={"detail": "Webhook payload too large", "request_id": request_id})

    retry_after = _check_rate_limit(client_ip, request.url.path, method=request.method)
    if retry_after is not None:
        _METRICS["requests_total"] += 1
        _METRICS["requests_4xx"] += 1
        _METRICS["rate_limited_total"] += 1
        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded. Please retry shortly.", "request_id": request_id},
            headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
        )

    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    _METRICS["requests_total"] += 1
    _METRICS["latency_ms_sum"] += elapsed_ms
    if 200 <= response.status_code < 400:
        _METRICS["requests_2xx"] += 1
    elif 400 <= response.status_code < 500:
        _METRICS["requests_4xx"] += 1
    elif response.status_code >= 500:
        _METRICS["requests_5xx"] += 1

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    response.headers["Content-Security-Policy"] = _CSP_POLICY
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=()"
    return response


_LOGO_CACHE: Dict[str, tuple[bytes, str]] = {}
_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,120}\.[a-z]{2,12}$")


def _fallback_logo_svg(label: str) -> bytes:
    safe = re.sub(r"[^A-Za-z0-9]", "", (label or "JV").upper())[:3] or "JV"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#0891b2"/><stop offset="100%" stop-color="#22d3ee"/>'
        '</linearGradient></defs>'
        '<rect width="64" height="64" rx="14" fill="url(#g)"/>'
        f'<text x="32" y="40" text-anchor="middle" fill="#040810" font-size="24" font-weight="800" font-family="Inter,sans-serif">{safe}</text>'
        '</svg>'
    )
    return svg.encode("utf-8")


@app.get("/api/logo")
async def proxy_company_logo(domain: str = Query(..., min_length=3, max_length=128), label: str = Query("JV", max_length=6)):
    """First-party cookie-free, long-cached company logo proxy (eliminates 3P cookies & 404s)."""
    dom = domain.strip().lower()
    if not _DOMAIN_RE.match(dom):
        return Response(
            content=_fallback_logo_svg(label),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=2592000, immutable"},
        )

    cached = _LOGO_CACHE.get(dom)
    if cached:
        body, ctype = cached
        return Response(
            content=body,
            media_type=ctype,
            headers={"Cache-Control": "public, max-age=2592000, immutable"},
        )

    from curl_cffi import requests as cffi_requests

    urls = [
        f"https://www.google.com/s2/favicons?domain={dom}&sz=128",
        f"https://icons.duckduckgo.com/ip3/{dom}.ico",
    ]
    for url in urls:
        try:
            resp = await asyncio.to_thread(cffi_requests.get, url, timeout=4)
            if resp.status_code == 200 and resp.content and len(resp.content) > 80:
                ctype = resp.headers.get("content-type", "image/png").split(";")[0].strip()
                if len(_LOGO_CACHE) < 300:
                    _LOGO_CACHE[dom] = (resp.content, ctype)
                return Response(
                    content=resp.content,
                    media_type=ctype,
                    headers={"Cache-Control": "public, max-age=2592000, immutable"},
                )
        except Exception:
            continue

    svg_bytes = _fallback_logo_svg(label)
    if len(_LOGO_CACHE) < 300:
        _LOGO_CACHE[dom] = (svg_bytes, "image/svg+xml")
    return Response(
        content=svg_bytes,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=2592000, immutable"},
    )


@app.get("/api/health")
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "version": "2.1.0",
        "runtime": "vercel" if os.environ.get("VERCEL") else "local",
        "langchain": get_langchain_status(),
    }


@app.get("/api/ready")
async def readiness_check(response: Response) -> Dict[str, Any]:
    """Production readiness probe checking real SQLAlchemy DB connectivity, LangChain, and universe."""
    lc = get_langchain_status()
    db_health = get_db_health()
    ready = bool(db_health.get("ok") and lc.get("ready"))
    if not db_health.get("ok"):
        response.status_code = 503
    return {
        "ready": ready,
        "checks": {
            "database": f"ok ({db_health.get('dialect')} / {db_health.get('journal_mode')})" if db_health.get("ok") else "error",
            "persistent_storage": db_health.get("persistent", False),
            "langchain_lcel": "ok" if lc["ready"] else "error",
            "guardrails": "active",
            "universe_symbols": len(SYMBOL_LOOKUP),
        },
        "db": db_health,
        "market": get_nse_market_status(),
    }


@app.get("/api/metrics")
async def service_metrics() -> Dict[str, Any]:
    """Industry-scale observability metrics for requests, latency, guardrails, and LangChain."""
    total = _METRICS["requests_total"]
    avg_ms = round(_METRICS["latency_ms_sum"] / total, 2) if total else 0.0
    return {
        "uptime_sec": round(time.time() - _METRICS["started_at"], 1),
        "requests_total": total,
        "requests_2xx": _METRICS["requests_2xx"],
        "requests_4xx": _METRICS["requests_4xx"],
        "requests_5xx": _METRICS["requests_5xx"],
        "rate_limited_total": _METRICS["rate_limited_total"],
        "avg_latency_ms": avg_ms,
        "chat_total": _METRICS["chat_total"],
        "guardrail_blocks_total": _METRICS["guardrail_blocks_total"],
        "langchain_llm_total": _METRICS["langchain_llm_total"],
        "rate_limit_per_min": _RATE_LIMIT_PER_MIN,
    }


@app.get("/api/scanner/opportunities")
async def scanner_opportunities(force: bool = False) -> Dict[str, Any]:
    """India + US Screener, Best Buys, 52-Week Low Value Radar & Live Momentum."""
    quotes = await fetch_all_quotes(force=force)
    return await fetch_52w_and_opportunities(quotes)


@app.get("/api/paper/autobot")
async def paper_autobot_status() -> Dict[str, Any]:
    return get_autobot_status()


@app.post("/api/paper/autobot/toggle", dependencies=[Depends(require_admin)])
async def paper_autobot_toggle(enabled: bool = Query(...)) -> Dict[str, Any]:
    return set_autobot_enabled(enabled)


@app.post("/api/paper/autobot/run", dependencies=[Depends(require_admin)])
async def paper_autobot_run(force_scan: bool = Query(True)) -> Dict[str, Any]:
    """Run a Hybrid Auto-Bot scan & high-conviction (>=75%) paper trade cycle."""
    quotes = await fetch_all_quotes(force=False)
    res = run_autobot_cycle(quotes, force_scan=force_scan)
    live_prices = {s: q["price"] for s, q in quotes.items() if q.get("price")}
    res["portfolio"] = get_portfolio(live_prices)
    return res


@app.get("/api/news/macro")
async def macro_political_news(symbol: str = "^NSEI") -> Dict[str, Any]:
    """Live Market, Political/Policy & RBI Repo Rate / Fed Rate Watch news."""
    quotes = await fetch_all_quotes(force=False)
    return await fetch_macro_political_news(symbol=symbol, quotes=quotes)


@app.get("/api/market/early-warning")
async def market_early_warning() -> Dict[str, Any]:
    """Early-Warning ('Before the Fire Smell') Pre-Market & Cross-Asset Lead Predictor."""
    quotes = await fetch_all_quotes(force=False)
    fg = fetch_fear_greed_sync()
    macro = await fetch_macro_political_news(symbol="^NSEI", quotes=quotes)
    return compute_early_warning(quotes=quotes, fear_greed=fg, news_items=macro.get("items", []))


class PaperOrderRequest(BaseModel):
    symbol: str
    side: str
    qty: int
    product: str = "MIS"
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    notes: str = ""


class JarvisChatRequest(BaseModel):
    message: str
    active_symbol: str = "RELIANCE.NS"


class ResetPortfolioRequest(BaseModel):
    capital: float = 10000.0


class ConnectorSettingsRequest(BaseModel):
    """Non-secret connector configuration only; API keys/tokens MUST come from env vars."""
    openai_base_url: Optional[str] = Field(default=None, max_length=256)
    alert_webhook_url: Optional[str] = Field(default=None, max_length=1024)
    telegram_chat_id: Optional[str] = Field(default=None, max_length=64)
    dhan_client_id: Optional[str] = Field(default=None, max_length=64)
    ollama_url: Optional[str] = Field(default=None, max_length=256)
    ollama_model: Optional[str] = Field(default=None, max_length=128)
    fyers_app_id: Optional[str] = Field(default=None, max_length=64)
    broker_mode: Optional[str] = Field(default=None, max_length=32)


class BroadcastSignalRequest(BaseModel):
    symbol: str = Field(..., max_length=24)
    action: str = Field(..., max_length=16)
    entry: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0)
    target_1: float = Field(..., gt=0)
    target_2: float = Field(..., gt=0)
    conviction: float = Field(..., ge=0, le=100)


class TradingViewWebhookRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=24, pattern=r"^[A-Za-z0-9^.=_-]{1,24}$")
    action: str = Field(..., min_length=1, max_length=16)
    price: Optional[float] = Field(default=None, gt=0, le=10_000_000)
    qty: int = Field(default=2, ge=1, le=1000)
    secret: Optional[str] = Field(default=None, max_length=256)
    auto_execute_paper: bool = False
    strategy: str = Field(default="TradingView Alert", max_length=100)

    @field_validator("action")
    @classmethod
    def _validate_action(cls, v: str) -> str:
        norm = v.strip().upper()
        if norm not in {"BUY", "SELL", "LONG", "SHORT"}:
            raise ValueError("action must be one of BUY, SELL, LONG, SHORT")
        return norm


def _build_sectors_summary(quotes: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    sectors_out: List[Dict[str, Any]] = []
    for sec in SECTORS:
        constituents = []
        weighted_sum = 0.0
        weight_total = 0.0
        adv = 0
        dec = 0
        for st in sec["stocks"]:
            q = quotes.get(st["symbol"])
            if not q:
                continue
            pct = float(q["pct_change"])
            if pct >= 0:
                adv += 1
            else:
                dec += 1
            w = max(float(st["sector_share"]), 1.0)
            weighted_sum += pct * w
            weight_total += w
            constituents.append(q)

        if not constituents:
            continue

        avg_pct = sum(c["pct_change"] for c in constituents) / len(constituents)
        w_pct = (weighted_sum / weight_total) if weight_total else avg_pct
        nifty_impact = (sec["nifty50_weight"] / 100.0) * w_pct
        sorted_c = sorted(constituents, key=lambda x: x["pct_change"], reverse=True)

        sectors_out.append({
            "id": sec["id"],
            "name": sec["name"],
            "tagline": sec["tagline"],
            "nifty50_weight": sec["nifty50_weight"],
            "equal_weight": sec["equal_weight"],
            "avg_pct_change": round(avg_pct, 2),
            "weighted_pct_change": round(w_pct, 2),
            "nifty_contribution_pct": round(nifty_impact, 3),
            "advances": adv,
            "declines": dec,
            "top_mover": sorted_c[0],
            "worst_mover": sorted_c[-1],
            "stocks": sorted_c,
        })

    sectors_out.sort(key=lambda x: x["weighted_pct_change"], reverse=True)
    for idx, s in enumerate(sectors_out, start=1):
        s["rank"] = idx
    return sectors_out


def _build_scanner_rows(quotes: Dict[str, Dict[str, Any]], sectors_out: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sector_pct_map = {s["id"]: s["weighted_pct_change"] for s in sectors_out}
    sector_rank_map = {s["id"]: s["rank"] for s in sectors_out}
    nifty_pct = quotes.get("^NSEI", {}).get("pct_change", 0.0)

    rows: List[Dict[str, Any]] = []
    for sym, q in quotes.items():
        if sym not in SYMBOL_LOOKUP:
            continue
        pct = float(q["pct_change"])
        rng = float(q["intraday_range_pct"])
        day_open = float(q["day_open"])
        day_high = float(q["day_high"])
        day_low = float(q["day_low"])
        sec_id = q["sector_id"]
        sec_pct = sector_pct_map.get(sec_id, 0.0)
        sec_rank = sector_rank_map.get(sec_id, 8)

        open_eq_low = abs(day_open - day_low) / max(day_open, 1e-6) <= 0.0018
        open_eq_high = abs(day_high - day_open) / max(day_open, 1e-6) <= 0.0018

        # Intraday Momentum & Top-Down Alignment Score (0-100)
        score = 40.0
        score += min(25.0, abs(pct) * 7.5)
        score += min(15.0, rng * 3.5)
        if (pct > 0 and sec_pct > 0) or (pct < 0 and sec_pct < 0):
            score += 12.0
        if (pct > 0 and nifty_pct >= 0) or (pct < 0 and nifty_pct <= 0):
            score += 5.0
        if (pct > 0 and open_eq_low) or (pct < 0 and open_eq_high):
            score += 8.0

        tags = []
        if open_eq_low and pct > 0:
            tags.append("OPEN=LOW")
        elif open_eq_high and pct < 0:
            tags.append("OPEN=HIGH")
        if rng >= 2.0:
            tags.append("HIGH VOLATILITY")
        if (pct > 0.8 and sec_pct > 0.3) or (pct < -0.8 and sec_pct < -0.3):
            tags.append("SECTOR ALIGNED")
        if not tags:
            tags.append("MOMENTUM" if abs(pct) >= 1.0 else "WATCH")

        rows.append({
            **q,
            "sector_pct_change": sec_pct,
            "sector_rank": sec_rank,
            "open_eq_low": open_eq_low,
            "open_eq_high": open_eq_high,
            "score": round(min(99.0, score), 1),
            "bias": "BULLISH" if pct >= 0 else "BEARISH",
            "tag": " • ".join(tags),
        })

    rows.sort(key=lambda x: x["score"], reverse=True)
    return rows


def _build_gold_live(quotes: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    gc = quotes.get("GC=F")
    fx = quotes.get("USDINR=X")
    bees = quotes.get("GOLDBEES.NS")
    if not gc:
        return None
    usd_oz = float(gc["price"])
    usdinr = float(fx["price"]) if fx else 85.0
    inr_24k_1g = round((usd_oz * usdinr / 31.1034768), 2)
    inr_22k_1g = round(inr_24k_1g * (22.0 / 24.0), 2)
    inr_24k_10g = round(inr_24k_1g * 10.0, 2)
    inr_22k_10g = round(inr_22k_1g * 10.0, 2)
    return {
        "symbol": "GC=F",
        "usd_per_oz": usd_oz,
        "change": gc["change"],
        "pct_change": gc["pct_change"],
        "usdinr": round(usdinr, 2),
        "inr_24k_1g": inr_24k_1g,
        "inr_22k_1g": inr_22k_1g,
        "inr_24k_10g": inr_24k_10g,
        "inr_22k_10g": inr_22k_10g,
        "goldbees_price": bees["price"] if bees else None,
        "goldbees_pct_change": bees["pct_change"] if bees else None,
        "sparkline": gc.get("sparkline", []),
        "last_trade_ist": gc.get("last_trade_ist", ""),
        "rate_note": "Derived from international spot & USD/INR; excludes import duty, GST and local premiums.",
    }


def _build_silver_live(quotes: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    si = quotes.get("SI=F")
    fx = quotes.get("USDINR=X")
    bees = quotes.get("SILVERBEES.NS")
    if not si:
        return None
    usd_oz = float(si["price"])
    usdinr = float(fx["price"]) if fx else 85.0
    inr_1g = round((usd_oz * usdinr / 31.1034768), 2)
    inr_1kg = round(inr_1g * 1000.0, 2)
    return {
        "symbol": "SI=F",
        "usd_per_oz": usd_oz,
        "change": si["change"],
        "pct_change": si["pct_change"],
        "usdinr": round(usdinr, 2),
        "inr_1g": inr_1g,
        "inr_1kg": inr_1kg,
        "silverbees_price": bees["price"] if bees else None,
        "silverbees_pct_change": bees["pct_change"] if bees else None,
        "sparkline": si.get("sparkline", []),
        "last_trade_ist": si.get("last_trade_ist", ""),
        "rate_note": "Derived from international spot & USD/INR; excludes import duty, GST and local premiums.",
    }


def _build_us_indices(quotes: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for u in US_BENCHMARK_INDICES:
        q = quotes.get(u["symbol"])
        if q:
            out.append({**q, "short": u["short"], "display_name": u["name"]})
    return out


@app.get("/api/market/overview")
async def market_overview(force: bool = False) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=force)
    benchmarks = []
    for b in BENCHMARK_INDICES:
        q = quotes.get(b["symbol"])
        if q:
            benchmarks.append({**q, "short": b["short"], "display_name": b["name"]})

    global_list = []
    for g in GLOBAL_WATCHLIST:
        q = quotes.get(g["symbol"])
        if q:
            global_list.append({**q, "display_name": g["name"], "category": g["sector"]})

    nse_stocks = [q for sym, q in quotes.items() if sym in SYMBOL_LOOKUP]
    advances = sum(1 for q in nse_stocks if q["pct_change"] >= 0)
    declines = len(nse_stocks) - advances
    sectors_out = _build_sectors_summary(quotes)
    video_logic = analyze_video_market_logic(quotes, sectors_out)

    return {
        "market": get_nse_market_status(),
        "us_market": get_us_market_status(),
        "benchmarks": benchmarks,
        "us_indices": _build_us_indices(quotes),
        "gold_live": _build_gold_live(quotes),
        "silver_live": _build_silver_live(quotes),
        "fear_greed": fetch_fear_greed_sync(),
        "forex_live": fetch_live_forex_sync(),
        "global": global_list,
        "video_logic": video_logic,
        "breadth": {
            "advances": advances,
            "declines": declines,
            "total": len(nse_stocks),
            "ad_ratio": round(advances / max(declines, 1), 2),
        },
    }


@app.get("/api/sectors")
async def get_sectors(force: bool = False) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=force)
    sectors_out = _build_sectors_summary(quotes)
    return {"market": get_nse_market_status(), "sectors": sectors_out}


@app.get("/api/scanner")
async def get_scanner(
    filter_type: str = Query("all", alias="filter"),
    sector_id: Optional[str] = None,
    min_chg: Optional[float] = None,
    min_range: Optional[float] = None,
    bias: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=force)
    sectors_out = _build_sectors_summary(quotes)
    rows = _build_scanner_rows(quotes, sectors_out)

    if sector_id:
        rows = [r for r in rows if r["sector_id"] == sector_id]
    if min_chg is not None:
        rows = [r for r in rows if abs(r["pct_change"]) >= min_chg]
    if min_range is not None:
        rows = [r for r in rows if r["intraday_range_pct"] >= min_range]
    if bias and bias.upper() in ("BULLISH", "BEARISH"):
        rows = [r for r in rows if r["bias"] == bias.upper()]

    if filter_type == "heavyweights":
        core_hw_syms = set()
        for sec in SECTORS:
            if sec["id"] in CORE_SECTOR_IDS:
                for st in sec["stocks"][:3]:
                    core_hw_syms.add(st["symbol"])
        rows = [r for r in rows if r["symbol"] in core_hw_syms]
    elif filter_type == "gainers":
        rows = sorted([r for r in rows if r["pct_change"] > 0], key=lambda x: x["pct_change"], reverse=True)
    elif filter_type == "losers":
        rows = sorted([r for r in rows if r["pct_change"] < 0], key=lambda x: x["pct_change"])
    elif filter_type == "volatility":
        rows = sorted([r for r in rows if r["intraday_range_pct"] >= 1.5], key=lambda x: x["intraday_range_pct"], reverse=True)
    elif filter_type == "open_eq":
        rows = [r for r in rows if r["open_eq_low"] or r["open_eq_high"]]
    elif filter_type == "nifty50":
        rows = [r for r in rows if r["nifty50"]]

    return {"market": get_nse_market_status(), "count": len(rows), "items": rows[:60]}


@app.get("/api/stock/{symbol}")
async def get_stock_analysis(symbol: str, interval: str = "5m", force: bool = False) -> Dict[str, Any]:
    try:
        chart_task = fetch_chart(symbol, interval=interval, force=force)
        quotes_task = fetch_all_quotes(force=False)
        if interval != "5m":
            canon_task = fetch_chart(symbol, interval="5m", force=False)
            results = await asyncio.gather(chart_task, quotes_task, canon_task, return_exceptions=True)
            if isinstance(results[0], Exception):
                raise results[0]
            chart_data = results[0]
            quotes = {} if isinstance(results[1], Exception) else results[1]
            canon_chart = chart_data if isinstance(results[2], Exception) else results[2]
        else:
            chart_data, quotes = await asyncio.gather(chart_task, quotes_task)
            canon_chart = chart_data
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    t_ai_start = time.perf_counter()
    tech = compute_technicals(chart_data["df"], interval=interval)
    if interval != "5m":
        canon_tech = compute_technicals(canon_chart["df"], interval="5m")
        canon_df = canon_tech["df"]
    else:
        canon_df = tech["df"]

    ml_pred = run_ml_prediction(
        tech["df"],
        interval=interval,
        steps_ahead=24,
        symbol=chart_data["symbol"],
        canonical_df=canon_df,
        quotes=quotes,
    )

    nifty_pct = quotes.get("^NSEI", {}).get("pct_change", 0.0)
    sectors_out = _build_sectors_summary(quotes)
    video_logic = analyze_video_market_logic(quotes, sectors_out)
    sec_id = chart_data["sector_id"]
    sec_info = next((s for s in sectors_out if s["id"] == sec_id), None)
    sector_pct = sec_info["weighted_pct_change"] if sec_info else 0.0
    sector_rank = sec_info["rank"] if sec_info else None

    core_hw_syms = set()
    for sec in SECTORS:
        if sec["id"] in CORE_SECTOR_IDS:
            for st in sec["stocks"][:3]:
                core_hw_syms.add(st["symbol"])

    strategy_bundle = compute_all_strategies(
        df=tech["df"],
        snapshot=tech["snapshot"],
        ml_pred=ml_pred,
        quotes=quotes,
        nifty_pct=nifty_pct,
        sector_pct=sector_pct,
        sector_rank=sector_rank,
        is_sideways_conflict=video_logic["is_sideways_conflict"],
        is_top3_heavyweight=(chart_data["symbol"] in core_hw_syms),
    )
    blueprint = strategy_bundle["strategies"]["jarvis_youtube"]
    ai_inference_ms = (time.perf_counter() - t_ai_start) * 1000.0
    ai_insights = compute_ai_insights(
        df=tech["df"],
        snapshot=tech["snapshot"],
        prediction=ml_pred,
        blueprint=blueprint,
        strategy_options=strategy_bundle,
        inference_ms=ai_inference_ms,
    )

    tools = compute_trading_tools(
        price=chart_data["price"],
        day_high=chart_data["day_high"],
        day_low=chart_data["day_low"],
        pdh=(tech["snapshot"].get("cpr") or {}).get("pdh"),
        pdl=(tech["snapshot"].get("cpr") or {}).get("pdl"),
        capital=10000.0,
    )
    tv_ta = await asyncio.to_thread(fetch_tradingview_technicals_sync, chart_data["symbol"], tech["snapshot"])

    return {
        "market": get_nse_market_status(),
        "symbol": chart_data["symbol"],
        "name": chart_data["name"],
        "currency": chart_data["currency"],
        "exchange": chart_data["exchange"],
        "sector_id": sec_id,
        "sector_name": chart_data["sector_name"],
        "sector_pct_change": sector_pct,
        "sector_rank": sector_rank,
        "interval": chart_data["interval"],
        "price": chart_data["price"],
        "prev_close": chart_data["prev_close"],
        "change": chart_data["change"],
        "pct_change": chart_data["pct_change"],
        "day_open": chart_data["day_open"],
        "day_high": chart_data["day_high"],
        "day_low": chart_data["day_low"],
        "day_volume": chart_data["day_volume"],
        "week52_high": chart_data["week52_high"],
        "week52_low": chart_data["week52_low"],
        "last_trade_epoch": chart_data["last_trade_epoch"],
        "last_trade_ist": chart_data["last_trade_ist"],
        "snapshot": tech["snapshot"],
        "series": tech["series"],
        "prediction": ml_pred,
        "blueprint": blueprint,
        "strategy_options": strategy_bundle,
        "ai_insights": ai_insights,
        "tradingview_ta": tv_ta,
        "tools": tools,
    }


@app.get("/api/predictions/{symbol}/history")
async def prediction_history(symbol: str, limit: int = 20) -> Dict[str, Any]:
    """Return DB-persisted 09:30 AM predictions and live self-correction residual audit."""
    return {
        "symbol": symbol,
        "calibration": get_recent_prediction_calibration(symbol, limit=limit),
    }


@app.get("/api/backtest/{symbol}")
async def get_backtest_report(
    symbol: str,
    days: int = Query(default=30, ge=5, le=180),
    initial_capital: float = Query(default=100000.0, ge=10000.0, le=10_000_000.0),
) -> Dict[str, Any]:
    """Run vectorized historical strategy backtest vs Buy-and-Hold net of NSE charges & slippage."""
    try:
        chart_data = await fetch_chart(symbol, interval="15m", force=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tech = compute_technicals(chart_data["df"], interval="15m")
    bt = run_vectorized_backtest(
        tech["df"],
        symbol=symbol,
        days=days,
        initial_capital=initial_capital,
    )
    ml = run_ml_prediction(tech["df"], interval="15m", steps_ahead=12, symbol=symbol, canonical_df=tech["df"])
    bt["validation"] = ml.get("validation")
    return bt


@app.get("/api/search")
async def search(q: str = Query(..., min_length=1)) -> Dict[str, Any]:
    hits = await search_symbols(q)
    return {"query": q, "results": hits}


@app.get("/api/news/{symbol}")
async def stock_news(symbol: str) -> Dict[str, Any]:
    items = await fetch_live_news(symbol)
    return {"symbol": symbol, "items": items}


@app.get("/api/paper/portfolio")
async def paper_portfolio(
    response: Response,
    session_id: Optional[str] = Depends(get_optional_session_id),
) -> Dict[str, Any]:
    sid = session_id
    if sid is None:
        sid, signed_tok = generate_signed_session()
        response.set_cookie(
            key="jarvis_session",
            value=signed_tok,
            httponly=True,
            samesite="lax",
            secure=bool(os.getenv("VERCEL")),
            max_age=86400 * 7,
        )
    quotes = await fetch_all_quotes(force=False)
    await asyncio.to_thread(maybe_autobot_tick, quotes, 120.0)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    return get_portfolio(live_prices, session_id=sid)


@app.post("/api/paper/order")
async def paper_place_order(
    req: PaperOrderRequest,
    actor_sid: str = Depends(require_paper_session_or_admin),
) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=False)
    live_price = quotes.get(req.symbol, {}).get("price")
    if live_price is None:
        chart = await fetch_chart(req.symbol, interval="5m", force=True)
        live_price = chart["price"]
    try:
        res = place_order(
            symbol=req.symbol,
            side=req.side,
            qty=req.qty,
            live_price=live_price,
            product=req.product,
            stop_loss=req.stop_loss,
            target_price=req.target_price,
            notes=req.notes,
            session_id=actor_sid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    live_prices[req.symbol] = live_price
    return {"order": res, "portfolio": get_portfolio(live_prices, session_id=actor_sid)}


@app.post("/api/paper/close/{position_id}")
async def paper_close(
    position_id: int,
    actor_sid: str = Depends(require_paper_session_or_admin),
) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    port = get_portfolio(live_prices, session_id=actor_sid)
    pos = next((p for p in port["open_positions"] if p["id"] == position_id), None)
    if not pos:
        raise HTTPException(status_code=404, detail="Open position not found")

    sym = pos["symbol"]
    ltp = live_prices.get(sym)
    if ltp is None:
        chart = await fetch_chart(sym, interval="5m", force=True)
        ltp = chart["price"]
    res = close_position(position_id, ltp, "CLOSED", session_id=actor_sid)
    live_prices[sym] = ltp
    return {"closed": res, "portfolio": get_portfolio(live_prices, session_id=actor_sid)}


@app.post("/api/paper/reset", dependencies=[Depends(require_admin)])
async def paper_reset(
    req: ResetPortfolioRequest,
    session_id: Optional[str] = Depends(get_optional_session_id),
) -> Dict[str, Any]:
    return reset_account(req.capital, session_id=session_id or "default")


@app.get("/api/screener/{symbol}")
async def get_screener_data(symbol: str, capital: float = 10000.0) -> Dict[str, Any]:
    from .indian_feeds import fetch_tickertape_stock_sync
    screener_task = fetch_screener(symbol)
    tt_task = asyncio.to_thread(fetch_tickertape_stock_sync, symbol)
    tv_task = asyncio.to_thread(fetch_tradingview_technicals_sync, symbol, None)
    quotes_task = fetch_all_quotes(force=False)
    screener, tickertape, tv_ta, quotes = await asyncio.gather(screener_task, tt_task, tv_task, quotes_task)
    fiscal_scorecard = build_fiscal_scorecard(symbol, tv_data=tv_ta, screener_data=screener)
    q = quotes.get(symbol)
    tools = None
    if q:
        tools = compute_trading_tools(
            price=q["price"],
            day_high=q["day_high"],
            day_low=q["day_low"],
            capital=capital,
        )
    return {
        "screener": screener,
        "tickertape": tickertape,
        "tradingview_ta": tv_ta,
        "fiscal_scorecard": fiscal_scorecard,
        "tools": tools,
    }


@app.get("/api/sharks")
async def get_sharks(force: bool = False) -> Dict[str, Any]:
    return await fetch_sharks_intel(force=force)


@app.post("/api/jarvis/chat")
async def jarvis_chat(req: JarvisChatRequest) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    overview, sharks_data = await asyncio.gather(market_overview(force=False), fetch_sharks_intel(force=False))
    sectors_out = _build_sectors_summary(quotes)
    scanner_rows = _build_scanner_rows(quotes, sectors_out)
    portfolio_data = get_portfolio(live_prices)

    res = await answer_jarvis_query(
        message=req.message,
        active_symbol=req.active_symbol,
        market_overview=overview,
        sectors_data=sectors_out,
        scanner_data=scanner_rows,
        stock_detail_fn=get_stock_analysis,
        portfolio_data=portfolio_data,
        sharks_data=sharks_data,
        quotes=quotes,
        autobot_status=get_autobot_status(),
    )
    _METRICS["chat_total"] += 1
    if not res.get("guardrails", {}).get("input", {}).get("allowed", True):
        _METRICS["guardrail_blocks_total"] += 1
    if res.get("langchain", {}).get("provider") not in (None, "deterministic", "blocked"):
        _METRICS["langchain_llm_total"] += 1
    return res


@app.get("/api/heatmaps")
async def get_heatmaps(force: bool = False) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=force)
    sectors_out = _build_sectors_summary(quotes)
    scanner_rows = _build_scanner_rows(quotes, sectors_out)
    sectors_by_weight = sorted(sectors_out, key=lambda x: x["nifty50_weight"], reverse=True)

    treemap_list = []
    heavyweights_map = []
    for s in sectors_by_weight:
        stocks_by_share = sorted(s["stocks"], key=lambda x: x.get("sector_share", 0.0), reverse=True)
        mapped_stocks = []
        for idx, st in enumerate(stocks_by_share, start=1):
            eff_w = round((s["nifty50_weight"] * float(st["sector_share"])) / 100.0, 2)
            imp = round((eff_w * float(st["pct_change"])) / 100.0, 4)
            item = {
                "symbol": st["symbol"],
                "short": st["symbol"].replace(".NS", ""),
                "name": st["name"],
                "price": st["price"],
                "pct_change": st["pct_change"],
                "sector_share": st["sector_share"],
                "nifty_effective_weight": eff_w,
                "nifty_impact_pct": imp,
                "heavyweight_rank": idx,
                "is_top3": idx <= 3,
                "intraday_range_pct": st["intraday_range_pct"],
                "nifty50": st["nifty50"],
            }
            mapped_stocks.append(item)
            if s["id"] in CORE_SECTOR_IDS and idx <= 3:
                heavyweights_map.append({**item, "sector_name": s["name"], "sector_weight": s["nifty50_weight"]})

        treemap_list.append({
            "id": s["id"],
            "name": s["name"],
            "is_core_sector": s["id"] in CORE_SECTOR_IDS,
            "nifty50_weight": s["nifty50_weight"],
            "equal_weight": s["equal_weight"],
            "weighted_pct_change": s["weighted_pct_change"],
            "nifty_contribution_pct": s["nifty_contribution_pct"],
            "stocks": mapped_stocks,
        })

    heavyweights_map.sort(key=lambda x: x["nifty_effective_weight"], reverse=True)
    return {
        "market": get_nse_market_status(),
        "treemap": treemap_list,
        "video_heavyweights": heavyweights_map,
        "scatter_points": [
            {
                "symbol": r["symbol"],
                "short": r["symbol"].replace(".NS", ""),
                "sector_name": r["sector_name"],
                "pct_change": r["pct_change"],
                "volatility": r["intraday_range_pct"],
                "score": r["score"],
                "price": r["price"],
            }
            for r in scanner_rows[:65]
        ],
    }


@app.get("/api/connectors")
async def connectors_overview() -> Dict[str, Any]:
    return get_connectors_overview()


@app.get("/api/delta/live")
async def delta_live_feed() -> Dict[str, Any]:
    """Live Delta Exchange India perpetuals & futures (public endpoint, no auth required)."""
    instruments = fetch_delta_live_sync()
    status = "LIVE" if instruments else "UNAVAILABLE"
    return {
        "status": status,
        "count": len(instruments),
        "instruments": instruments,
        "source": "Delta Exchange India Public API (api.india.delta.exchange)",
        "note": "Add Delta API Key & Secret in Connectors to enable account wallet & order features.",
    }


@app.post("/api/connectors/settings", dependencies=[Depends(require_admin)])
async def update_connector_settings(req: ConnectorSettingsRequest) -> Dict[str, Any]:
    fields = [
        "openai_base_url",
        "alert_webhook_url",
        "telegram_chat_id",
        "dhan_client_id",
        "ollama_url",
        "ollama_model",
        "fyers_app_id",
        "broker_mode",
    ]
    try:
        for f in fields:
            val = getattr(req, f)
            if val is not None:
                set_setting(f, val.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_connectors_overview()


@app.post("/api/connectors/test-alert", dependencies=[Depends(require_admin)])
async def test_alert_webhook() -> Dict[str, Any]:
    try:
        res = dispatch_alert_webhook(
            "J.A.R.V.I.S. Live Alert Connected",
            "Live trading & AI predictor webhook/Telegram dispatch verified.",
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/connectors/broadcast-signal", dependencies=[Depends(require_admin)])
async def broadcast_signal(req: BroadcastSignalRequest) -> Dict[str, Any]:
    try:
        msg = (
            f"Signal: {req.action} (Score {req.conviction}%)\n"
            f"Entry: {req.entry} | Stop Loss: {req.stop_loss}\n"
            f"Target 1: {req.target_1} | Target 2: {req.target_2}"
        )
        return dispatch_alert_webhook(f"J.A.R.V.I.S. Setup — {req.symbol}", msg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/paper/export.csv")
async def export_paper_csv(session_id: Optional[str] = Depends(get_optional_session_id)) -> Response:
    quotes = await fetch_all_quotes(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    port = get_portfolio(live_prices, session_id=session_id or "default")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Symbol", "Side", "Product", "Qty", "Entry", "Exit/LTP", "SL", "Target", "Status", "PnL", "Opened At", "Closed At", "Notes"])
    for p in port["open_positions"] + port["closed_trades"]:
        writer.writerow([
            p["id"], p["symbol"], p["side"], p["product"], p["qty"],
            p["entry_price"], p.get("exit_price") or p.get("ltp"),
            p.get("stop_loss"), p.get("target_price"), p["status"],
            p.get("unrealized_pnl") if p["status"] == "OPEN" else p.get("realized_pnl"),
            p["opened_at"], p.get("closed_at") or "", p.get("notes") or "",
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jarvis_trade_journal.csv"},
    )


@app.post("/api/webhook/tradingview")
async def tradingview_webhook(request: Request, req: TradingViewWebhookRequest) -> Dict[str, Any]:
    raw_body = await request.body()
    if len(raw_body) > 16384:
        raise HTTPException(status_code=413, detail="Webhook payload exceeds 16KB limit")

    expected = os.getenv("TRADINGVIEW_SECRET", "")
    if not expected:
        raise HTTPException(status_code=503, detail="TradingView webhook secret is not configured")
    if not req.secret or not secrets.compare_digest(req.secret, expected):
        raise HTTPException(status_code=403, detail="Invalid TradingView webhook secret")

    sym = req.symbol.upper().strip()
    if not sym.endswith(".NS") and not sym.startswith("^") and sym not in ("NVDA", "AAPL", "TSLA", "BTC-USD", "GC=F"):
        sym = f"{sym}.NS"

    quotes = await fetch_all_quotes(force=False)
    live_price = quotes.get(sym, {}).get("price") or req.price
    executed = False

    if req.auto_execute_paper and live_price:
        side = "LONG" if req.action.upper() in ("BUY", "LONG") else "SHORT"
        place_order(
            symbol=sym,
            side=side,
            qty=max(1, req.qty),
            live_price=float(live_price),
            product="MIS",
            notes=f"Webhook: {req.strategy}",
        )
        executed = True

    event_id = log_webhook_event(
        source="TradingView",
        symbol=sym,
        action=req.action.upper(),
        price=float(live_price) if live_price else None,
        payload=req.model_dump(exclude={"secret"}),
        executed=executed,
    )
    return {"status": "received", "event_id": event_id, "symbol": sym, "live_price": live_price, "executed_paper": executed}


@app.websocket("/ws/live/{symbol}")
async def websocket_live(websocket: WebSocket, symbol: str, interval: str = "5m") -> None:
    await websocket.accept()
    try:
        while True:
            market = get_nse_market_status()
            try:
                chart_data, quotes = await asyncio.gather(
                    fetch_chart(symbol, interval=interval, force=market["is_open"]),
                    fetch_all_quotes(force=market["is_open"]),
                )
                live_prices = {s: q["price"] for s, q in quotes.items()}
                live_prices[symbol] = chart_data["price"]
                portfolio = get_portfolio(live_prices)

                df = chart_data["df"]
                last_row = df.iloc[-1]
                benchmarks = [
                    {**quotes[b["symbol"]], "short": b["short"]}
                    for b in BENCHMARK_INDICES
                    if b["symbol"] in quotes
                ]
                await websocket.send_json({
                    "type": "tick",
                    "market": market,
                    "symbol": symbol,
                    "price": chart_data["price"],
                    "change": chart_data["change"],
                    "pct_change": chart_data["pct_change"],
                    "last_trade_ist": chart_data["last_trade_ist"],
                    "latest_candle": {
                        "time": int(last_row["time"]),
                        "open": round(float(last_row["open"]), 2),
                        "high": round(float(last_row["high"]), 2),
                        "low": round(float(last_row["low"]), 2),
                        "close": round(float(last_row["close"]), 2),
                    },
                    "benchmarks": benchmarks,
                    "us_indices": _build_us_indices(quotes),
                    "gold_live": _build_gold_live(quotes),
                    "silver_live": _build_silver_live(quotes),
                    "portfolio": portfolio,
                })
            except WebSocketDisconnect:
                return
            except Exception as exc:
                try:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                except (WebSocketDisconnect, RuntimeError):
                    return

            await asyncio.sleep(4.0 if market["is_open"] else 15.0)
    except WebSocketDisconnect:
        return


# Serve compiled React frontend if available
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")
if os.path.isdir(FRONTEND_DIST):
    assets_dir = os.path.join(FRONTEND_DIST, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        target = os.path.join(FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(target):
            return FileResponse(target)
        return FileResponse(
            os.path.join(FRONTEND_DIST, "index.html"),
            headers={"Cache-Control": "no-cache, must-revalidate"},
        )

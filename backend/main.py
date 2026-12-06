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
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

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
from .auto_trader import get_autobot_status, run_autobot_cycle, set_autobot_enabled
from .early_warning import compute_early_warning
from .paper_trader import close_position, get_portfolio, place_order, reset_account
from .predictor import run_ml_prediction
from .ai_insights import compute_ai_insights
from .quant_algos import compute_all_strategies
from .screener_tools import compute_trading_tools, fetch_screener
from .sectors import BENCHMARK_INDICES, CORE_SECTOR_IDS, GLOBAL_WATCHLIST, SECTORS, SYMBOL_LOOKUP, US_BENCHMARK_INDICES
from .sharks_intel import fetch_sharks_intel
from .technicals import compute_technicals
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
_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)
_RATE_PROTECTED_PREFIXES = ("/api/jarvis/chat", "/api/paper/", "/api/connectors/")


def _check_rate_limit(client_ip: str, path: str) -> Optional[int]:
    if _RATE_LIMIT_PER_MIN <= 0 or not path.startswith(_RATE_PROTECTED_PREFIXES):
        return None
    now = time.time()
    bucket = _RATE_BUCKETS[f"{client_ip}:{path.split('/')[2]}"]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= _RATE_LIMIT_PER_MIN:
        retry_after = max(1, int(60 - (now - bucket[0])))
        return retry_after
    bucket.append(now)
    return None


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def observability_and_security_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    client_ip = request.client.host if request.client else "unknown"

    retry_after = _check_rate_limit(client_ip, request.url.path)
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
async def readiness_check() -> Dict[str, Any]:
    """Production readiness probe checking DB, LangChain, and market universe."""
    db_ok = True
    try:
        get_setting("gemini_api_key", "")
    except Exception:
        db_ok = False
    lc = get_langchain_status()
    return {
        "ready": db_ok and lc["ready"],
        "checks": {
            "sqlite_store": "ok" if db_ok else "error",
            "langchain_lcel": "ok" if lc["ready"] else "error",
            "guardrails": "active",
            "universe_symbols": len(SYMBOL_LOOKUP),
        },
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


@app.post("/api/paper/autobot/toggle")
async def paper_autobot_toggle(enabled: bool = Query(...)) -> Dict[str, Any]:
    return set_autobot_enabled(enabled)


@app.post("/api/paper/autobot/run")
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
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_base_url: Optional[str] = None
    alert_webhook_url: Optional[str] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    tradingview_secret: Optional[str] = None
    kite_api_key: Optional[str] = None
    dhan_client_id: Optional[str] = None
    alpaca_key_id: Optional[str] = None
    alpaca_secret_key: Optional[str] = None
    delta_api_key: Optional[str] = None
    delta_api_secret: Optional[str] = None
    finnhub_api_key: Optional[str] = None
    alpha_vantage_api_key: Optional[str] = None
    news_api_key: Optional[str] = None
    fred_api_key: Optional[str] = None
    huggingface_api_token: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    angel_api_key: Optional[str] = None
    upstox_api_key: Optional[str] = None
    fyers_app_id: Optional[str] = None
    polygon_api_key: Optional[str] = None
    twelvedata_api_key: Optional[str] = None
    broker_mode: Optional[str] = None


class BroadcastSignalRequest(BaseModel):
    symbol: str
    action: str
    entry: float
    stop_loss: float
    target_1: float
    target_2: float
    conviction: float


class TradingViewWebhookRequest(BaseModel):
    symbol: str
    action: str
    price: Optional[float] = None
    qty: int = 2
    secret: Optional[str] = None
    auto_execute_paper: bool = False
    strategy: str = "TradingView Alert"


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
        chart_data, quotes = await asyncio.gather(chart_task, quotes_task)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    t_ai_start = time.perf_counter()
    tech = compute_technicals(chart_data["df"], interval=interval)
    ml_pred = run_ml_prediction(tech["df"], interval=interval, steps_ahead=24)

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
        "tools": tools,
    }


@app.get("/api/search")
async def search(q: str = Query(..., min_length=1)) -> Dict[str, Any]:
    hits = await search_symbols(q)
    return {"query": q, "results": hits}


@app.get("/api/news/{symbol}")
async def stock_news(symbol: str) -> Dict[str, Any]:
    items = await fetch_live_news(symbol)
    return {"symbol": symbol, "items": items}


@app.get("/api/paper/portfolio")
async def paper_portfolio() -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    return get_portfolio(live_prices)


@app.post("/api/paper/order")
async def paper_place_order(req: PaperOrderRequest) -> Dict[str, Any]:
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
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    live_prices[req.symbol] = live_price
    return {"order": res, "portfolio": get_portfolio(live_prices)}


@app.post("/api/paper/close/{position_id}")
async def paper_close(position_id: int) -> Dict[str, Any]:
    quotes = await fetch_all_quotes(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    port = get_portfolio(live_prices)
    pos = next((p for p in port["open_positions"] if p["id"] == position_id), None)
    if not pos:
        raise HTTPException(status_code=404, detail="Open position not found")

    sym = pos["symbol"]
    ltp = live_prices.get(sym)
    if ltp is None:
        chart = await fetch_chart(sym, interval="5m", force=True)
        ltp = chart["price"]
    res = close_position(position_id, ltp, "CLOSED")
    live_prices[sym] = ltp
    return {"closed": res, "portfolio": get_portfolio(live_prices)}


@app.post("/api/paper/reset")
async def paper_reset(req: ResetPortfolioRequest) -> Dict[str, Any]:
    return reset_account(req.capital)


@app.get("/api/screener/{symbol}")
async def get_screener_data(symbol: str, capital: float = 10000.0) -> Dict[str, Any]:
    screener = await fetch_screener(symbol)
    quotes = await fetch_all_quotes(force=False)
    q = quotes.get(symbol)
    tools = None
    if q:
        tools = compute_trading_tools(
            price=q["price"],
            day_high=q["day_high"],
            day_low=q["day_low"],
            capital=capital,
        )
    return {"screener": screener, "tools": tools}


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


@app.post("/api/connectors/settings")
async def update_connector_settings(req: ConnectorSettingsRequest) -> Dict[str, Any]:
    fields = [
        "gemini_api_key", "openai_api_key", "openai_base_url",
        "alert_webhook_url", "telegram_bot_token", "telegram_chat_id",
        "tradingview_secret", "kite_api_key", "dhan_client_id",
        "alpaca_key_id", "alpaca_secret_key", "delta_api_key", "delta_api_secret",
        "finnhub_api_key",
        "alpha_vantage_api_key", "news_api_key", "fred_api_key",
        "huggingface_api_token", "ollama_url", "ollama_model",
        "anthropic_api_key", "groq_api_key", "angel_api_key",
        "upstox_api_key", "fyers_app_id", "polygon_api_key", "twelvedata_api_key",
        "broker_mode",
    ]
    for f in fields:
        val = getattr(req, f)
        if val is not None:
            set_setting(f, val.strip())
    return get_connectors_overview()


@app.post("/api/connectors/test-alert")
async def test_alert_webhook() -> Dict[str, Any]:
    try:
        res = dispatch_alert_webhook(
            "J.A.R.V.I.S. Live Alert Connected",
            "Live trading & AI predictor webhook/Telegram dispatch verified.",
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/connectors/broadcast-signal")
async def broadcast_signal(req: BroadcastSignalRequest) -> Dict[str, Any]:
    try:
        msg = (
            f"Signal: {req.action} (Conviction {req.conviction}%)\n"
            f"Entry: {req.entry} | Stop Loss: {req.stop_loss}\n"
            f"Target 1: {req.target_1} | Target 2: {req.target_2}"
        )
        return dispatch_alert_webhook(f"J.A.R.V.I.S. Setup — {req.symbol}", msg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/paper/export.csv")
async def export_paper_csv() -> Response:
    quotes = await fetch_all_quotes(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    port = get_portfolio(live_prices)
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
async def tradingview_webhook(req: TradingViewWebhookRequest) -> Dict[str, Any]:
    expected = get_setting("tradingview_secret", "jarvis-live-secret")
    if expected and req.secret and req.secret != expected:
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

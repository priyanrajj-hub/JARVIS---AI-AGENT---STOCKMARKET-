"""System Health, Readiness, Telemetry Metrics & First-Party Logo Proxy Router."""

from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Dict

from fastapi import APIRouter, Query, Response

from ..db import get_db_health
from ..langchain_pipeline import get_langchain_status
from ..market_data import get_feed_health, get_nse_market_status
from ..sectors import SYMBOL_LOOKUP
from ..telemetry import METRICS, RATE_LIMIT_PER_MIN
from ..us_universe import ALL_US_SYMBOLS

router = APIRouter()

_LOGO_CACHE: Dict[str, tuple[bytes, str]] = {}
_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,120}\.[a-z]{2,12}$")
_ALLOWED_LOGO_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/gif",
    "image/x-icon",
    "image/vnd.microsoft.icon",
    "image/bmp",
}
_LOGO_HEADERS = {
    "Cache-Control": "public, max-age=2592000, s-maxage=2592000, immutable",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}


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


@router.get("/api/logo")
async def proxy_company_logo(
    domain: str = Query(..., min_length=3, max_length=128),
    label: str = Query("JV", max_length=6),
) -> Response:
    """First-party cookie-free, long-cached company logo proxy."""
    dom = domain.strip().lower()
    if not _DOMAIN_RE.match(dom):
        return Response(
            content=_fallback_logo_svg(label),
            media_type="image/svg+xml",
            headers=_LOGO_HEADERS,
        )

    cached = _LOGO_CACHE.get(dom)
    if cached:
        body, ctype = cached
        return Response(
            content=body,
            media_type=ctype,
            headers=_LOGO_HEADERS,
        )

    from curl_cffi import requests as cffi_requests

    urls = [
        f"https://www.google.com/s2/favicons?domain={dom}&sz=128",
        f"https://icons.duckduckgo.com/ip3/{dom}.ico",
    ]
    for url in urls:
        try:
            resp = await asyncio.to_thread(cffi_requests.get, url, timeout=1.1)
            if resp.status_code == 200 and resp.content and 120 < len(resp.content) <= 524288:
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype not in _ALLOWED_LOGO_TYPES:
                    continue
                if ctype == "image/jpg":
                    ctype = "image/jpeg"
                if len(_LOGO_CACHE) < 600:
                    _LOGO_CACHE[dom] = (resp.content, ctype)
                return Response(
                    content=resp.content,
                    media_type=ctype,
                    headers=_LOGO_HEADERS,
                )
        except Exception:
            continue

    svg_bytes = _fallback_logo_svg(label)
    if len(_LOGO_CACHE) < 600:
        _LOGO_CACHE[dom] = (svg_bytes, "image/svg+xml")
    return Response(
        content=svg_bytes,
        media_type="image/svg+xml",
        headers=_LOGO_HEADERS,
    )


@router.get("/api/health")
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "version": "2.2.0",
        "runtime": "vercel" if os.environ.get("VERCEL") else "local",
        "langchain": get_langchain_status(),
        "feed_health": get_feed_health(),
    }


@router.get("/api/ready")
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
            "pe_screener": "active",
            "alerts_engine": "active",
            "nse_symbols": len(SYMBOL_LOOKUP),
            "us_symbols": len(ALL_US_SYMBOLS),
            "universe_symbols": len(SYMBOL_LOOKUP) + len(ALL_US_SYMBOLS),
        },
        "db": db_health,
        "market": get_nse_market_status(),
    }


@router.get("/api/metrics")
async def service_metrics() -> Dict[str, Any]:
    """Structured observability metrics for requests, latency, guardrails, and LangChain."""
    import time

    total = METRICS["requests_total"]
    avg_ms = round(METRICS["latency_ms_sum"] / total, 2) if total else 0.0
    return {
        "uptime_sec": round(time.time() - METRICS["started_at"], 1),
        "requests_total": total,
        "requests_2xx": METRICS["requests_2xx"],
        "requests_4xx": METRICS["requests_4xx"],
        "requests_5xx": METRICS["requests_5xx"],
        "rate_limited_total": METRICS["rate_limited_total"],
        "avg_latency_ms": avg_ms,
        "chat_total": METRICS["chat_total"],
        "guardrail_blocks_total": METRICS["guardrail_blocks_total"],
        "langchain_llm_total": METRICS["langchain_llm_total"],
        "rate_limit_per_min": RATE_LIMIT_PER_MIN,
    }

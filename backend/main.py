"""
J.A.R.V.I.S. AI Agent — Modular FastAPI Application Entrypoint.
Wires security middleware (CORS, CSP, HSTS, rate limiting), structured JSON logging,
domain routers (system, market, paper, connectors, webhooks, ai), and static SPA hosting.
"""

from __future__ import annotations

import os
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .auth import extract_client_ip
from .market_data import fetch_all_quotes, fetch_chart, get_nse_market_status
from .paper_trader import get_portfolio
from .routers import ai, connectors, market, paper, system, webhooks
from .routers.market import websocket_live
from .services import (
    build_gold_live as _build_gold_live,
    build_silver_live as _build_silver_live,
    build_us_indices as _build_us_indices,
)
from .telemetry import API_LOGGER, METRICS, check_rate_limit, request_id_ctx

__all__ = [
    "app",
    "websocket_live",
    "fetch_chart",
    "fetch_all_quotes",
    "get_nse_market_status",
    "get_portfolio",
    "_build_us_indices",
    "_build_gold_live",
    "_build_silver_live",
]

app = FastAPI(title="J.A.R.V.I.S. Live Trading & AI Predictor", version="2.1.0")

_DEFAULT_CORS_ORIGINS = (
    "https://jarvis-ai-stockmarket.vercel.app,"
    "http://localhost:5173,"
    "http://localhost:8000,"
    "http://127.0.0.1:8000,"
    "http://127.0.0.1:8090,"
    "http://localhost:8090,"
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
    token_ctx = request_id_ctx.set(request_id)
    t0 = time.perf_counter()
    try:
        client_ip = extract_client_ip(request)

        if request.url.path.startswith("/api/webhook/"):
            cl_hdr = request.headers.get("content-length")
            if cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > 16384:
                return JSONResponse(status_code=413, content={"detail": "Webhook payload too large", "request_id": request_id})

        retry_after = check_rate_limit(client_ip, request.url.path, method=request.method)
        if retry_after is not None:
            METRICS["requests_total"] += 1
            METRICS["requests_4xx"] += 1
            METRICS["rate_limited_total"] += 1
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry shortly.", "request_id": request_id},
                headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
            )

        try:
            response = await call_next(request)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            METRICS["requests_total"] += 1
            METRICS["requests_5xx"] += 1
            METRICS["latency_ms_sum"] += elapsed_ms
            API_LOGGER.error(
                "unhandled_exception",
                extra={"request_id": request_id, "method": request.method, "path": request.url.path, "error": str(exc)},
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": f"Internal server error: {exc}", "request_id": request_id},
            )
            response.headers["X-Request-ID"] = request_id
            response.headers["Content-Security-Policy"] = _CSP_POLICY
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            return response

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        METRICS["requests_total"] += 1
        METRICS["latency_ms_sum"] += elapsed_ms
        if 200 <= response.status_code < 400:
            METRICS["requests_2xx"] += 1
        elif 400 <= response.status_code < 500:
            METRICS["requests_4xx"] += 1
        elif response.status_code >= 500:
            METRICS["requests_5xx"] += 1

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
        response.headers["Content-Security-Policy"] = _CSP_POLICY
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), geolocation=()"

        API_LOGGER.info(
            "http_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": elapsed_ms,
            },
        )
        return response
    finally:
        request_id_ctx.reset(token_ctx)


app.include_router(system.router)
app.include_router(market.router)
app.include_router(paper.router)
app.include_router(connectors.router)
app.include_router(webhooks.router)
app.include_router(ai.router)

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

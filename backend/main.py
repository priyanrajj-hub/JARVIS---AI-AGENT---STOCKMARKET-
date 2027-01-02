"""
J.A.R.V.I.S. AI Agent — Modular FastAPI Application Entrypoint.
Wires security middleware (CORS, CSP, HSTS, rate limiting), structured JSON logging,
domain routers (system, market, paper, connectors, webhooks, ai), and static SPA hosting.
"""

from __future__ import annotations

import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

if os.environ.get("VERCEL"):
    os.environ.setdefault("JOBLIB_MULTIPROCESSING", "0")

from .auth import extract_client_ip
from .automl_arena import start_daily_scheduler
from .market_data import fetch_all_quotes, fetch_chart, get_nse_market_status
from .paper_trader import get_portfolio
from .routers import ai, alerts, connectors, market, mcp, paper, system, webhooks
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

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    start_daily_scheduler()
    yield


app = FastAPI(title="J.A.R.V.I.S. Live Trading & AI Predictor", version="2.2.0", lifespan=_lifespan)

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
    allow_methods=["GET", "HEAD", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Token", "X-Session-Token", "X-Request-ID", "Mcp-Session-Id", "MCP-Protocol-Version"],
)

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https: wss: ws:; "
    "object-src 'none'; "
    "form-action 'self'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


def _apply_security_headers(response, request_id: str, elapsed_ms: float | None = None) -> None:
    response.headers["X-Request-ID"] = request_id
    if elapsed_ms is not None:
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    if "Content-Security-Policy" not in response.headers:
        response.headers["Content-Security-Policy"] = _CSP_POLICY
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"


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
                resp_413 = JSONResponse(
                    status_code=413,
                    content={"detail": "Webhook payload too large", "request_id": request_id},
                )
                _apply_security_headers(resp_413, request_id)
                return resp_413

        retry_after = check_rate_limit(client_ip, request.url.path, method=request.method)
        if retry_after is not None:
            METRICS["requests_total"] += 1
            METRICS["requests_4xx"] += 1
            METRICS["rate_limited_total"] += 1
            resp_429 = JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry shortly.", "request_id": request_id},
                headers={"Retry-After": str(retry_after)},
            )
            _apply_security_headers(resp_429, request_id)
            return resp_429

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
                content={"detail": "Internal server error", "request_id": request_id},
            )
            _apply_security_headers(response, request_id, elapsed_ms)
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

        _apply_security_headers(response, request_id, elapsed_ms)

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
app.include_router(alerts.router)
app.include_router(paper.router)
app.include_router(connectors.router)
app.include_router(mcp.router)
app.include_router(webhooks.router)
app.include_router(ai.router)

def _register_spa_routes(target_app: FastAPI, dist_dir: str) -> None:
    resolved_dist = os.path.realpath(dist_dir)
    assets_dir = os.path.join(resolved_dist, "assets")
    if os.path.isdir(assets_dir):
        target_app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")
    images_dir = os.path.join(resolved_dist, "images")
    if os.path.isdir(images_dir):
        target_app.mount("/images", StaticFiles(directory=images_dir), name="images")

    @target_app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_favicon():
        icon_path = os.path.join(resolved_dist, "images", "jarvis-emblem.webp")
        if os.path.isfile(icon_path):
            return FileResponse(
                icon_path,
                media_type="image/webp",
                headers={"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"},
            )
        return JSONResponse(status_code=404, content={"detail": "Favicon not found"})

    @target_app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
    async def serve_spa(full_path: str):
        normalized = full_path.lstrip("/")
        if normalized == "api" or normalized.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "API endpoint not found"})

        if normalized:
            candidate = os.path.realpath(os.path.join(resolved_dist, normalized))
            try:
                in_dist = os.path.commonpath([resolved_dist, candidate]) == resolved_dist
            except ValueError:
                in_dist = False
            if not in_dist:
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            if os.path.isfile(candidate):
                if normalized.startswith("assets/"):
                    cache_hdr = "public, max-age=31536000, immutable"
                elif normalized.startswith("images/"):
                    cache_hdr = "public, max-age=604800, stale-while-revalidate=86400"
                elif normalized in ("manifest.json", "robots.txt", "sitemap.xml", "llms.txt", ".well-known/security.txt"):
                    cache_hdr = "public, max-age=3600, stale-while-revalidate=86400"
                else:
                    cache_hdr = "public, max-age=300"
                media_type = "text/plain; charset=utf-8" if normalized in ("llms.txt", ".well-known/security.txt") else None
                return FileResponse(candidate, media_type=media_type, headers={"Cache-Control": cache_hdr})
            if normalized.startswith("assets/") or normalized.startswith("images/"):
                return JSONResponse(status_code=404, content={"detail": "Asset not found"})

        return FileResponse(
            os.path.join(resolved_dist, "index.html"),
            headers={"Cache-Control": "no-cache, must-revalidate"},
        )


# Serve compiled React frontend if available
FRONTEND_DIST = os.path.realpath(os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist"))
if os.path.isdir(FRONTEND_DIST):
    _register_spa_routes(app, FRONTEND_DIST)

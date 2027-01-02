"""
Structured JSON Logging, Request-ID Correlation, Metrics & Rate Limiting.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, Optional

from .guardrails import redact_secrets_and_pii

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class JsonSanitizedFormatter(logging.Formatter):
    """Structured JSON formatter that strips any secrets/PII from messages and extras."""

    def format(self, record: logging.LogRecord) -> str:
        raw_msg = record.getMessage()
        clean_msg, _, _ = redact_secrets_and_pii(raw_msg)
        payload: Dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", request_id_ctx.get("-")),
            "message": clean_msg,
        }
        for attr in ("method", "path", "status", "latency_ms"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val
        if record.exc_info:
            exc_txt = self.formatException(record.exc_info)
            clean_exc, _, _ = redact_secrets_and_pii(exc_txt)
            payload["exception"] = clean_exc
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("jarvis")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonSanitizedFormatter())
        logger.addHandler(handler)
    logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    logger.propagate = False
    return logger


API_LOGGER = configure_logging()

METRICS: Dict[str, Any] = {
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

RATE_LIMIT_PER_MIN = int(os.environ.get("JARVIS_RATE_LIMIT_PER_MIN", "60"))
WRITE_RATE_LIMIT_PER_MIN = int(os.environ.get("JARVIS_WRITE_RATE_LIMIT_PER_MIN", "20"))
AI_RATE_LIMIT_PER_MIN = int(os.environ.get("JARVIS_AI_RATE_LIMIT_PER_MIN", "15"))

# NOTE: In-memory sliding-window buckets are per serverless instance on Vercel.
# Set ENABLE_REDIS_RATE_LIMIT=1 with UPSTASH_REDIS_REST_URL + UPSTASH_REDIS_REST_TOKEN
# for shared cross-instance rate limiting across serverless workers.
_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)
_RATE_PROTECTED_PREFIXES = ("/api/jarvis/chat", "/api/paper/", "/api/connectors/", "/api/webhook/", "/api/mcp/tools/", "/api/ai/automl/")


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


def check_rate_limit(client_ip: str, path: str, method: str = "GET") -> Optional[int]:
    if RATE_LIMIT_PER_MIN <= 0 or not path.startswith(_RATE_PROTECTED_PREFIXES):
        return None
    if path.startswith("/api/jarvis/chat"):
        limit = max(1, AI_RATE_LIMIT_PER_MIN)
    elif method.upper() == "POST" or path.startswith("/api/webhook/"):
        limit = max(1, WRITE_RATE_LIMIT_PER_MIN)
    else:
        limit = RATE_LIMIT_PER_MIN

    bucket_key = f"{client_ip}:{path.split('/')[2]}:{'W' if method.upper() == 'POST' else 'R'}"
    redis_res = _check_redis_rate_limit(bucket_key, limit)
    if redis_res is not None:
        return redis_res if redis_res > 0 else None

    now = time.time()
    if len(_RATE_BUCKETS) > 1000:
        stale_keys = [k for k, dq in _RATE_BUCKETS.items() if not dq or now - dq[-1] > 120.0]
        for k in stale_keys:
            _RATE_BUCKETS.pop(k, None)
    bucket = _RATE_BUCKETS[bucket_key]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        return max(1, int(60 - (now - bucket[0])))
    bucket.append(now)
    return None

"""
Plugins, Webhooks & External Connectors Manager (SQLite Persisted).
Manages:
  - Optional Google Gemini API key for grounded RAG synthesis
  - TradingView Live Webhook Receiver & Event Log
  - Discord / Telegram / Custom Webhook Alert Dispatcher
  - Broker Adapter Readiness (Zerodha Kite, Dhan, Upstox)
  - GitHub & CodeRabbit CI/Review status
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

from curl_cffi import requests as cffi_requests

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.path.join(ROOT_DIR, "data", "jarvis_trading.db")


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


def log_webhook_event(source: str, symbol: str, action: str, price: Optional[float], payload: Dict[str, Any], executed: bool = False) -> int:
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
    alert_webhook = get_setting("alert_webhook_url")
    tv_secret = get_setting("tradingview_secret", "jarvis-live-secret")
    broker_mode = get_setting("broker_mode", "PAPER_LIVE")

    return {
        "github_coderabbit": _get_git_status(),
        "connectors": [
            {
                "id": "yahoo_live_feed",
                "name": "Live NSE & Global Market Feed",
                "status": "CONNECTED",
                "detail": "Real-time 1m/5m/15m OHLCV, WebSocket tick streaming & RSS news",
            },
            {
                "id": "rag_verifier",
                "name": "Zero-Hallucination RAG Pipeline",
                "status": "CONNECTED",
                "detail": "TF-IDF hybrid retrieval + live snapshot binding + numeric verifier",
            },
            {
                "id": "coderabbit",
                "name": "CodeRabbit AI PR Reviewer",
                "status": "CONFIGURED" if os.path.isfile(os.path.join(ROOT_DIR, ".coderabbit.yaml")) else "PENDING",
                "detail": ".coderabbit.yaml + GitHub Actions CI active for automated code reviews",
            },
            {
                "id": "gemini_llm",
                "name": "Google Gemini Grounded Synthesis",
                "status": "CONNECTED" if gemini_key else "OPTIONAL",
                "detail": "API key set (strictly bound to RAG evidence)" if gemini_key else "Using built-in deterministic zero-hallucination engine (add optional key to enable LLM prose)",
            },
            {
                "id": "tradingview_webhook",
                "name": "TradingView Live Alert Webhook",
                "status": "READY",
                "detail": "POST /api/webhook/tradingview receives live PineScript alerts",
            },
            {
                "id": "alert_dispatcher",
                "name": "Discord / Slack / Webhook Alerts",
                "status": "CONNECTED" if alert_webhook else "NOT_CONFIGURED",
                "detail": "Dispatches live trade setups & SL/Target alerts" if alert_webhook else "Configure webhook URL to push trade signals externally",
            },
            {
                "id": "broker_bridge",
                "name": "Broker Bridge (Kite / Dhan / Upstox)",
                "status": broker_mode,
                "detail": "Active in Paper Live Mode (live market prices, zero real capital risk)",
            },
        ],
        "settings": {
            "has_gemini_key": bool(gemini_key),
            "alert_webhook_url": alert_webhook,
            "tradingview_secret": tv_secret,
            "broker_mode": broker_mode,
        },
        "recent_webhooks": get_webhook_events(15),
    }


def dispatch_alert_webhook(title: str, message: str) -> Dict[str, Any]:
    url = get_setting("alert_webhook_url")
    if not url:
        raise ValueError("No Discord/Slack/Custom Alert Webhook URL configured.")
    payload = {"content": f"**{title}**\n{message}", "text": f"*{title}*\n{message}"}
    resp = cffi_requests.post(url, json=payload, timeout=8)
    return {"status_code": resp.status_code, "ok": 200 <= resp.status_code < 300}


def gemini_grounded_synthesis(query: str, retrieved_chunks: List[Dict[str, Any]]) -> Optional[str]:
    """
    If user configured a Gemini API key, synthesize a grounded reply using ONLY
    the retrieved RAG chunks, citing chunk IDs and never inventing numbers.
    """
    api_key = get_setting("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        return None

    context_str = "\n\n".join(f"[{c['id']}] {c['title']}: {c['content']}" for c in retrieved_chunks)
    prompt = (
        "You are J.A.R.V.I.S., a strict zero-hallucination trading analyst.\n"
        "RULES:\n"
        "1. Answer ONLY using facts and numbers present in the EVIDENCE below.\n"
        "2. Cite chunk IDs inline like [LIVE-STOCK], [KB-VIDEO-02].\n"
        "3. If a metric is missing from EVIDENCE, state 'Not available in live evidence'. Never guess numbers.\n\n"
        f"EVIDENCE:\n{context_str}\n\nUSER QUESTION: {query}"
    )
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        resp = cffi_requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1}},
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return text.strip()
    except Exception:
        return None
    return None

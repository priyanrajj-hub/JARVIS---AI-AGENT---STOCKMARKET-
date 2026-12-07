"""
Unified Thread-Safe SQLite Database Layer for J.A.R.V.I.S.
Eliminates 'database is locked' errors via:
  - Process-wide reentrant threading lock (RLock)
  - SQLite WAL journal mode + 15s busy_timeout
  - Automatic retry on transient SQLITE_BUSY / OperationalError
  - Unified schema initialization across Paper Desk, Auto-Bot, Connectors,
    09:30 Anchored Predictions, Accuracy Calibration, and Persistent RAG Memory.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
_IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


def get_db_path() -> str:
    env_path = os.environ.get("JARVIS_DB_PATH")
    if env_path:
        return env_path
    if _IS_SERVERLESS:
        return "/tmp/jarvis_trading.db"
    return os.path.join(ROOT_DIR, "data", "jarvis_trading.db")


DB_PATH = get_db_path()
DEFAULT_CAPITAL = 10000.0
MIN_CAPITAL = 10000.0

_DB_RLOCK = threading.RLock()
_INITIALIZED_PATHS: set[str] = set()


def _open_raw_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = db_path or get_db_path()
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(
        target,
        timeout=15.0,
        check_same_thread=False,
        isolation_level="DEFERRED",
    )
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
    except sqlite3.OperationalError:
        # Some read-only/ephemeral filesystems disallow WAL; busy_timeout still helps
        pass
    return conn


@contextmanager
def db_session(write: bool = True, retries: int = 4) -> Iterator[sqlite3.Connection]:
    """
    Thread-safe, retry-protected SQLite context manager.
    Commits on clean exit when write=True, rolls back on exception, and always closes.
    """
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        with _DB_RLOCK:
            conn: Optional[sqlite3.Connection] = None
            try:
                conn = _open_raw_conn()
                yield conn
                if write:
                    conn.commit()
                return
            except sqlite3.OperationalError as exc:
                if conn is not None:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                msg = str(exc).lower()
                last_err = exc
                if ("locked" in msg or "busy" in msg) and attempt < retries - 1:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                raise
            except Exception:
                if conn is not None:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                raise
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
    if last_err:
        raise last_err


def init_all_tables(force: bool = False) -> None:
    """Create all J.A.R.V.I.S. tables idempotently under the unified lock."""
    target = get_db_path()
    with _DB_RLOCK:
        if not force and target in _INITIALIZED_PATHS and os.path.exists(target):
            return
        with db_session(write=True) as conn:
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    starting_capital REAL NOT NULL,
                    cash_balance REAL NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS positions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    product TEXT NOT NULL,
                    qty INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    stop_loss REAL,
                    target_price REAL,
                    margin_used REAL NOT NULL,
                    status TEXT NOT NULL,
                    exit_price REAL,
                    realized_pnl REAL DEFAULT 0.0,
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    notes TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS autobot_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    enabled INTEGER NOT NULL DEFAULT 1,
                    min_conviction REAL NOT NULL DEFAULT 75.0,
                    max_positions INTEGER NOT NULL DEFAULT 6,
                    last_run_ist TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS autobot_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    market TEXT NOT NULL,
                    action TEXT NOT NULL,
                    conviction REAL NOT NULL,
                    price REAL NOT NULL,
                    qty INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS connector_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            cur.execute("""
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
            # 09:30 AM Anchored Daily Predictions & Self-Correction Residuals
            cur.execute("""
                CREATE TABLE IF NOT EXISTS session_predictions (
                    symbol TEXT NOT NULL,
                    session_date TEXT NOT NULL,
                    anchor_time_ist TEXT NOT NULL,
                    anchor_price REAL NOT NULL,
                    anchor_pred_close REAL NOT NULL,
                    anchor_pred_high REAL NOT NULL,
                    anchor_pred_low REAL NOT NULL,
                    anchor_bias TEXT NOT NULL,
                    anchor_confidence REAL NOT NULL,
                    model_version TEXT NOT NULL,
                    actual_close REAL,
                    actual_high REAL,
                    actual_low REAL,
                    close_error_pct REAL,
                    high_error_pct REAL,
                    low_error_pct REAL,
                    direction_correct INTEGER,
                    metadata_json TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (symbol, session_date)
                )
            """)
            # Persistent RAG Memory / Indexed Documents
            cur.execute("""
                CREATE TABLE IF NOT EXISTS rag_documents (
                    doc_id TEXT PRIMARY KEY,
                    symbol TEXT,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT,
                    updated_at TEXT NOT NULL
                )
            """)

            row = cur.execute("SELECT id, starting_capital FROM account WHERE id = 1").fetchone()
            now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
            if not row:
                cur.execute(
                    "INSERT INTO account (id, starting_capital, cash_balance, updated_at) VALUES (1, ?, ?, ?)",
                    (DEFAULT_CAPITAL, DEFAULT_CAPITAL, now),
                )
            else:
                pos_count = cur.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
                if float(row["starting_capital"]) == 500000.0 and pos_count == 0:
                    cur.execute(
                        "UPDATE account SET starting_capital = ?, cash_balance = ?, updated_at = ? WHERE id = 1",
                        (DEFAULT_CAPITAL, DEFAULT_CAPITAL, now),
                    )

            bot_row = cur.execute("SELECT id FROM autobot_state WHERE id = 1").fetchone()
            if not bot_row:
                cur.execute(
                    "INSERT INTO autobot_state (id, enabled, min_conviction, max_positions) VALUES (1, 1, 75.0, 6)"
                )
        _INITIALIZED_PATHS.add(target)


def get_session_prediction(symbol: str, session_date: str) -> Optional[Dict[str, Any]]:
    init_all_tables()
    with db_session(write=False) as conn:
        row = conn.execute(
            "SELECT * FROM session_predictions WHERE symbol = ? AND session_date = ?",
            (symbol, session_date),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        if d.get("metadata_json"):
            try:
                d["metadata"] = json.loads(d["metadata_json"])
            except Exception:
                d["metadata"] = {}
        return d


def upsert_session_prediction(record: Dict[str, Any]) -> None:
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    meta_json = json.dumps(record.get("metadata") or {})
    with db_session(write=True) as conn:
        conn.execute(
            """
            INSERT INTO session_predictions (
                symbol, session_date, anchor_time_ist, anchor_price,
                anchor_pred_close, anchor_pred_high, anchor_pred_low,
                anchor_bias, anchor_confidence, model_version,
                actual_close, actual_high, actual_low,
                close_error_pct, high_error_pct, low_error_pct,
                direction_correct, metadata_json, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, session_date) DO UPDATE SET
                actual_close = COALESCE(excluded.actual_close, session_predictions.actual_close),
                actual_high = COALESCE(excluded.actual_high, session_predictions.actual_high),
                actual_low = COALESCE(excluded.actual_low, session_predictions.actual_low),
                close_error_pct = COALESCE(excluded.close_error_pct, session_predictions.close_error_pct),
                high_error_pct = COALESCE(excluded.high_error_pct, session_predictions.high_error_pct),
                low_error_pct = COALESCE(excluded.low_error_pct, session_predictions.low_error_pct),
                direction_correct = COALESCE(excluded.direction_correct, session_predictions.direction_correct),
                updated_at = excluded.updated_at
            """,
            (
                record["symbol"],
                record["session_date"],
                record["anchor_time_ist"],
                float(record["anchor_price"]),
                float(record["anchor_pred_close"]),
                float(record["anchor_pred_high"]),
                float(record["anchor_pred_low"]),
                record["anchor_bias"],
                float(record["anchor_confidence"]),
                record.get("model_version", "v3-ml-dl"),
                record.get("actual_close"),
                record.get("actual_high"),
                record.get("actual_low"),
                record.get("close_error_pct"),
                record.get("high_error_pct"),
                record.get("low_error_pct"),
                record.get("direction_correct"),
                meta_json,
                now,
            ),
        )


def get_recent_prediction_calibration(symbol: str, limit: int = 20) -> Dict[str, Any]:
    """Read historical prediction residuals for online self-correction."""
    init_all_tables()
    with db_session(write=False) as conn:
        rows = conn.execute(
            """
            SELECT session_date, anchor_price, anchor_pred_close, anchor_pred_high, anchor_pred_low,
                   actual_close, actual_high, actual_low, close_error_pct, high_error_pct, low_error_pct, direction_correct
            FROM session_predictions
            WHERE symbol = ? AND actual_close IS NOT NULL
            ORDER BY session_date DESC
            LIMIT ?
            """,
            (symbol, limit),
        ).fetchall()
    items = [dict(r) for r in rows]
    if not items:
        return {"count": 0, "mean_close_bias_pct": 0.0, "mean_high_bias_pct": 0.0, "mean_low_bias_pct": 0.0, "live_dir_acc_pct": None, "history": []}
    close_errs = [float(r["close_error_pct"]) for r in items if r.get("close_error_pct") is not None]
    high_errs = [float(r["high_error_pct"]) for r in items if r.get("high_error_pct") is not None]
    low_errs = [float(r["low_error_pct"]) for r in items if r.get("low_error_pct") is not None]
    dirs = [int(r["direction_correct"]) for r in items if r.get("direction_correct") is not None]
    return {
        "count": len(items),
        "mean_close_bias_pct": round(sum(close_errs) / len(close_errs), 4) if close_errs else 0.0,
        "mean_high_bias_pct": round(sum(high_errs) / len(high_errs), 4) if high_errs else 0.0,
        "mean_low_bias_pct": round(sum(low_errs) / len(low_errs), 4) if low_errs else 0.0,
        "live_dir_acc_pct": round((sum(dirs) / len(dirs)) * 100.0, 1) if dirs else None,
        "history": items[:10],
    }


def upsert_rag_document(
    doc_id: str,
    title: str,
    category: str,
    content: str,
    symbol: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with db_session(write=True) as conn:
        conn.execute(
            """
            INSERT INTO rag_documents (doc_id, symbol, category, title, content, metadata_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_id) DO UPDATE SET
                symbol = excluded.symbol,
                category = excluded.category,
                title = excluded.title,
                content = excluded.content,
                metadata_json = excluded.metadata_json,
                updated_at = excluded.updated_at
            """,
            (doc_id, symbol, category, title, content, json.dumps(metadata or {}), now),
        )


def load_rag_documents(symbol: Optional[str] = None, limit: int = 40) -> List[Dict[str, Any]]:
    init_all_tables()
    with db_session(write=False) as conn:
        if symbol:
            rows = conn.execute(
                """
                SELECT doc_id, symbol, category, title, content, updated_at
                FROM rag_documents
                WHERE symbol IS NULL OR symbol = ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (symbol, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT doc_id, symbol, category, title, content, updated_at FROM rag_documents ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [
        {
            "id": r["doc_id"],
            "title": r["title"],
            "category": r["category"],
            "content": r["content"],
            "symbol": r["symbol"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def get_db_health() -> Dict[str, Any]:
    """Return live SQLite DB health, WAL mode, and row counts for diagnostics."""
    init_all_tables()
    with db_session(write=False) as conn:
        jm = conn.execute("PRAGMA journal_mode").fetchone()
        counts = {}
        for tbl in ("positions", "autobot_logs", "session_predictions", "rag_documents", "connector_settings", "webhook_events"):
            counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
    return {
        "ok": True,
        "path": get_db_path(),
        "journal_mode": jm[0] if jm else "unknown",
        "counts": counts,
    }


init_all_tables()

"""
Unified SQLAlchemy 2.x Database Layer for J.A.R.V.I.S.
Supports PostgreSQL (Neon / Vercel Postgres / Supabase via DATABASE_URL) in production
and local SQLite (with WAL + RLock + retry for zero lock errors) in development/tests.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import (
    Boolean,
    Float,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    create_engine,
    desc,
    event,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
_IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))

_PG_LIBPQ_PARAMS = frozenset(
    {"sslmode", "ssl", "channel_binding", "pgbouncer", "connect_timeout", "target_session_attrs"}
)
_MANAGED_PG_SSL_SUFFIXES = (
    ".supabase.co",
    ".supabase.com",
    ".pooler.supabase.com",
    ".neon.tech",
    ".render.com",
    ".vercel-storage.com",
)
_CRED_URL_RE = re.compile(r"([a-zA-Z0-9+.-]+://[^:/\s]+:)([^@\s]+)(@)")


def _load_local_env() -> None:
    """Load .env / .env.local without overriding real process env vars."""
    if _IS_SERVERLESS or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    try:
        from dotenv import load_dotenv
    except Exception:
        return
    for fname in (".env", ".env.local"):
        fpath = os.path.join(ROOT_DIR, fname)
        if os.path.isfile(fpath):
            load_dotenv(fpath, override=False)


_load_local_env()

DEFAULT_CAPITAL = 10000.0
MIN_CAPITAL = 10000.0

_DB_RLOCK = threading.RLock()
_ENGINES: Dict[str, Engine] = {}
_SESSION_FACTORIES: Dict[str, sessionmaker] = {}
_INITIALIZED_URLS: set[str] = set()
# Alias preserved for tests that reset schema initialization tracking
_INITIALIZED_PATHS = _INITIALIZED_URLS


def get_db_path() -> str:
    env_path = os.environ.get("JARVIS_DB_PATH")
    if env_path:
        return env_path
    if _IS_SERVERLESS:
        return "/tmp/jarvis_trading.db"
    return os.path.join(ROOT_DIR, "data", "jarvis_trading.db")


DB_PATH = get_db_path()


def _parse_pg_url_and_args(raw: str) -> tuple[str, Dict[str, Any]]:
    """Normalize postgres/postgresql URIs for pg8000 and translate libpq SSL/timeout params."""
    if raw.startswith("postgres://"):
        url = "postgresql+pg8000://" + raw[len("postgres://") :]
    elif raw.startswith("postgresql://"):
        url = "postgresql+pg8000://" + raw[len("postgresql://") :]
    else:
        url = raw

    if not url.startswith("postgresql+pg8000://"):
        return url, {}

    parts = urlsplit(url)
    params = parse_qsl(parts.query, keep_blank_values=True)
    param_map = {k.lower(): v.strip().lower() for k, v in params}
    kept = [(k, v) for k, v in params if k.lower() not in _PG_LIBPQ_PARAMS]
    clean_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment))

    host = (parts.hostname or "").lower()
    sslmode = param_map.get("sslmode", "")
    ssl_flag = param_map.get("ssl", "")
    if sslmode == "disable" or ssl_flag in {"0", "false"}:
        use_ssl = False
    elif sslmode in {"require", "verify-ca", "verify-full", "prefer", "allow"} or ssl_flag in {"1", "true", "require"}:
        use_ssl = True
    else:
        use_ssl = any(host.endswith(suffix) for suffix in _MANAGED_PG_SSL_SUFFIXES)

    connect_args: Dict[str, Any] = {}
    if use_ssl:
        connect_args["ssl_context"] = ssl.create_default_context()
    ct_raw = param_map.get("connect_timeout", "")
    connect_args["timeout"] = int(ct_raw) if ct_raw.isdigit() and int(ct_raw) > 0 else 15
    return clean_url, connect_args


def get_database_url() -> str:
    """Resolve DATABASE_URL (PostgreSQL in production, SQLite locally)."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    if raw:
        clean_url, _ = _parse_pg_url_and_args(raw)
        return clean_url
    sqlite_path = get_db_path()
    parent = os.path.dirname(sqlite_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return f"sqlite:///{sqlite_path}"


def get_engine_connect_args(url: Optional[str] = None) -> Dict[str, Any]:
    """Return SQLAlchemy connect_args matching the raw DATABASE_URL (SSL/timeout for pg8000)."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    target = url or get_database_url()
    if target.startswith("sqlite"):
        return {"check_same_thread": False, "timeout": 30.0}
    if raw:
        _, args = _parse_pg_url_and_args(raw)
        return args
    _, args = _parse_pg_url_and_args(target)
    return args


def _sanitize_db_error(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {exc}"
    return _CRED_URL_RE.sub(r"\1***\3", msg)[:220]


class Base(DeclarativeBase):
    pass


class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    starting_capital: Mapped[float] = mapped_column(Float, nullable=False, default=DEFAULT_CAPITAL)
    cash_balance: Mapped[float] = mapped_column(Float, nullable=False, default=DEFAULT_CAPITAL)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, default="default", index=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    product: Mapped[str] = mapped_column(String(16), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    target_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    margin_used: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", index=True)
    exit_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    realized_pnl: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    opened_at: Mapped[str] = mapped_column(String(64), nullable=False)
    closed_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AutobotState(Base):
    __tablename__ = "autobot_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    min_conviction: Mapped[float] = mapped_column(Float, nullable=False, default=75.0)
    max_positions: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    last_run_ist: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class AutobotLog(Base):
    __tablename__ = "autobot_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    market: Mapped[str] = mapped_column(String(24), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    conviction: Mapped[float] = mapped_column(Float, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ConnectorSetting(Base):
    __tablename__ = "connector_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    executed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    received_at: Mapped[str] = mapped_column(String(64), nullable=False)


class SessionPrediction(Base):
    __tablename__ = "session_predictions"
    __table_args__ = (PrimaryKeyConstraint("symbol", "session_date"),)

    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    session_date: Mapped[str] = mapped_column(String(24), nullable=False)
    anchor_time_ist: Mapped[str] = mapped_column(String(64), nullable=False)
    anchor_price: Mapped[float] = mapped_column(Float, nullable=False)
    anchor_pred_close: Mapped[float] = mapped_column(Float, nullable=False)
    anchor_pred_high: Mapped[float] = mapped_column(Float, nullable=False)
    anchor_pred_low: Mapped[float] = mapped_column(Float, nullable=False)
    anchor_bias: Mapped[str] = mapped_column(String(16), nullable=False)
    anchor_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    actual_close: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    actual_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    actual_low: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    close_error_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    high_error_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    low_error_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    direction_correct: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class RagDocument(Base):
    __tablename__ = "rag_documents"

    doc_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    symbol: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class PriceAlert(Base):
    __tablename__ = "price_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    condition: Mapped[str] = mapped_column(String(16), nullable=False)
    target_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    baseline_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pct_threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    notify_webhook: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_browser: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    repeat_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", index=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    triggered_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    triggered_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class AutomlRun(Base):
    __tablename__ = "automl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    timestamp_ist: Mapped[str] = mapped_column(String(64), nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    winner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    winner_label: Mapped[str] = mapped_column(String(160), nullable=False)
    roc_auc: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pr_auc: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    precision_top10_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lift_x: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    brier: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    selection_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    promoted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    promotion_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    symbols_trained: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    train_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    test_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    elapsed_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    champion_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    dataset_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    leaderboard_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")


def _configure_sqlite_pragmas(dbapi_conn: Any, _conn_record: Any) -> None:
    cur = dbapi_conn.cursor()
    try:
        cur.execute("PRAGMA busy_timeout = 30000")
        cur.execute("PRAGMA journal_mode = WAL")
        cur.execute("PRAGMA synchronous = NORMAL")
        cur.execute("PRAGMA foreign_keys = ON")
    except Exception:
        pass
    finally:
        cur.close()


def get_engine() -> Engine:
    url = get_database_url()
    with _DB_RLOCK:
        eng = _ENGINES.get(url)
        if eng is not None:
            return eng

        connect_args = get_engine_connect_args(url)
        if url.startswith("sqlite"):
            eng = create_engine(
                url,
                connect_args=connect_args,
                future=True,
            )
            event.listen(eng, "connect", _configure_sqlite_pragmas)
        elif _IS_SERVERLESS:
            eng = create_engine(
                url,
                connect_args=connect_args,
                poolclass=NullPool,
                future=True,
            )
        else:
            eng = create_engine(
                url,
                connect_args=connect_args,
                pool_pre_ping=True,
                pool_recycle=300,
                pool_size=5,
                max_overflow=5,
                future=True,
            )
        _ENGINES[url] = eng
        _SESSION_FACTORIES[url] = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False, future=True)
        return eng


def _get_session_factory() -> sessionmaker:
    url = get_database_url()
    with _DB_RLOCK:
        if url not in _SESSION_FACTORIES:
            get_engine()
        return _SESSION_FACTORIES[url]


@contextmanager
def sa_session(write: bool = True, retries: int = 4) -> Iterator[Session]:
    """
    Thread-safe, retry-protected SQLAlchemy 2.x Session context manager.
    Uses `_DB_RLOCK` for SQLite concurrency safety and full transaction pooling for Postgres.
    """
    url = get_database_url()
    is_sqlite = url.startswith("sqlite")
    last_err: Optional[Exception] = None

    for attempt in range(retries):
        lock_ctx = _DB_RLOCK if is_sqlite else _null_lock()
        with lock_ctx:
            factory = _get_session_factory()
            sess: Session = factory()
            try:
                yield sess
                if write:
                    sess.commit()
                return
            except OperationalError as exc:
                try:
                    sess.rollback()
                except Exception:
                    pass
                last_err = exc
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < retries - 1:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                raise
            except Exception:
                try:
                    sess.rollback()
                except Exception:
                    pass
                raise
            finally:
                try:
                    sess.close()
                except Exception:
                    pass
    if last_err:
        raise last_err


@contextmanager
def _null_lock() -> Iterator[None]:
    yield None


def _migrate_legacy_tables_if_needed(eng: Engine) -> None:
    """Safely bridge pre-SQLAlchemy SQLite databases that lack `session_id` or `paper_accounts`."""
    insp = inspect(eng)
    tables = set(insp.get_table_names())
    with eng.begin() as conn:
        if "positions" in tables:
            pos_cols = {c["name"] for c in insp.get_columns("positions")}
            if "session_id" not in pos_cols:
                conn.execute(text("ALTER TABLE positions ADD COLUMN session_id VARCHAR(64) NOT NULL DEFAULT 'default'"))
        if "account" in tables and "paper_accounts" in tables:
            existing_default = conn.execute(
                text("SELECT session_id FROM paper_accounts WHERE session_id = 'default'")
            ).fetchone()
            if not existing_default:
                legacy_row = conn.execute(text("SELECT starting_capital, cash_balance, updated_at FROM account WHERE id = 1")).fetchone()
                if legacy_row:
                    conn.execute(
                        text(
                            "INSERT INTO paper_accounts (session_id, starting_capital, cash_balance, updated_at) "
                            "VALUES (:sid, :sc, :cb, :ua)"
                        ),
                        {
                            "sid": "default",
                            "sc": float(legacy_row[0]),
                            "cb": float(legacy_row[1]),
                            "ua": str(legacy_row[2]),
                        },
                    )


def init_all_tables(force: bool = False) -> None:
    """Create all J.A.R.V.I.S. tables idempotently via SQLAlchemy 2.x."""
    url = get_database_url()
    with _DB_RLOCK:
        if not force and url in _INITIALIZED_URLS:
            if not url.startswith("sqlite") or os.path.exists(get_db_path()):
                return

        eng = get_engine()
        Base.metadata.create_all(eng)
        _migrate_legacy_tables_if_needed(eng)

        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        with sa_session(write=True) as sess:
            acc = sess.get(PaperAccount, "default")
            if acc is None:
                sess.add(PaperAccount(session_id="default", starting_capital=DEFAULT_CAPITAL, cash_balance=DEFAULT_CAPITAL, updated_at=now))
            else:
                pos_cnt = sess.scalar(select(func.count()).select_from(Position).where(Position.session_id == "default")) or 0
                if float(acc.starting_capital) == 500000.0 and pos_cnt == 0:
                    acc.starting_capital = DEFAULT_CAPITAL
                    acc.cash_balance = DEFAULT_CAPITAL
                    acc.updated_at = now

            bot = sess.get(AutobotState, 1)
            if bot is None:
                sess.add(AutobotState(id=1, enabled=True, min_conviction=75.0, max_positions=6))

        _INITIALIZED_URLS.add(url)


def ensure_paper_account(sess: Session, session_id: str = "default") -> PaperAccount:
    sid = (session_id or "default")[:64]
    acc = sess.get(PaperAccount, sid)
    if acc is None:
        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        acc = PaperAccount(session_id=sid, starting_capital=DEFAULT_CAPITAL, cash_balance=DEFAULT_CAPITAL, updated_at=now)
        sess.add(acc)
        sess.flush()
    return acc


def _dialect_upsert(sess: Session, model: Any, values: Dict[str, Any], index_elements: List[str], update_cols: Dict[str, Any]) -> None:
    dialect = sess.bind.dialect.name if sess.bind is not None else "sqlite"
    stmt: Any
    if dialect == "postgresql":
        stmt = pg_insert(model).values(**values).on_conflict_do_update(
            index_elements=index_elements,
            set_=update_cols,
        )
    else:
        stmt = sqlite_insert(model).values(**values).on_conflict_do_update(
            index_elements=index_elements,
            set_=update_cols,
        )
    sess.execute(stmt)


def get_session_prediction(symbol: str, session_date: str) -> Optional[Dict[str, Any]]:
    init_all_tables()
    with sa_session(write=False) as sess:
        row = sess.get(SessionPrediction, (symbol, session_date))
        if not row:
            return None
        d: Dict[str, Any] = {
            "symbol": row.symbol,
            "session_date": row.session_date,
            "anchor_time_ist": row.anchor_time_ist,
            "anchor_price": row.anchor_price,
            "anchor_pred_close": row.anchor_pred_close,
            "anchor_pred_high": row.anchor_pred_high,
            "anchor_pred_low": row.anchor_pred_low,
            "anchor_bias": row.anchor_bias,
            "anchor_confidence": row.anchor_confidence,
            "model_version": row.model_version,
            "actual_close": row.actual_close,
            "actual_high": row.actual_high,
            "actual_low": row.actual_low,
            "close_error_pct": row.close_error_pct,
            "high_error_pct": row.high_error_pct,
            "low_error_pct": row.low_error_pct,
            "direction_correct": row.direction_correct,
            "metadata_json": row.metadata_json,
            "updated_at": row.updated_at,
        }
        if row.metadata_json:
            try:
                d["metadata"] = json.loads(row.metadata_json)
            except Exception:
                d["metadata"] = {}
        return d


def upsert_session_prediction(record: Dict[str, Any]) -> None:
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    meta_json = json.dumps(record.get("metadata") or {})
    values = {
        "symbol": record["symbol"],
        "session_date": record["session_date"],
        "anchor_time_ist": record["anchor_time_ist"],
        "anchor_price": float(record["anchor_price"]),
        "anchor_pred_close": float(record["anchor_pred_close"]),
        "anchor_pred_high": float(record["anchor_pred_high"]),
        "anchor_pred_low": float(record["anchor_pred_low"]),
        "anchor_bias": record["anchor_bias"],
        "anchor_confidence": float(record["anchor_confidence"]),
        "model_version": record.get("model_version", "v3-ml-dl"),
        "actual_close": record.get("actual_close"),
        "actual_high": record.get("actual_high"),
        "actual_low": record.get("actual_low"),
        "close_error_pct": record.get("close_error_pct"),
        "high_error_pct": record.get("high_error_pct"),
        "low_error_pct": record.get("low_error_pct"),
        "direction_correct": record.get("direction_correct"),
        "metadata_json": meta_json,
        "updated_at": now,
    }
    with sa_session(write=True) as sess:
        update_cols = {
            "updated_at": now,
            **{
                k: record[k]
                for k in (
                    "actual_close",
                    "actual_high",
                    "actual_low",
                    "close_error_pct",
                    "high_error_pct",
                    "low_error_pct",
                    "direction_correct",
                )
                if record.get(k) is not None
            },
        }
        _dialect_upsert(sess, SessionPrediction, values, ["symbol", "session_date"], update_cols)


def get_recent_prediction_calibration(symbol: str, limit: int = 20) -> Dict[str, Any]:
    """Read historical prediction residuals for online self-correction."""
    init_all_tables()
    items: List[Dict[str, Any]] = []
    with sa_session(write=False) as sess:
        rows = sess.scalars(
            select(SessionPrediction)
            .where(SessionPrediction.symbol == symbol, SessionPrediction.actual_close.is_not(None))
            .order_by(desc(SessionPrediction.session_date))
            .limit(limit)
        ).all()
        items = [
            {
                "session_date": r.session_date,
                "anchor_price": r.anchor_price,
                "anchor_pred_close": r.anchor_pred_close,
                "anchor_pred_high": r.anchor_pred_high,
                "anchor_pred_low": r.anchor_pred_low,
                "actual_close": r.actual_close,
                "actual_high": r.actual_high,
                "actual_low": r.actual_low,
                "close_error_pct": r.close_error_pct,
                "high_error_pct": r.high_error_pct,
                "low_error_pct": r.low_error_pct,
                "direction_correct": r.direction_correct,
            }
            for r in rows
        ]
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
    values = {
        "doc_id": doc_id,
        "symbol": symbol,
        "category": category,
        "title": title,
        "content": content,
        "metadata_json": json.dumps(metadata or {}),
        "updated_at": now,
    }
    update_cols = {
        "symbol": symbol,
        "category": category,
        "title": title,
        "content": content,
        "metadata_json": values["metadata_json"],
        "updated_at": now,
    }
    with sa_session(write=True) as sess:
        _dialect_upsert(sess, RagDocument, values, ["doc_id"], update_cols)


def load_rag_documents(symbol: Optional[str] = None, limit: int = 40) -> List[Dict[str, Any]]:
    init_all_tables()
    with sa_session(write=False) as sess:
        stmt = select(RagDocument).order_by(desc(RagDocument.updated_at)).limit(limit)
        if symbol:
            stmt = (
                select(RagDocument)
                .where((RagDocument.symbol.is_(None)) | (RagDocument.symbol == symbol))
                .order_by(desc(RagDocument.updated_at))
                .limit(limit)
            )
        rows = sess.scalars(stmt).all()
        return [
            {
                "id": r.doc_id,
                "title": r.title,
                "category": r.category,
                "content": r.content,
                "symbol": r.symbol,
                "updated_at": r.updated_at,
            }
            for r in rows
        ]


def record_automl_run(reg: Dict[str, Any]) -> None:
    """Persist an AutoML tournament run, champion metadata, and leaderboard to SQLite/Postgres."""
    init_all_tables()
    winner = reg.get("challenger_winner") or reg.get("champion") or {}
    champ = reg.get("champion") or {}
    ds = reg.get("dataset") or {}
    with sa_session(write=True) as sess:
        sess.add(
            AutomlRun(
                run_date=str(reg.get("last_run_date") or ""),
                timestamp_ist=str(reg.get("updated_ist") or ""),
                trigger=str(reg.get("trigger") or "manual"),
                winner_id=str(winner.get("id") or "unknown"),
                winner_label=str(winner.get("label") or "unknown"),
                roc_auc=winner.get("roc_auc"),
                pr_auc=winner.get("pr_auc"),
                precision_top10_pct=winner.get("precision_top10_pct"),
                lift_x=winner.get("lift_x"),
                brier=winner.get("brier"),
                selection_score=winner.get("selection_score"),
                promoted=bool(reg.get("promoted")),
                promotion_reason=str(reg.get("promotion_reason") or ""),
                symbols_trained=int(ds.get("symbols_trained") or 0),
                train_samples=int(ds.get("train_samples") or 0),
                test_samples=int(ds.get("test_samples") or 0),
                elapsed_ms=float(reg.get("elapsed_ms") or 0.0),
                champion_json=json.dumps(champ),
                dataset_json=json.dumps(ds),
                leaderboard_json=json.dumps(reg.get("leaderboard") or []),
            )
        )


def load_automl_history(limit: int = 30) -> List[Dict[str, Any]]:
    init_all_tables()
    with sa_session(write=False) as sess:
        rows = sess.scalars(select(AutomlRun).order_by(desc(AutomlRun.id)).limit(limit)).all()
    out: List[Dict[str, Any]] = []
    for r in reversed(rows):
        out.append({
            "id": r.id,
            "date": r.run_date,
            "timestamp_ist": r.timestamp_ist,
            "trigger": r.trigger,
            "winner_id": r.winner_id,
            "winner_label": r.winner_label,
            "roc_auc": r.roc_auc,
            "pr_auc": r.pr_auc,
            "precision_top10_pct": r.precision_top10_pct,
            "lift_x": r.lift_x,
            "brier": r.brier,
            "selection_score": r.selection_score,
            "promoted": bool(r.promoted),
            "symbols_trained": r.symbols_trained,
            "train_samples": r.train_samples,
            "test_samples": r.test_samples,
            "elapsed_ms": r.elapsed_ms,
        })
    return out


def load_latest_automl_run() -> Optional[Dict[str, Any]]:
    init_all_tables()
    with sa_session(write=False) as sess:
        r = sess.scalars(select(AutomlRun).order_by(desc(AutomlRun.id)).limit(1)).first()
    if r is None:
        return None
    try:
        champ = json.loads(r.champion_json or "{}")
    except Exception:
        champ = {}
    try:
        ds = json.loads(r.dataset_json or "{}")
    except Exception:
        ds = {}
    try:
        board = json.loads(r.leaderboard_json or "[]")
    except Exception:
        board = []
    return {
        "updated_ist": r.timestamp_ist,
        "last_run_date": r.run_date,
        "trigger": r.trigger,
        "elapsed_ms": r.elapsed_ms,
        "dataset": ds,
        "champion": champ or None,
        "leaderboard": board,
        "promoted": bool(r.promoted),
        "promotion_reason": r.promotion_reason,
    }


def get_db_health() -> Dict[str, Any]:
    """Run a real DB connectivity check (SELECT 1), report active dialect and table counts."""
    try:
        init_all_tables()
        eng = get_engine()
        dialect = eng.dialect.name
        with sa_session(write=False) as sess:
            sess.execute(text("SELECT 1"))
            journal_mode = "postgresql"
            if dialect == "sqlite":
                jm = sess.execute(text("PRAGMA journal_mode")).fetchone()
                journal_mode = jm[0] if jm else "sqlite"

            counts = {
                "paper_accounts": int(sess.scalar(select(func.count()).select_from(PaperAccount)) or 0),
                "positions": int(sess.scalar(select(func.count()).select_from(Position)) or 0),
                "autobot_logs": int(sess.scalar(select(func.count()).select_from(AutobotLog)) or 0),
                "price_alerts": int(sess.scalar(select(func.count()).select_from(PriceAlert)) or 0),
                "automl_runs": int(sess.scalar(select(func.count()).select_from(AutomlRun)) or 0),
                "session_predictions": int(sess.scalar(select(func.count()).select_from(SessionPrediction)) or 0),
                "rag_documents": int(sess.scalar(select(func.count()).select_from(RagDocument)) or 0),
                "connector_settings": int(sess.scalar(select(func.count()).select_from(ConnectorSetting)) or 0),
                "webhook_events": int(sess.scalar(select(func.count()).select_from(WebhookEvent)) or 0),
            }
        return {
            "ok": True,
            "dialect": dialect,
            "persistent": dialect == "postgresql" or not _IS_SERVERLESS,
            "journal_mode": journal_mode,
            "counts": counts,
        }
    except Exception as exc:
        return {
            "ok": False,
            "dialect": "unknown",
            "persistent": False,
            "journal_mode": "error",
            "error": _sanitize_db_error(exc),
            "counts": {},
        }


init_all_tables()

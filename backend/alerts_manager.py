"""
Stock Price Alerts Engine (Unified SQLAlchemy 2.x — PostgreSQL / SQLite WAL).
Supports conditions:
  - ABOVE     : price >= target_price
  - BELOW     : price <= target_price
  - CROSS     : price crossed target_price relative to baseline_price
  - PCT_UP    : pct change from baseline_price >= pct_threshold
  - PCT_DOWN  : pct change from baseline_price <= -abs(pct_threshold)

Migrated off raw sqlite3 connections so alerts share `_DB_RLOCK`, `WAL`,
`busy_timeout=30000`, and PostgreSQL `DATABASE_URL` with Paper Desk & Auto-Bot
(eliminating `database is locked` errors).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select

from .connectors import dispatch_alert_webhook
from .db import PriceAlert, get_database_url, init_all_tables, sa_session
from .sectors import SYMBOL_LOOKUP
from .us_universe import US_SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))
_IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
VALID_CONDITIONS = {"ABOVE", "BELOW", "CROSS", "PCT_UP", "PCT_DOWN"}


def init_alerts_db() -> None:
    init_all_tables()


init_alerts_db()


def _resolve_meta(symbol: str, provided_name: str = "", provided_currency: str = "") -> tuple[str, str, str]:
    sym = symbol.upper().strip()
    if sym in SYMBOL_LOOKUP:
        return sym, provided_name or SYMBOL_LOOKUP[sym]["name"], provided_currency or "INR"
    if sym in US_SYMBOL_LOOKUP:
        return sym, provided_name or US_SYMBOL_LOOKUP[sym]["name"], provided_currency or "USD"
    curr = provided_currency or ("INR" if sym.endswith(".NS") or sym.endswith(".BO") or sym.startswith("^NSE") or sym == "^BSESN" else "USD")
    return sym, provided_name or sym.replace(".NS", ""), curr


def _model_to_dict(row: PriceAlert) -> Dict[str, Any]:
    return {
        "id": row.id,
        "symbol": row.symbol,
        "name": row.name,
        "currency": row.currency,
        "condition": row.condition,
        "target_price": row.target_price,
        "baseline_price": row.baseline_price,
        "pct_threshold": row.pct_threshold,
        "note": row.note or "",
        "notify_webhook": bool(row.notify_webhook),
        "notify_browser": bool(row.notify_browser),
        "repeat_mode": bool(row.repeat_mode),
        "status": row.status,
        "created_at": row.created_at,
        "triggered_at": row.triggered_at,
        "triggered_price": row.triggered_price,
    }


def list_alerts(quotes_map: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    init_all_tables()
    with sa_session(write=False) as sess:
        rows = sess.scalars(select(PriceAlert).order_by(desc(PriceAlert.id))).all()
        items = [_model_to_dict(r) for r in rows]

    out: List[Dict[str, Any]] = []
    for item in items:
        live = (quotes_map or {}).get(item["symbol"], {})
        ltp = live.get("price")
        item["current_price"] = ltp
        if ltp is not None and ltp > 0:
            if item.get("target_price") and item["target_price"] > 0:
                item["distance_pct"] = round(((item["target_price"] - ltp) / ltp) * 100.0, 2)
            elif item.get("baseline_price") and item["baseline_price"] > 0:
                item["move_from_base_pct"] = round(((ltp - item["baseline_price"]) / item["baseline_price"]) * 100.0, 2)
        out.append(item)
    return out


def create_alert(
    symbol: str,
    condition: str,
    target_price: Optional[float] = None,
    pct_threshold: Optional[float] = None,
    baseline_price: Optional[float] = None,
    note: str = "",
    notify_webhook: bool = False,
    notify_browser: bool = True,
    repeat_mode: bool = False,
    name: str = "",
    currency: str = "",
) -> Dict[str, Any]:
    cond = condition.upper().strip()
    if cond not in VALID_CONDITIONS:
        raise ValueError(f"Unsupported alert condition '{condition}'. Use one of {sorted(VALID_CONDITIONS)}.")

    if cond in ("ABOVE", "BELOW", "CROSS"):
        if target_price is None or float(target_price) <= 0:
            raise ValueError("target_price must be a positive number for ABOVE/BELOW/CROSS alerts.")
        target_price = round(float(target_price), 4)
        pct_threshold = None
    else:
        if pct_threshold is None or float(pct_threshold) <= 0:
            raise ValueError("pct_threshold must be a positive percentage for PCT_UP/PCT_DOWN alerts.")
        if baseline_price is None or float(baseline_price) <= 0:
            raise ValueError("baseline_price is required for percentage move alerts.")
        pct_threshold = round(abs(float(pct_threshold)), 2)
        baseline_price = round(float(baseline_price), 4)
        target_price = round(
            baseline_price * (1.0 + pct_threshold / 100.0 if cond == "PCT_UP" else 1.0 - pct_threshold / 100.0),
            4,
        )

    sym, disp_name, curr = _resolve_meta(symbol, name, currency)
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    init_all_tables()
    with sa_session(write=True) as sess:
        row = PriceAlert(
            symbol=sym,
            name=disp_name,
            currency=curr,
            condition=cond,
            target_price=target_price,
            baseline_price=round(float(baseline_price), 4) if baseline_price else None,
            pct_threshold=pct_threshold,
            note=(note or "").strip()[:240],
            notify_webhook=bool(notify_webhook),
            notify_browser=bool(notify_browser),
            repeat_mode=bool(repeat_mode),
            status="ACTIVE",
            created_at=now,
        )
        sess.add(row)
        sess.flush()
        return _model_to_dict(row)


def update_alert_status(alert_id: int, status: str) -> Optional[Dict[str, Any]]:
    st = status.upper().strip()
    if st not in ("ACTIVE", "PAUSED", "TRIGGERED"):
        raise ValueError("status must be ACTIVE, PAUSED, or TRIGGERED")
    init_all_tables()
    with sa_session(write=True) as sess:
        row = sess.get(PriceAlert, alert_id)
        if row is None:
            return None
        row.status = st
        if st == "ACTIVE":
            row.triggered_at = None
            row.triggered_price = None
        sess.flush()
        return _model_to_dict(row)


def delete_alert(alert_id: int) -> bool:
    init_all_tables()
    with sa_session(write=True) as sess:
        row = sess.get(PriceAlert, alert_id)
        if row is None:
            return False
        sess.delete(row)
        return True


def sync_alerts_from_client(client_alerts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Restore missing browser-stored alerts into DB after ephemeral cold starts."""
    existing = list_alerts()
    existing_keys = {
        (a["symbol"], a["condition"], round(float(a["target_price"] or 0), 2), a["status"])
        for a in existing
    }
    for a in client_alerts[:60]:
        try:
            sym = str(a.get("symbol", "")).upper().strip()
            cond = str(a.get("condition", "")).upper().strip()
            tp = float(a.get("target_price") or 0)
            st = str(a.get("status", "ACTIVE")).upper()
            if not sym or cond not in VALID_CONDITIONS or (sym, cond, round(tp, 2), st) in existing_keys:
                continue
            created = create_alert(
                symbol=sym,
                condition=cond,
                target_price=a.get("target_price"),
                pct_threshold=a.get("pct_threshold"),
                baseline_price=a.get("baseline_price") or tp,
                note=str(a.get("note") or ""),
                notify_webhook=bool(a.get("notify_webhook", False)),
                notify_browser=bool(a.get("notify_browser", True)),
                repeat_mode=bool(a.get("repeat_mode", False)),
                name=str(a.get("name") or ""),
                currency=str(a.get("currency") or ""),
            )
            if st in ("PAUSED", "TRIGGERED"):
                update_alert_status(created["id"], st)
            existing_keys.add((sym, cond, round(tp, 2), st))
        except Exception:
            continue
    return list_alerts()


def _is_condition_met(alert: Dict[str, Any], live_price: float) -> bool:
    cond = alert["condition"]
    tp = alert.get("target_price")
    bp = alert.get("baseline_price")
    pct_thr = alert.get("pct_threshold")

    if cond == "ABOVE":
        return tp is not None and live_price >= float(tp)
    if cond == "BELOW":
        return tp is not None and live_price <= float(tp)
    if cond == "CROSS":
        if tp is None or bp is None:
            return False
        t, b = float(tp), float(bp)
        return (b < t <= live_price) or (b > t >= live_price)
    if cond == "PCT_UP":
        if bp is None or float(bp) <= 0 or pct_thr is None:
            return False
        return ((live_price - float(bp)) / float(bp)) * 100.0 >= float(pct_thr)
    if cond == "PCT_DOWN":
        if bp is None or float(bp) <= 0 or pct_thr is None:
            return False
        return ((live_price - float(bp)) / float(bp)) * 100.0 <= -abs(float(pct_thr))
    return False


def evaluate_alerts(quotes_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Check all ACTIVE alerts against live quotes and fire notifications/webhooks."""
    alerts = list_alerts(quotes_map)
    newly_triggered: List[Dict[str, Any]] = []
    webhook_queue: List[Dict[str, Any]] = []
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

    init_all_tables()
    with sa_session(write=True) as sess:
        for a in alerts:
            if a["status"] != "ACTIVE":
                continue
            q = quotes_map.get(a["symbol"])
            if not q or not q.get("price"):
                continue
            ltp = float(q["price"])
            if not _is_condition_met(a, ltp):
                continue

            new_status = "ACTIVE" if a["repeat_mode"] else "TRIGGERED"
            row = sess.get(PriceAlert, a["id"])
            if row is not None:
                row.status = new_status
                row.triggered_at = now
                row.triggered_price = round(ltp, 4)
            a["status"] = new_status
            a["triggered_at"] = now
            a["triggered_price"] = round(ltp, 4)
            if a["notify_webhook"]:
                webhook_queue.append(a)
            newly_triggered.append(a)

    # Dispatch webhooks outside DB lock
    for a in webhook_queue:
        curr_sym = "$" if a["currency"] == "USD" else "₹"
        try:
            a["webhook_result"] = dispatch_alert_webhook(
                f"PRICE ALERT HIT — {a['symbol']}",
                (
                    f"{a['name']} hit {curr_sym}{float(a['triggered_price']):,.2f} "
                    f"(Rule: {a['condition']} {curr_sym}{float(a['target_price'] or 0):,.2f})\n"
                    f"{a['note'] or 'Triggered by J.A.R.V.I.S. Price Alert Monitor'}"
                ),
            )
        except Exception as exc:
            a["webhook_result"] = {"error": str(exc)}

    is_pg = get_database_url().startswith("postgresql")
    storage_mode = (
        "postgresql_persistent"
        if is_pg
        else ("ephemeral_tmp_plus_browser_sync" if _IS_SERVERLESS else "sqlite_wal_persistent")
    )
    return {
        "checked_at": now,
        "newly_triggered": newly_triggered,
        "alerts": list_alerts(quotes_map),
        "storage_mode": storage_mode,
    }

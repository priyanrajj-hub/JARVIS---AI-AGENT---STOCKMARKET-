"""
Stock Price Alerts Engine (SQLite Persisted + Browser Sync + Optional Webhook/Telegram).
Supports conditions:
  - ABOVE     : price >= target_price
  - BELOW     : price <= target_price
  - CROSS     : price crossed target_price relative to baseline_price
  - PCT_UP    : pct change from baseline_price >= pct_threshold
  - PCT_DOWN  : pct change from baseline_price <= -abs(pct_threshold)
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

from .connectors import dispatch_alert_webhook
from .sectors import SYMBOL_LOOKUP
from .us_universe import US_SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))
_IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
DB_PATH = (
    "/tmp/jarvis_trading.db"
    if _IS_SERVERLESS
    else os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "jarvis_trading.db")
)

VALID_CONDITIONS = {"ABOVE", "BELOW", "CROSS", "PCT_UP", "PCT_DOWN"}


def _resolve_db_path() -> str:
    env_path = os.environ.get("JARVIS_DB_PATH")
    if env_path:
        return env_path
    return DB_PATH


def _get_conn() -> sqlite3.Connection:
    path = _resolve_db_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_alerts_db() -> None:
    conn = _get_conn()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS price_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                name TEXT NOT NULL,
                currency TEXT NOT NULL,
                condition TEXT NOT NULL,
                target_price REAL,
                baseline_price REAL,
                pct_threshold REAL,
                note TEXT DEFAULT '',
                notify_webhook INTEGER DEFAULT 0,
                notify_browser INTEGER DEFAULT 1,
                repeat_mode INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                created_at TEXT NOT NULL,
                triggered_at TEXT,
                triggered_price REAL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


init_alerts_db()


def _resolve_meta(symbol: str, provided_name: str = "", provided_currency: str = "") -> tuple[str, str, str]:
    sym = symbol.upper().strip()
    if sym in SYMBOL_LOOKUP:
        return sym, provided_name or SYMBOL_LOOKUP[sym]["name"], provided_currency or "INR"
    if sym in US_SYMBOL_LOOKUP:
        return sym, provided_name or US_SYMBOL_LOOKUP[sym]["name"], provided_currency or "USD"
    curr = provided_currency or ("INR" if sym.endswith(".NS") or sym.endswith(".BO") or sym.startswith("^NSE") or sym == "^BSESN" else "USD")
    return sym, provided_name or sym.replace(".NS", ""), curr


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["notify_webhook"] = bool(d.get("notify_webhook"))
    d["notify_browser"] = bool(d.get("notify_browser"))
    d["repeat_mode"] = bool(d.get("repeat_mode"))
    return d


def list_alerts(quotes_map: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute("SELECT * FROM price_alerts ORDER BY id DESC").fetchall()
    finally:
        conn.close()

    out: List[Dict[str, Any]] = []
    for r in rows:
        item = _row_to_dict(r)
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

    conn = _get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO price_alerts (
                symbol, name, currency, condition, target_price, baseline_price, pct_threshold,
                note, notify_webhook, notify_browser, repeat_mode, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?)
            """,
            (
                sym,
                disp_name,
                curr,
                cond,
                target_price,
                round(float(baseline_price), 4) if baseline_price else None,
                pct_threshold,
                (note or "").strip()[:240],
                1 if notify_webhook else 0,
                1 if notify_browser else 0,
                1 if repeat_mode else 0,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM price_alerts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def update_alert_status(alert_id: int, status: str) -> Optional[Dict[str, Any]]:
    st = status.upper().strip()
    if st not in ("ACTIVE", "PAUSED", "TRIGGERED"):
        raise ValueError("status must be ACTIVE, PAUSED, or TRIGGERED")
    conn = _get_conn()
    try:
        if st == "ACTIVE":
            conn.execute(
                "UPDATE price_alerts SET status = ?, triggered_at = NULL, triggered_price = NULL WHERE id = ?",
                (st, alert_id),
            )
        else:
            conn.execute("UPDATE price_alerts SET status = ? WHERE id = ?", (st, alert_id))
        conn.commit()
        row = conn.execute("SELECT * FROM price_alerts WHERE id = ?", (alert_id,)).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def delete_alert(alert_id: int) -> bool:
    conn = _get_conn()
    try:
        cur = conn.execute("DELETE FROM price_alerts WHERE id = ?", (alert_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def sync_alerts_from_client(client_alerts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Restore client localStorage alerts into backend SQLite when running on ephemeral
    serverless storage (e.g., Vercel /tmp cold start). Only inserts missing alerts.
    """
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
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

    conn = _get_conn()
    try:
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
            conn.execute(
                "UPDATE price_alerts SET status = ?, triggered_at = ?, triggered_price = ? WHERE id = ?",
                (new_status, now, round(ltp, 4), a["id"]),
            )
            a["status"] = new_status
            a["triggered_at"] = now
            a["triggered_price"] = round(ltp, 4)
            webhook_result = None
            if a["notify_webhook"]:
                curr_sym = "$" if a["currency"] == "USD" else "₹"
                try:
                    webhook_result = dispatch_alert_webhook(
                        f"PRICE ALERT HIT — {a['symbol']}",
                        (
                            f"{a['name']} hit {curr_sym}{ltp:,.2f} "
                            f"(Rule: {a['condition']} {curr_sym}{float(a['target_price'] or 0):,.2f})\n"
                            f"{a['note'] or 'Triggered by J.A.R.V.I.S. Price Alert Monitor'}"
                        ),
                    )
                except Exception as exc:
                    webhook_result = {"error": str(exc)}
            a["webhook_result"] = webhook_result
            newly_triggered.append(a)
        conn.commit()
    finally:
        conn.close()

    return {
        "checked_at": now,
        "newly_triggered": newly_triggered,
        "alerts": list_alerts(quotes_map),
        "storage_mode": "ephemeral_tmp_plus_browser_sync" if _IS_SERVERLESS else "sqlite_persistent",
    }

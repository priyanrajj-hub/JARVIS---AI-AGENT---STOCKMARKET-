"""
Live Paper Trading Desk & Trade Journal (SQLite Persisted via Unified DB Lock).
Executes trades at live market prices, tracks real-time MTM P&L,
monitors Stop Loss & Target auto-exits, and enforces MIS/CNC margin.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .db import DB_PATH, DEFAULT_CAPITAL, MIN_CAPITAL, db_session, init_all_tables

IST = timezone(timedelta(hours=5, minutes=30))


def init_db() -> None:
    init_all_tables()


init_db()


def reset_account(capital: float = DEFAULT_CAPITAL) -> Dict[str, Any]:
    capital = max(MIN_CAPITAL, float(capital))
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with db_session(write=True) as conn:
        conn.execute("DELETE FROM positions")
        conn.execute(
            "UPDATE account SET starting_capital = ?, cash_balance = ?, updated_at = ? WHERE id = 1",
            (capital, capital, now),
        )
    return get_portfolio({})


def place_order_in_conn(
    conn: sqlite3.Connection,
    symbol: str,
    side: str,
    qty: int,
    live_price: float,
    product: str = "MIS",
    stop_loss: Optional[float] = None,
    target_price: Optional[float] = None,
    notes: str = "",
) -> Dict[str, Any]:
    """Execute a paper order inside an already-open write transaction."""
    side = side.upper()
    product = product.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if qty <= 0:
        raise ValueError("qty must be positive")
    if live_price <= 0:
        raise ValueError("live_price must be positive")

    leverage = 5.0 if product == "MIS" else 1.0
    margin_needed = (qty * live_price) / leverage

    acc = conn.execute("SELECT * FROM account WHERE id = 1").fetchone()
    cash = float(acc["cash_balance"])
    if margin_needed > cash:
        raise ValueError(
            f"Insufficient margin: need {margin_needed:,.2f}, available {cash:,.2f}"
        )

    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    new_cash = cash - margin_needed
    conn.execute(
        "UPDATE account SET cash_balance = ?, updated_at = ? WHERE id = 1",
        (round(new_cash, 2), now),
    )
    cur = conn.execute(
        """
        INSERT INTO positions
        (symbol, side, product, qty, entry_price, stop_loss, target_price, margin_used, status, opened_at, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
        """,
        (symbol, side, product, qty, round(live_price, 2), stop_loss, target_price, round(margin_needed, 2), now, notes),
    )
    pos_id = cur.lastrowid
    return {
        "order_id": pos_id,
        "symbol": symbol,
        "side": side,
        "qty": qty,
        "status": "FILLED",
        "entry_price": round(live_price, 2),
        "margin_used": round(margin_needed, 2),
    }


def place_order(
    symbol: str,
    side: str,
    qty: int,
    live_price: float,
    product: str = "MIS",
    stop_loss: Optional[float] = None,
    target_price: Optional[float] = None,
    notes: str = "",
) -> Dict[str, Any]:
    init_all_tables()
    with db_session(write=True) as conn:
        return place_order_in_conn(
            conn=conn,
            symbol=symbol,
            side=side,
            qty=qty,
            live_price=live_price,
            product=product,
            stop_loss=stop_loss,
            target_price=target_price,
            notes=notes,
        )


def close_position_in_conn(
    conn: sqlite3.Connection,
    position_id: int,
    exit_price: float,
    reason: str = "CLOSED",
) -> Dict[str, Any]:
    pos = conn.execute("SELECT * FROM positions WHERE id = ?", (position_id,)).fetchone()
    if not pos:
        raise ValueError(f"Position {position_id} not found")
    if pos["status"] != "OPEN":
        raise ValueError(f"Position {position_id} already closed")

    entry = float(pos["entry_price"])
    qty = int(pos["qty"])
    if pos["side"] == "LONG":
        pnl = (exit_price - entry) * qty
    else:
        pnl = (entry - exit_price) * qty

    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    conn.execute(
        """
        UPDATE positions SET status = ?, exit_price = ?, realized_pnl = ?, closed_at = ?
        WHERE id = ?
        """,
        (reason, round(exit_price, 2), round(pnl, 2), now, position_id),
    )
    acc = conn.execute("SELECT cash_balance FROM account WHERE id = 1").fetchone()
    new_cash = float(acc["cash_balance"]) + float(pos["margin_used"]) + pnl
    conn.execute(
        "UPDATE account SET cash_balance = ?, updated_at = ? WHERE id = 1",
        (round(new_cash, 2), now),
    )
    return {"id": position_id, "status": reason, "exit_price": round(exit_price, 2), "realized_pnl": round(pnl, 2)}


def close_position(position_id: int, exit_price: float, reason: str = "CLOSED") -> Dict[str, Any]:
    init_all_tables()
    with db_session(write=True) as conn:
        return close_position_in_conn(conn, position_id, exit_price, reason)


def evaluate_live_triggers(live_prices: Dict[str, float]) -> List[Dict[str, Any]]:
    """Auto-close open positions atomically when live price crosses SL or Target."""
    init_all_tables()
    triggered: List[Dict[str, Any]] = []
    if not live_prices:
        return triggered

    with db_session(write=True) as conn:
        open_rows = conn.execute("SELECT * FROM positions WHERE status = 'OPEN'").fetchall()
        for row in open_rows:
            sym = row["symbol"]
            ltp = live_prices.get(sym)
            if ltp is None:
                continue
            sl = row["stop_loss"]
            tgt = row["target_price"]
            side = row["side"]

            hit_reason = None
            if side == "LONG":
                if sl is not None and ltp <= float(sl):
                    hit_reason = "SL_HIT"
                elif tgt is not None and ltp >= float(tgt):
                    hit_reason = "TARGET_HIT"
            else:
                if sl is not None and ltp >= float(sl):
                    hit_reason = "SL_HIT"
                elif tgt is not None and ltp <= float(tgt):
                    hit_reason = "TARGET_HIT"

            if hit_reason:
                res = close_position_in_conn(conn, row["id"], float(ltp), hit_reason)
                triggered.append({**res, "symbol": sym, "side": side})

    return triggered


def get_portfolio(live_prices: Dict[str, float]) -> Dict[str, Any]:
    evaluate_live_triggers(live_prices)
    with db_session(write=False) as conn:
        acc = dict(conn.execute("SELECT * FROM account WHERE id = 1").fetchone())
        rows = [dict(r) for r in conn.execute("SELECT * FROM positions ORDER BY id DESC").fetchall()]

    open_positions = []
    closed_trades = []
    unrealized_pnl = 0.0
    used_margin = 0.0
    realized_pnl = 0.0
    wins = 0
    losses = 0
    gross_profit = 0.0
    gross_loss = 0.0

    for r in rows:
        if r["status"] == "OPEN":
            ltp = live_prices.get(r["symbol"], r["entry_price"])
            if r["side"] == "LONG":
                mtm = (ltp - r["entry_price"]) * r["qty"]
            else:
                mtm = (r["entry_price"] - ltp) * r["qty"]
            r["ltp"] = round(float(ltp), 2)
            r["unrealized_pnl"] = round(float(mtm), 2)
            r["pnl_pct"] = round(mtm / max(r["margin_used"], 1.0) * 100.0, 2)
            unrealized_pnl += mtm
            used_margin += r["margin_used"]
            open_positions.append(r)
        else:
            pnl = float(r["realized_pnl"] or 0.0)
            realized_pnl += pnl
            if pnl > 0:
                wins += 1
                gross_profit += pnl
            elif pnl < 0:
                losses += 1
                gross_loss += abs(pnl)
            closed_trades.append(r)

    total_closed = wins + losses
    win_rate = round((wins / total_closed * 100.0), 1) if total_closed else 0.0
    profit_factor = round((gross_profit / gross_loss), 2) if gross_loss > 0 else (round(gross_profit, 2) if gross_profit > 0 else 0.0)
    total_equity = round(acc["cash_balance"] + used_margin + unrealized_pnl, 2)

    return {
        "starting_capital": round(acc["starting_capital"], 2),
        "minimum_capital": MIN_CAPITAL,
        "available_cash": round(acc["cash_balance"], 2),
        "mis_buying_power": round(acc["cash_balance"] * 5.0, 2),
        "used_margin": round(used_margin, 2),
        "total_equity": total_equity,
        "unrealized_pnl": round(unrealized_pnl, 2),
        "realized_pnl": round(realized_pnl, 2),
        "total_pnl": round(realized_pnl + unrealized_pnl, 2),
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_trades": total_closed,
        "open_positions": open_positions,
        "closed_trades": closed_trades[:50],
    }

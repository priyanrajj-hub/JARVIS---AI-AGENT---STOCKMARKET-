"""
Live Paper Trading Desk & Trade Journal (SQLAlchemy 2.x + Per-Session Isolation).
Executes trades at live market prices, tracks real-time MTM P&L,
monitors Stop Loss & Target auto-exits, and enforces MIS/CNC margin per visitor session.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, desc, select
from sqlalchemy.orm import Session

from .db import (
    DB_PATH,
    DEFAULT_CAPITAL,
    MIN_CAPITAL,
    PaperAccount,
    Position,
    ensure_paper_account,
    init_all_tables,
    sa_session,
)

IST = timezone(timedelta(hours=5, minutes=30))


def init_db() -> None:
    init_all_tables()


init_db()


def reset_account(capital: float = DEFAULT_CAPITAL, session_id: str = "default") -> Dict[str, Any]:
    """Reset only the specified caller session's paper portfolio & open/closed positions."""
    capital = max(MIN_CAPITAL, float(capital))
    sid = (session_id or "default")[:64]
    init_all_tables()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with sa_session(write=True) as sess:
        sess.execute(delete(Position).where(Position.session_id == sid))
        acc = ensure_paper_account(sess, sid)
        acc.starting_capital = capital
        acc.cash_balance = capital
        acc.updated_at = now
    return get_portfolio({}, session_id=sid)


def place_order_in_session(
    sess: Session,
    symbol: str,
    side: str,
    qty: int,
    live_price: float,
    product: str = "MIS",
    stop_loss: Optional[float] = None,
    target_price: Optional[float] = None,
    notes: str = "",
    session_id: str = "default",
) -> Dict[str, Any]:
    """Execute a paper order inside an open SQLAlchemy write session."""
    side = side.upper()
    product = product.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if qty <= 0:
        raise ValueError("qty must be positive")
    if live_price <= 0:
        raise ValueError("live_price must be positive")

    sid = (session_id or "default")[:64]
    leverage = 5.0 if product == "MIS" else 1.0
    margin_needed = (qty * live_price) / leverage

    acc = ensure_paper_account(sess, sid)
    cash = float(acc.cash_balance)
    if margin_needed > cash:
        raise ValueError(
            f"Insufficient margin: need {margin_needed:,.2f}, available {cash:,.2f}"
        )

    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    acc.cash_balance = round(cash - margin_needed, 2)
    acc.updated_at = now

    pos = Position(
        session_id=sid,
        symbol=symbol,
        side=side,
        product=product,
        qty=int(qty),
        entry_price=round(live_price, 2),
        stop_loss=stop_loss,
        target_price=target_price,
        margin_used=round(margin_needed, 2),
        status="OPEN",
        opened_at=now,
        notes=notes,
    )
    sess.add(pos)
    sess.flush()

    return {
        "order_id": pos.id,
        "session_id": sid,
        "symbol": symbol,
        "side": side,
        "qty": int(qty),
        "status": "FILLED",
        "entry_price": round(live_price, 2),
        "margin_used": round(margin_needed, 2),
    }


# Backward-compatible alias for earlier callers/tests
place_order_in_conn = place_order_in_session


def place_order(
    symbol: str,
    side: str,
    qty: int,
    live_price: float,
    product: str = "MIS",
    stop_loss: Optional[float] = None,
    target_price: Optional[float] = None,
    notes: str = "",
    session_id: str = "default",
) -> Dict[str, Any]:
    init_all_tables()
    with sa_session(write=True) as sess:
        return place_order_in_session(
            sess=sess,
            symbol=symbol,
            side=side,
            qty=qty,
            live_price=live_price,
            product=product,
            stop_loss=stop_loss,
            target_price=target_price,
            notes=notes,
            session_id=session_id,
        )


def close_position_in_session(
    sess: Session,
    position_id: int,
    exit_price: float,
    reason: str = "CLOSED",
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    pos = sess.get(Position, position_id)
    if not pos or (session_id is not None and pos.session_id != session_id[:64]):
        raise ValueError(f"Position {position_id} not found")
    if pos.status != "OPEN":
        raise ValueError(f"Position {position_id} already closed")

    entry = float(pos.entry_price)
    qty = int(pos.qty)
    if pos.side == "LONG":
        pnl = (exit_price - entry) * qty
    else:
        pnl = (entry - exit_price) * qty

    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    pos.status = reason
    pos.exit_price = round(exit_price, 2)
    pos.realized_pnl = round(pnl, 2)
    pos.closed_at = now

    acc = ensure_paper_account(sess, pos.session_id)
    acc.cash_balance = round(float(acc.cash_balance) + float(pos.margin_used) + pnl, 2)
    acc.updated_at = now
    return {"id": position_id, "status": reason, "exit_price": round(exit_price, 2), "realized_pnl": round(pnl, 2)}


def close_position(
    position_id: int,
    exit_price: float,
    reason: str = "CLOSED",
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    init_all_tables()
    with sa_session(write=True) as sess:
        return close_position_in_session(sess, position_id, exit_price, reason, session_id=session_id)


def evaluate_live_triggers(live_prices: Dict[str, float], session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Auto-close open positions atomically when live price crosses SL or Target."""
    init_all_tables()
    triggered: List[Dict[str, Any]] = []
    if not live_prices:
        return triggered

    with sa_session(write=True) as sess:
        stmt = select(Position).where(Position.status == "OPEN")
        if session_id:
            stmt = stmt.where(Position.session_id == session_id[:64])
        open_rows = sess.scalars(stmt).all()
        for row in open_rows:
            sym = row.symbol
            ltp = live_prices.get(sym)
            if ltp is None:
                continue
            sl = row.stop_loss
            tgt = row.target_price
            side = row.side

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
                res = close_position_in_session(sess, row.id, float(ltp), hit_reason)
                triggered.append({**res, "symbol": sym, "side": side})

    return triggered


def _pos_to_dict(r: Position) -> Dict[str, Any]:
    return {
        "id": r.id,
        "session_id": r.session_id,
        "symbol": r.symbol,
        "side": r.side,
        "product": r.product,
        "qty": r.qty,
        "entry_price": r.entry_price,
        "stop_loss": r.stop_loss,
        "target_price": r.target_price,
        "margin_used": r.margin_used,
        "status": r.status,
        "exit_price": r.exit_price,
        "realized_pnl": r.realized_pnl,
        "opened_at": r.opened_at,
        "closed_at": r.closed_at,
        "notes": r.notes,
    }


def get_portfolio(live_prices: Dict[str, float], session_id: str = "default") -> Dict[str, Any]:
    sid = (session_id or "default")[:64]
    evaluate_live_triggers(live_prices, session_id=sid)
    with sa_session(write=True) as sess:
        acc = ensure_paper_account(sess, sid)
        rows = sess.scalars(
            select(Position).where(Position.session_id == sid).order_by(desc(Position.id))
        ).all()
        starting_capital = float(acc.starting_capital)
        cash_balance = float(acc.cash_balance)
        pos_dicts = [_pos_to_dict(r) for r in rows]

    open_positions = []
    closed_trades = []
    unrealized_pnl = 0.0
    used_margin = 0.0
    realized_pnl = 0.0
    wins = 0
    losses = 0
    gross_profit = 0.0
    gross_loss = 0.0

    for r in pos_dicts:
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
    profit_factor = (
        round((gross_profit / gross_loss), 2)
        if gross_loss > 0
        else (round(gross_profit, 2) if gross_profit > 0 else 0.0)
    )
    total_equity = round(cash_balance + used_margin + unrealized_pnl, 2)

    return {
        "session_id": sid,
        "starting_capital": round(starting_capital, 2),
        "minimum_capital": MIN_CAPITAL,
        "available_cash": round(cash_balance, 2),
        "mis_buying_power": round(cash_balance * 5.0, 2),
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

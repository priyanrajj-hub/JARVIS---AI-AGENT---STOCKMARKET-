"""
Hybrid Autonomous Paper-Trading Engine (Mon–Fri Market-Session Aware).
Monitors Nifty 50, Sensex, Commodities (Gold, Silver, Crude Oil), India NSE Heavyweights,
and Top US Mega-Caps. Auto-executes high-conviction (>=75%) setups with 1% capital risk
and automatic Stop-Loss / Target exits.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List

from .market_data import get_nse_market_status, get_us_market_status
from .paper_trader import DB_PATH, get_portfolio, place_order
from .sectors import COMMODITY_AND_INDEX_SYMBOLS, NIFTY_CORE_HEAVYWEIGHTS, US_SCREENER_SYMBOLS

IST = timezone(timedelta(hours=5, minutes=30))


def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_autobot_db() -> None:
    conn = _get_conn()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS autobot_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                enabled INTEGER NOT NULL DEFAULT 1,
                min_conviction REAL NOT NULL DEFAULT 75.0,
                max_positions INTEGER NOT NULL DEFAULT 6,
                last_run_ist TEXT
            )
        """)
        conn.execute("""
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
        row = conn.execute("SELECT id FROM autobot_state WHERE id = 1").fetchone()
        if not row:
            conn.execute(
                "INSERT INTO autobot_state (id, enabled, min_conviction, max_positions) VALUES (1, 1, 75.0, 6)"
            )
        conn.commit()
    finally:
        conn.close()


init_autobot_db()


def get_commodity_market_status() -> Dict[str, Any]:
    """COMEX / MCX Commodities run Mon–Fri nearly 24x5 (closed Sat–Sun)."""
    now = datetime.now(IST)
    wd = now.weekday()  # 0=Mon .. 4=Fri
    is_open = wd < 5
    return {
        "status": "LIVE" if is_open else "CLOSED",
        "label": "COMMODITIES 24x5 MON–FRI" if is_open else "COMMODITIES WEEKEND • LAST CLOSE",
        "is_open": is_open,
        "time_ist": now.strftime("%Y-%m-%d %H:%M IST"),
    }


def get_all_market_sessions() -> Dict[str, Any]:
    return {
        "india": get_nse_market_status(),
        "us": get_us_market_status(),
        "commodities": get_commodity_market_status(),
    }


def set_autobot_enabled(enabled: bool) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        conn.execute("UPDATE autobot_state SET enabled = ? WHERE id = 1", (1 if enabled else 0,))
        conn.commit()
    finally:
        conn.close()
    return get_autobot_status()


def get_autobot_status() -> Dict[str, Any]:
    conn = _get_conn()
    try:
        st = conn.execute("SELECT * FROM autobot_state WHERE id = 1").fetchone()
        logs = conn.execute("SELECT * FROM autobot_logs ORDER BY id DESC LIMIT 15").fetchall()
        return {
            "enabled": bool(st["enabled"]) if st else True,
            "min_conviction": float(st["min_conviction"]) if st else 75.0,
            "max_positions": int(st["max_positions"]) if st else 6,
            "last_run_ist": st["last_run_ist"] if st else None,
            "sessions": get_all_market_sessions(),
            "logs": [dict(r) for r in logs],
        }
    finally:
        conn.close()


def _classify_market(symbol: str) -> str:
    if symbol in ("GC=F", "SI=F", "CL=F", "BZ=F"):
        return "commodities"
    if symbol.endswith(".NS") or symbol in ("^NSEI", "^BSESN", "^NSEBANK"):
        return "india"
    return "us"


def _score_quote_for_bot(q: Dict[str, Any]) -> Dict[str, Any]:
    pct = float(q.get("pct_change", 0) or 0)
    rng = float(q.get("intraday_range_pct", 0) or 0)
    price = float(q.get("price", 0) or 0)
    hi = float(q.get("day_high", price) or price)
    lo = float(q.get("day_low", price) or price)
    span = max(0.01, hi - lo)
    pos_in_range = (price - lo) / span  # 1.0 = near day high, 0.0 = near day low

    # Directional momentum conviction
    if pct >= 0.45 and pos_in_range >= 0.58:
        side = "LONG"
        conv = min(92.0, 62.0 + abs(pct) * 7.5 + pos_in_range * 14.0 + min(8.0, rng * 2.0))
    elif pct <= -0.45 and pos_in_range <= 0.42:
        side = "SHORT"
        conv = min(92.0, 62.0 + abs(pct) * 7.5 + (1.0 - pos_in_range) * 14.0 + min(8.0, rng * 2.0))
    else:
        side = "HOLD"
        conv = 50.0 + min(20.0, abs(pct) * 6.0)

    return {"side": side, "conviction": round(conv, 1), "pos_in_range": round(pos_in_range, 2)}


def run_autobot_cycle(quotes: Dict[str, Dict[str, Any]], force_scan: bool = False) -> Dict[str, Any]:
    """
    Evaluate Nifty 50, Sensex, Commodities, India Heavyweights & US Mega-Caps.
    Executes high-conviction (>= 75%) paper trades when the market is open Mon–Fri
    (or when force_scan=True for live testing).
    """
    state = get_autobot_status()
    if not state["enabled"] and not force_scan:
        return {"executed": [], "skipped_reason": "Auto-Bot paused", "status": state}

    sessions = state["sessions"]
    live_prices = {s: float(q["price"]) for s, q in quotes.items() if q.get("price")}
    portfolio = get_portfolio(live_prices)
    open_syms = {p["symbol"] for p in portfolio.get("open_positions", [])}

    if len(open_syms) >= state["max_positions"]:
        return {"executed": [], "skipped_reason": f"Max {state['max_positions']} open positions reached", "status": state}

    candidates_pool = list(dict.fromkeys(
        COMMODITY_AND_INDEX_SYMBOLS
        + [h["symbol"] for h in NIFTY_CORE_HEAVYWEIGHTS]
        + US_SCREENER_SYMBOLS[:12]
    ))

    scored: List[Dict[str, Any]] = []
    for sym in candidates_pool:
        q = quotes.get(sym)
        if not q or not q.get("price"):
            continue
        mkt = _classify_market(sym)
        mkt_open = sessions.get(mkt, {}).get("is_open", False)
        if not mkt_open and not force_scan:
            continue
        sc = _score_quote_for_bot(q)
        if sc["side"] in ("LONG", "SHORT") and sc["conviction"] >= state["min_conviction"] and sym not in open_syms:
            scored.append({**q, **sc, "market": mkt})

    scored.sort(key=lambda x: x["conviction"], reverse=True)
    executed: List[Dict[str, Any]] = []
    avail_cash = float(portfolio.get("available_cash", 0))
    total_eq = float(portfolio.get("total_equity", 10000.0))
    risk_budget = max(100.0, total_eq * 0.01)  # 1% risk per trade

    conn = _get_conn()
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    try:
        conn.execute("UPDATE autobot_state SET last_run_ist = ? WHERE id = 1", (now_ist,))
        for cand in scored[:2]:  # Execute top 2 setups per cycle
            if len(open_syms) >= state["max_positions"]:
                break
            price = float(cand["price"])
            side = cand["side"]
            sl_dist = max(price * 0.008, abs(float(cand.get("day_high", price)) - float(cand.get("day_low", price))) * 0.35)
            sl = round(price - sl_dist if side == "LONG" else price + sl_dist, 2)
            tp = round(price + sl_dist * 2.0 if side == "LONG" else price - sl_dist * 2.0, 2)

            # 1% risk qty capped by 25% of 5x MIS buying power
            qty_risk = int(max(1, risk_budget // max(0.5, sl_dist)))
            max_affordable = int(max(0, (avail_cash * 5.0 * 0.28) // price))
            qty = min(qty_risk, max_affordable)
            if qty <= 0:
                continue

            try:
                pos = place_order(
                    symbol=cand["symbol"],
                    side=side,
                    qty=qty,
                    live_price=price,
                    product="MIS",
                    stop_loss=sl,
                    target_price=tp,
                    notes=f"AutoBot {cand['market'].upper()} ({cand['conviction']}%)",
                )
                open_syms.add(cand["symbol"])
                avail_cash -= (qty * price) / 5.0
                reason = f"Conviction {cand['conviction']}% | Move {cand['pct_change']:+.2f}% | RangePos {cand['pos_in_range']}"
                conn.execute(
                    """
                    INSERT INTO autobot_logs (symbol, market, action, conviction, price, qty, status, reason, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'EXECUTED', ?, ?)
                    """,
                    (cand["symbol"], cand["market"].upper(), side, cand["conviction"], price, qty, reason, now_ist),
                )
                executed.append(pos)
            except Exception as exc:
                conn.execute(
                    """
                    INSERT INTO autobot_logs (symbol, market, action, conviction, price, qty, status, reason, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'SKIPPED', ?, ?)
                    """,
                    (cand["symbol"], cand["market"].upper(), side, cand["conviction"], price, qty, str(exc)[:120], now_ist),
                )
        conn.commit()
    finally:
        conn.close()

    return {"executed": executed, "candidates_evaluated": len(scored), "status": get_autobot_status()}

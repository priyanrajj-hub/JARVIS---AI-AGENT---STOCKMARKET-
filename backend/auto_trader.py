"""
Hybrid Autonomous Paper-Trading Engine (Mon–Fri Market-Session Aware).
Monitors Nifty 50, Sensex, Commodities (Gold, Silver, Crude Oil), India NSE Heavyweights,
and Top US Mega-Caps. Validates top candidates with the ML Predictor & Smoke
Detector before executing heuristic signal-score (>=75) paper trades under a
SQLAlchemy transaction. Signal score is heuristic (NOT a calibrated probability).
"""

from __future__ import annotations

import threading
import time as _time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy import desc, select

from .db import (
    AutobotLog,
    AutobotState,
    DB_PATH,
    init_all_tables,
    sa_session,
    upsert_rag_document,
)
from .market_data import fetch_chart_sync, get_nse_market_status, get_us_market_status
from .paper_trader import get_portfolio, place_order_in_session
from .predictor import run_ml_prediction
from .sectors import COMMODITY_AND_INDEX_SYMBOLS, NIFTY_CORE_HEAVYWEIGHTS, US_SCREENER_SYMBOLS
from .technicals import compute_technicals

IST = timezone(timedelta(hours=5, minutes=30))


def init_autobot_db() -> None:
    init_all_tables()


init_autobot_db()


def get_commodity_market_status() -> Dict[str, Any]:
    """COMEX / MCX Commodities run Mon–Fri nearly 24x5 (closed Sat–Sun)."""
    now = datetime.now(IST)
    wd = now.weekday()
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
    init_all_tables()
    with sa_session(write=True) as sess:
        st = sess.get(AutobotState, 1)
        if st is None:
            st = AutobotState(id=1, enabled=bool(enabled), min_conviction=75.0, max_positions=6)
            sess.add(st)
        else:
            st.enabled = bool(enabled)
    return get_autobot_status()


def get_autobot_status() -> Dict[str, Any]:
    init_all_tables()
    with sa_session(write=False) as sess:
        st = sess.get(AutobotState, 1)
        logs = sess.scalars(select(AutobotLog).order_by(desc(AutobotLog.id)).limit(15)).all()
        return {
            "enabled": bool(st.enabled) if st else True,
            "min_signal_score": float(st.min_conviction) if st else 75.0,
            "min_conviction": float(st.min_conviction) if st else 75.0,
            "score_note": "Heuristic signal score (0-100) from price momentum and intraday range position; NOT a calibrated win probability.",
            "max_positions": int(st.max_positions) if st else 6,
            "last_run_ist": st.last_run_ist if st else None,
            "sessions": get_all_market_sessions(),
            "logs": [
                {
                    "id": r.id,
                    "symbol": r.symbol,
                    "market": r.market,
                    "action": r.action,
                    "signal_score": r.conviction,
                    "conviction": r.conviction,
                    "price": r.price,
                    "qty": r.qty,
                    "status": r.status,
                    "reason": r.reason,
                    "created_at": r.created_at,
                }
                for r in logs
            ],
        }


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
    pos_in_range = (price - lo) / span

    if pct >= 0.45 and pos_in_range >= 0.58:
        side = "LONG"
        conv = min(92.0, 62.0 + abs(pct) * 7.5 + pos_in_range * 14.0 + min(8.0, rng * 2.0))
    elif pct <= -0.45 and pos_in_range <= 0.42:
        side = "SHORT"
        conv = min(92.0, 62.0 + abs(pct) * 7.5 + (1.0 - pos_in_range) * 14.0 + min(8.0, rng * 2.0))
    else:
        side = "HOLD"
        conv = 50.0 + min(20.0, abs(pct) * 6.0)

    return {"side": side, "signal_score": round(conv, 1), "conviction": round(conv, 1), "pos_in_range": round(pos_in_range, 2)}


def _validate_candidate_with_ml_smoke(
    cand: Dict[str, Any],
    quotes: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Confirm top Auto-Bot candidates using the canonical 5m ML+DL Predictor & Smoke Detector
    to prevent trading into crash/surge traps. Falls back cleanly if chart fetch fails.
    """
    sym = cand["symbol"]
    side = cand["side"]
    conv = float(cand["conviction"])
    price = float(cand["price"])
    sl_dist = max(price * 0.008, abs(float(cand.get("day_high", price)) - float(cand.get("day_low", price))) * 0.35)
    sl = round(price - sl_dist if side == "LONG" else price + sl_dist, 2)
    tp = round(price + sl_dist * 2.0 if side == "LONG" else price - sl_dist * 2.0, 2)
    ml_note = ""

    try:
        ch = fetch_chart_sync(sym, interval="5m", force=False)
        tech = compute_technicals(ch["df"], interval="5m")
        pred = run_ml_prediction(tech["df"], interval="5m", steps_ahead=12, symbol=sym, canonical_df=tech["df"], quotes=quotes)
        smoke = pred.get("smoke_alert") or {}
        crash_smoke = float(smoke.get("crash_smoke_pct", 0) or 0)
        surge_smoke = float(smoke.get("surge_smoke_pct", 0) or 0)
        atr = max(float(tech["snapshot"].get("atr14", price * 0.006)), price * 0.004)

        if side == "LONG" and crash_smoke >= 62.0 and crash_smoke > surge_smoke + 12.0:
            return {**cand, "blocked": True, "block_reason": f"Blocked by Crash Smoke ({crash_smoke:.0f}% fall risk)"}
        if side == "SHORT" and surge_smoke >= 62.0 and surge_smoke > crash_smoke + 12.0:
            return {**cand, "blocked": True, "block_reason": f"Blocked by Surge Smoke ({surge_smoke:.0f}% breakout prob)"}

        # Boost or trim conviction if ML+DL EOD agrees/disagrees
        if (side == "LONG" and pred["bias"] == "BULLISH") or (side == "SHORT" and pred["bias"] == "BEARISH"):
            conv = min(96.0, conv + 4.0)
        elif (side == "LONG" and pred["bias"] == "BEARISH") or (side == "SHORT" and pred["bias"] == "BULLISH"):
            conv = max(50.0, conv - 6.0)

        sl_dist = max(price * 0.005, 1.5 * atr)
        sl = round(price - sl_dist if side == "LONG" else price + sl_dist, 2)
        tp = round(price + sl_dist * 2.2 if side == "LONG" else price - sl_dist * 2.2, 2)
        ml_note = f" | ML EOD {pred['expected_move_pct']:+.2f}% | Smoke F:{crash_smoke:.0f}%/R:{surge_smoke:.0f}%"
    except Exception:
        pass

    return {
        **cand,
        "conviction": round(conv, 1),
        "sl": sl,
        "tp": tp,
        "sl_dist": sl_dist,
        "ml_note": ml_note,
        "blocked": False,
    }


def run_autobot_cycle(quotes: Dict[str, Dict[str, Any]], force_scan: bool = False) -> Dict[str, Any]:
    """
    Evaluate Nifty 50, Sensex, Commodities, India Heavyweights & US Mega-Caps.
    Executes signal-score (>= 75 heuristic threshold, NOT probability) paper trades
    when the market is open Mon–Fri (or when force_scan=True).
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
    risk_budget = max(100.0, total_eq * 0.01)

    # Validate top 4 candidates outside DB lock first (network + ML+DL inference)
    validated: List[Dict[str, Any]] = []
    for cand in scored[:4]:
        validated.append(_validate_candidate_with_ml_smoke(cand, quotes))

    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with sa_session(write=True) as sess:
        st = sess.get(AutobotState, 1)
        if st is not None:
            st.last_run_ist = now_ist

        for cand in validated:
            if len(open_syms) >= state["max_positions"] or len(executed) >= 2:
                break

            price = float(cand["price"])
            side = cand["side"]
            if cand.get("blocked"):
                sess.add(
                    AutobotLog(
                        symbol=cand["symbol"],
                        market=cand["market"].upper(),
                        action=side,
                        conviction=cand["conviction"],
                        price=price,
                        qty=0,
                        status="SKIPPED",
                        reason=cand["block_reason"],
                        created_at=now_ist,
                    )
                )
                continue

            if cand["conviction"] < state["min_conviction"]:
                sess.add(
                    AutobotLog(
                        symbol=cand["symbol"],
                        market=cand["market"].upper(),
                        action=side,
                        conviction=cand["conviction"],
                        price=price,
                        qty=0,
                        status="SKIPPED",
                        reason=f"ML score dropped to {cand['conviction']}%",
                        created_at=now_ist,
                    )
                )
                continue

            sl_dist = float(cand["sl_dist"])
            sl = float(cand["sl"])
            tp = float(cand["tp"])

            qty_risk = int(max(1, risk_budget // max(0.5, sl_dist)))
            max_affordable = int(max(0, (avail_cash * 5.0 * 0.28) // price))
            if max_affordable == 0 and (price / 5.0) <= avail_cash * 0.9:
                max_affordable = 1
            qty = min(qty_risk, max_affordable)
            if qty <= 0:
                sess.add(
                    AutobotLog(
                        symbol=cand["symbol"],
                        market=cand["market"].upper(),
                        action=side,
                        conviction=cand["conviction"],
                        price=price,
                        qty=0,
                        status="SKIPPED",
                        reason=f"Margin > available ₹{avail_cash:,.0f}",
                        created_at=now_ist,
                    )
                )
                continue

            try:
                pos = place_order_in_session(
                    sess=sess,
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
                reason = f"Score {cand['conviction']} | Move {cand['pct_change']:+.2f}%{cand.get('ml_note', '')}"
                sess.add(
                    AutobotLog(
                        symbol=cand["symbol"],
                        market=cand["market"].upper(),
                        action=side,
                        conviction=cand["conviction"],
                        price=price,
                        qty=qty,
                        status="EXECUTED",
                        reason=reason[:140],
                        created_at=now_ist,
                    )
                )
                executed.append(pos)
            except Exception as exc:
                sess.add(
                    AutobotLog(
                        symbol=cand["symbol"],
                        market=cand["market"].upper(),
                        action=side,
                        conviction=cand["conviction"],
                        price=price,
                        qty=qty,
                        status="SKIPPED",
                        reason=str(exc)[:120],
                        created_at=now_ist,
                    )
                )

    if executed:
        try:
            summary = "; ".join(f"{e['side']} {e['qty']} {e['symbol']} @ {e['entry_price']}" for e in executed)
            upsert_rag_document(
                doc_id="DB-AUTOBOT-LAST",
                title="Latest Autonomous Auto-Bot Executions",
                category="DB AutoBot Memory",
                content=f"Executed at {now_ist}: {summary}.",
            )
        except Exception:
            pass

    return {"executed": executed, "candidates_evaluated": len(scored), "status": get_autobot_status()}


_LAST_AUTO_TICK = 0.0
_AUTO_TICK_LOCK = threading.Lock()


def maybe_autobot_tick(quotes: Dict[str, Dict[str, Any]], min_interval_sec: float = 120.0) -> None:
    """Throttled self-running Auto-Bot trigger during active Mon-Fri market sessions."""
    global _LAST_AUTO_TICK
    if not quotes:
        return
    now_m = _time.monotonic()
    if (now_m - _LAST_AUTO_TICK) < min_interval_sec:
        return
    if not _AUTO_TICK_LOCK.acquire(blocking=False):
        return
    try:
        if (_time.monotonic() - _LAST_AUTO_TICK) < min_interval_sec:
            return
        _LAST_AUTO_TICK = _time.monotonic()
        sessions = get_all_market_sessions()
        if any(s.get("is_open") for s in sessions.values()):
            run_autobot_cycle(quotes, force_scan=False)
    except Exception:
        pass
    finally:
        _AUTO_TICK_LOCK.release()

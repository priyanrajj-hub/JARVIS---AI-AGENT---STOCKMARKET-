"""
Exact Strategy Engine for Video 25YYLfgI0Kk:
'Intraday Trading A to Z | Stock Selection, Entry & Stop Loss' (Stonkzz / MohanRaj).

Implements:
1. Sentiment Threshold Classification (Slightly +/- 0.3-0.4%, +/- 1%, Super +/- 1.5-2%+)
2. Nifty Heavyweight Tug-of-War & Sideways/Expiry Conflict Detector
3. Top-2/3 Sector Heavyweight Deduction & Divergence Signals
4. IST Session Timing Rules (09:15-09:30 Observe, 09:30-10:00 Prime Entry, 10:00-15:30 Active)
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List

from .sectors import CORE_SECTOR_IDS, NIFTY_CORE_HEAVYWEIGHTS

IST = timezone(timedelta(hours=5, minutes=30))


def classify_sentiment(pct_change: float) -> Dict[str, str]:
    """Classify move using the video's exact percentage thresholds."""
    if pct_change >= 1.50:
        return {"label": "SUPER POSITIVE", "bias": "BULLISH", "strength": "STRONG"}
    if pct_change >= 0.40:
        return {"label": "POSITIVE", "bias": "BULLISH", "strength": "MODERATE"}
    if pct_change >= 0.15:
        return {"label": "SLIGHTLY POSITIVE", "bias": "NEUTRAL", "strength": "WEAK"}
    if pct_change <= -1.50:
        return {"label": "SUPER NEGATIVE", "bias": "BEARISH", "strength": "STRONG"}
    if pct_change <= -0.40:
        return {"label": "NEGATIVE", "bias": "BEARISH", "strength": "MODERATE"}
    if pct_change <= -0.15:
        return {"label": "SLIGHTLY NEGATIVE", "bias": "NEUTRAL", "strength": "WEAK"}
    return {"label": "FLAT / NEUTRAL", "bias": "NEUTRAL", "strength": "WEAK"}


def get_ist_session_phase(now_ist: datetime | None = None) -> Dict[str, str]:
    """Return the video's intraday timing guidance for the current IST clock."""
    now = now_ist or datetime.now(IST)
    weekday = now.weekday()
    hhmm = now.hour * 100 + now.minute

    if weekday >= 5 or hhmm < 900 or hhmm > 1530:
        return {
            "phase": "POST_MARKET_REVIEW",
            "title": "Post-Market Analysis",
            "guidance": "Mark Support/Resistance zones on top sector heavyweights for tomorrow's 09:15 AM open.",
        }
    if 900 <= hhmm < 915:
        return {
            "phase": "PRE_OPEN",
            "title": "Pre-Open (09:00–09:15)",
            "guidance": "Observe pre-open equilibrium on Nifty 50, Bank Nifty, HDFC Bank, ICICI Bank, and Reliance.",
        }
    if 915 <= hhmm < 930:
        return {
            "phase": "OBSERVE_WINDOW",
            "title": "Observe Heavyweights (09:15–09:30)",
            "guidance": "Do not rush entries. Watch which of the 8 core sectors and Top-3 heavyweights lead Nifty.",
        }
    if 930 <= hhmm <= 1000:
        return {
            "phase": "PRIME_ENTRY_WINDOW",
            "title": "Prime Entry Window (09:30–10:00)",
            "guidance": "Select strongest/weakest sector heavyweight at S/R zone; confirm bounce or breakout candle.",
        }
    return {
        "phase": "ACTIVE_SESSION",
        "title": "Active Session (10:00–15:30)",
        "guidance": "Re-evaluate heavyweight conflict; avoid option buying if leaders are split (sideways decay risk).",
    }


def analyze_video_market_logic(
    quotes: Dict[str, Dict[str, Any]],
    sectors_out: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Execute the video's top-down heavyweight deduction & sideways market detector.
    """
    nifty = quotes.get("^NSEI", {})
    banknifty = quotes.get("^NSEBANK", {})
    nifty_pct = float(nifty.get("pct_change", 0.0))
    bn_pct = float(banknifty.get("pct_change", 0.0))

    # 1. Track Nifty 50's top heavyweights (HDFC, ICICI, Reliance, Infy, Bharti, L&T, TCS, ITC)
    heavyweights = []
    bull_weight = 0.0
    bear_weight = 0.0
    bull_count = 0
    bear_count = 0

    for hw in NIFTY_CORE_HEAVYWEIGHTS:
        q = quotes.get(hw["symbol"])
        if not q:
            continue
        pct = float(q["pct_change"])
        sent = classify_sentiment(pct)
        impact = round((hw["nifty_weight"] / 100.0) * pct, 3)
        if pct >= 0.35:
            bull_weight += hw["nifty_weight"]
            bull_count += 1
        elif pct <= -0.35:
            bear_weight += hw["nifty_weight"]
            bear_count += 1

        heavyweights.append({
            "symbol": hw["symbol"],
            "short": hw["symbol"].replace(".NS", ""),
            "name": hw["name"],
            "sector": hw["sector"],
            "nifty_weight": hw["nifty_weight"],
            "price": q["price"],
            "pct_change": pct,
            "nifty_impact_pct": impact,
            "sentiment": sent["label"],
            "bias": sent["bias"],
        })

    # 2. Heavyweight Conflict / Sideways Market Detector
    # Video rule: if major heavyweights pull in opposite directions (e.g. HDFC/ICICI/Infy negative while Reliance/TCS positive)
    top3_syms = {"HDFCBANK.NS", "ICICIBANK.NS", "RELIANCE.NS"}
    top3 = [h for h in heavyweights if h["symbol"] in top3_syms]
    top3_bull = [h for h in top3 if h["pct_change"] >= 0.30]
    top3_bear = [h for h in top3 if h["pct_change"] <= -0.30]

    is_sideways_conflict = False
    regime_reason = ""
    if (bull_count >= 2 and bear_count >= 2) or (len(top3_bull) >= 1 and len(top3_bear) >= 1):
        is_sideways_conflict = True
        bull_names = ", ".join(h["short"] for h in heavyweights if h["pct_change"] >= 0.30)[:40]
        bear_names = ", ".join(h["short"] for h in heavyweights if h["pct_change"] <= -0.30)[:40]
        regime_reason = (
            f"Heavyweights split ({bull_names or 'Gainers'} vs {bear_names or 'Losers'}). "
            "Expect range-bound / sideways Nifty action; avoid Option Buying on expiry due to premium decay."
        )
    elif abs(nifty_pct) >= 0.80 and bull_weight > bear_weight * 2.0:
        regime_reason = "Strong broad heavyweight alignment supporting Bullish trend continuation."
    elif abs(nifty_pct) >= 0.80 and bear_weight > bull_weight * 2.0:
        regime_reason = "Strong broad heavyweight selling confirming Bearish trend continuation."
    else:
        regime_reason = "Moderate index momentum — focus only on the Top-3 heavyweights of the strongest/weakest sector."

    # 3. Core 8 Sectors Top-2/3 Heavyweight Deduction
    sector_deductions = []
    for sec in sectors_out:
        if sec["id"] not in CORE_SECTOR_IDS:
            continue
        # Stocks in sectors.py are ordered by size (#1, #2, #3 heavyweights first)
        # Re-map by original sector_share descending to get true #1, #2, #3 heavyweights
        by_size = sorted(sec["stocks"], key=lambda x: x.get("sector_share", 0), reverse=True)
        top3_sec = by_size[:3]
        sec_pct = float(sec["weighted_pct_change"])
        sec_sent = classify_sentiment(sec_pct)

        deduction = ""
        if len(top3_sec) >= 2:
            lead = top3_sec[0]
            runner = top3_sec[1]
            lead_pct = float(lead["pct_change"])
            if (sec_pct > 0.35 and lead_pct < 0.1) or (sec_pct < -0.35 and lead_pct > -0.1):
                deduction = (
                    f"Divergence: {lead['symbol'].replace('.NS', '')} (#1, {lead['sector_share']}%) is flat/opposite ({lead_pct:+.2f}%), "
                    f"so {runner['symbol'].replace('.NS', '')} (#2) is driving the sector move."
                )
            else:
                deduction = (
                    f"Leader-Driven: {lead['symbol'].replace('.NS', '')} ({lead_pct:+.2f}%) & "
                    f"{runner['symbol'].replace('.NS', '')} ({runner['pct_change']:+.2f}%) are driving {sec['name']}."
                )

        sector_deductions.append({
            "id": sec["id"],
            "name": sec["name"],
            "rank": sec["rank"],
            "weighted_pct_change": sec_pct,
            "sentiment": sec_sent["label"],
            "bias": sec_sent["bias"],
            "deduction": deduction,
            "top_heavyweights": [
                {
                    "symbol": st["symbol"],
                    "short": st["symbol"].replace(".NS", ""),
                    "sector_share": st["sector_share"],
                    "price": st["price"],
                    "pct_change": st["pct_change"],
                }
                for st in top3_sec
            ],
        })

    return {
        "nifty_sentiment": classify_sentiment(nifty_pct),
        "nifty_pct": nifty_pct,
        "banknifty_sentiment": classify_sentiment(bn_pct),
        "banknifty_pct": bn_pct,
        "session_phase": get_ist_session_phase(),
        "is_sideways_conflict": is_sideways_conflict,
        "market_regime": "SIDEWAYS / CONFLICT" if is_sideways_conflict else ("TRENDING" if abs(nifty_pct) >= 0.65 else "SELECTIVE"),
        "regime_reason": regime_reason,
        "bull_weight": round(bull_weight, 1),
        "bear_weight": round(bear_weight, 1),
        "heavyweights": heavyweights,
        "core_sector_deductions": sector_deductions,
    }

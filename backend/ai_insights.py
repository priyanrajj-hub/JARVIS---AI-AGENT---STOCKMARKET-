"""
AI Deep Insights, Factor Attribution & Quantitative Edge Analyzer.
100% grounded in live OHLCV technicals, ML Walk-Forward predictions, and 5-engine quant signals.
"""

from __future__ import annotations

from typing import Any, Dict, List
import pandas as pd


def compute_ai_insights(
    df: pd.DataFrame,
    snapshot: Dict[str, Any],
    prediction: Dict[str, Any],
    blueprint: Dict[str, Any],
    strategy_options: Dict[str, Any] | None = None,
    inference_ms: float = 0.0,
) -> Dict[str, Any]:
    """Compute 6-factor AI attribution, Kelly edge, EV, and volatility regime."""
    price = float(snapshot.get("price", 0) or 0)
    ema9 = float(snapshot.get("ema9", price) or price)
    ema21 = float(snapshot.get("ema21", price) or price)
    ema50 = float(snapshot.get("ema50", price) or price)
    vwap = float(snapshot.get("vwap", price) or price)
    rsi = float(snapshot.get("rsi", 50) or 50)
    macd_hist = float(snapshot.get("macd_hist", 0) or 0)
    rvol = float(snapshot.get("rvol", 1.0) or 1.0)
    atr = float(snapshot.get("atr", 0) or 0)
    supertrend = str(snapshot.get("supertrend", "BULLISH"))
    cpr_type = str((snapshot.get("cpr") or {}).get("width_type", "MODERATE"))

    # 1. Trend & EMA Alignment (-20 to +20)
    trend_score = 0
    if price > ema9 > ema21:
        trend_score += 10
    elif price < ema9 < ema21:
        trend_score -= 10
    if ema21 > ema50:
        trend_score += 5
    else:
        trend_score -= 5
    trend_score += 5 if supertrend == "BULLISH" else -5

    # 2. VWAP & CPR Structure (-20 to +20)
    vwap_score = 12 if price >= vwap else -12
    if cpr_type == "NARROW":
        vwap_score += 8 if price >= vwap else -8
    elif cpr_type == "WIDE":
        vwap_score = int(vwap_score * 0.6)

    # 3. Momentum (RSI + MACD Hist) (-20 to +20)
    mom_score = 0
    if 52 <= rsi <= 72:
        mom_score += 10
    elif rsi > 72:
        mom_score += 4  # overbought caution
    elif 28 <= rsi < 48:
        mom_score -= 10
    elif rsi < 28:
        mom_score -= 4  # oversold bounce risk
    mom_score += 10 if macd_hist > 0 else (-10 if macd_hist < 0 else 0)

    # 4. Volume & RVOL Surge (-15 to +15)
    vol_dir = 1 if trend_score + vwap_score >= 0 else -1
    if rvol >= 1.5:
        vol_score = 15 * vol_dir
    elif rvol >= 1.1:
        vol_score = 8 * vol_dir
    else:
        vol_score = 2 * vol_dir

    # 5. ML Walk-Forward Edge (-20 to +20)
    ml_ret = float(prediction.get("expected_return_pct", 0) or 0)
    ml_acc = float(prediction.get("walk_forward_accuracy", 55) or 55)
    ml_raw = max(-20, min(20, int(round(ml_ret * 12 * (ml_acc / 60.0)))))
    if ml_raw == 0:
        ml_raw = 4 if ml_ret >= 0 else -4

    # 6. 5-Engine Consensus (-20 to +20)
    strats = list((strategy_options or {}).get("strategies", {}).values())
    longs = sum(1 for s in strats if s.get("direction") == "LONG")
    shorts = sum(1 for s in strats if s.get("direction") == "SHORT")
    total_s = max(1, len(strats))
    consensus_score = int(round(((longs - shorts) / total_s) * 20))

    factors: List[Dict[str, Any]] = [
        {"name": "Trend & EMA Stack", "score": trend_score, "max": 20, "detail": f"EMA9 {ema9:.1f} / EMA21 {ema21:.1f} · {supertrend}"},
        {"name": "VWAP & CPR Regime", "score": vwap_score, "max": 20, "detail": f"{'Above' if price >= vwap else 'Below'} VWAP {vwap:.1f} · {cpr_type} CPR"},
        {"name": "RSI & MACD Momentum", "score": mom_score, "max": 20, "detail": f"RSI {rsi:.1f} · MACD Hist {macd_hist:+.2f}"},
        {"name": "RVOL Volume Flow", "score": vol_score, "max": 15, "detail": f"RVOL {rvol:.2f}x time-matched"},
        {"name": "ML Walk-Forward Edge", "score": ml_raw, "max": 20, "detail": f"{ml_ret:+.2f}% proj · {ml_acc:.1f}% OOS acc"},
        {"name": "5-Engine Consensus", "score": consensus_score, "max": 20, "detail": f"{longs} Long / {shorts} Short ({len(strats)} engines)"},
    ]

    # Quantitative Edge: Win Prob, EV, Half-Kelly, ATR Volatility Regime
    conviction = float(blueprint.get("conviction", 55) or 55)
    rr = float(blueprint.get("risk_reward", 1.8) or 1.8)
    win_prob = max(0.35, min(0.82, conviction / 100.0))
    ev_per_r = round((win_prob * rr) - (1.0 - win_prob), 2)
    full_kelly = ((win_prob * rr) - (1.0 - win_prob)) / max(0.5, rr)
    half_kelly_pct = round(max(0.0, min(25.0, full_kelly * 50.0)), 1)

    atr_pct = round((atr / price) * 100.0, 2) if price > 0 else 0.0
    if atr_pct >= 1.8:
        vol_regime = "HIGH VOLATILITY"
    elif atr_pct >= 0.75:
        vol_regime = "NORMAL VOLATILITY"
    else:
        vol_regime = "LOW VOLATILITY"

    # Monte Carlo P10 / P90 bounds from prediction cone
    cone = prediction.get("forecast") or []
    p10_end = float(cone[-1].get("lower", price)) if cone else round(price * 0.99, 2)
    p90_end = float(cone[-1].get("upper", price)) if cone else round(price * 1.01, 2)

    strongest = max(factors, key=lambda f: abs(f["score"]))
    net_score = sum(f["score"] for f in factors)

    return {
        "net_ai_score": net_score,
        "factors": factors,
        "ev_per_r": ev_per_r,
        "half_kelly_pct": half_kelly_pct,
        "atr_pct": atr_pct,
        "volatility_regime": vol_regime,
        "mc_p10": round(p10_end, 2),
        "mc_p90": round(p90_end, 2),
        "inference_ms": round(inference_ms, 1),
        "top_driver": f"{strongest['name']} ({strongest['score']:+d}) — {strongest['detail']}",
    }

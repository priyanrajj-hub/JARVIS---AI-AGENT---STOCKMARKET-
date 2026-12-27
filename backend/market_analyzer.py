"""
Complete 360° Market Analyser Engine.
Combines every live signal source for any NSE or US stock into a single
transparent, zero-hallucination 5-pillar verdict:
  1. Technicals & Price Structure (25 pts)  — VWAP, EMA stack, RSI, Supertrend, TradingView TA
  2. AI Movement & Calibration    (20 pts)  — ML+DL ensemble direction, model agreement, baseline gate
  3. Valuation vs Peers / Growth  (20 pts)  — P/E vs Industry P/E (Tickertape), Fwd P/E, Analyst Upside
  4. Institutional Flow & Mood    (20 pts)  — 6Q FII/DII/MF/Promoter QoQ accumulation, MMI / Fear & Greed
  5. Fundamental Quality & Risk   (15 pts)  — Fiscal.ai score, ROE, Debt/Equity, Smoke Detector risk
Also synthesizes actionable, one-click suggested Price Alert rules from live
Support, Resistance, Stop-Loss, and AI Target levels.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def build_complete_market_analysis(
    symbol: str,
    stock_data: Dict[str, Any],
    tickertape: Optional[Dict[str, Any]] = None,
    mmi: Optional[Dict[str, Any]] = None,
    yahoo_fund: Optional[Dict[str, Any]] = None,
    fiscal: Optional[Dict[str, Any]] = None,
    tv_ta: Optional[Dict[str, Any]] = None,
    screener_in: Optional[Dict[str, Any]] = None,
    us_intel: Optional[Dict[str, Any]] = None,
    fear_greed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    snap = stock_data.get("snapshot") or {}
    pred = stock_data.get("prediction") or {}
    bp = stock_data.get("blueprint") or {}
    curr = stock_data.get("currency") or ("INR" if symbol.upper().endswith((".NS", ".BO")) else "USD")
    price = float(stock_data.get("price") or snap.get("price") or 0.0)

    catalysts: List[str] = []
    risks: List[str] = []

    # --- Pillar 1: Technicals & Price Structure (0..25) ---
    tech_score = 12.5
    if snap.get("above_vwap") is True:
        tech_score += 3.0
        catalysts.append("Trading above intraday VWAP")
    elif snap.get("above_vwap") is False:
        tech_score -= 2.5
        risks.append("Trading below intraday VWAP")

    st_bias = str(snap.get("supertrend_bias") or "").upper()
    if st_bias == "BULLISH":
        tech_score += 3.0
    elif st_bias == "BEARISH":
        tech_score -= 2.5

    rsi = float(snap.get("rsi14") or 50.0)
    if 52.0 <= rsi <= 68.0:
        tech_score += 2.0
    elif rsi > 74.0:
        tech_score -= 2.0
        risks.append(f"Overbought RSI ({rsi:.1f})")
    elif rsi < 28.0:
        tech_score += 1.0
        catalysts.append(f"Oversold RSI bounce zone ({rsi:.1f})")

    tv_score = float((tv_ta or stock_data.get("tradingview_ta") or {}).get("summary_score") or 0.0)
    tv_rating = str((tv_ta or stock_data.get("tradingview_ta") or {}).get("summary_rating") or "NEUTRAL")
    tech_score += tv_score * 4.5
    if tv_rating in ("STRONG BUY", "BUY"):
        catalysts.append(f"TradingView TA: {tv_rating}")
    elif tv_rating in ("STRONG SELL", "SELL"):
        risks.append(f"TradingView TA: {tv_rating}")
    tech_score = round(_clamp(tech_score, 0.0, 25.0), 1)

    # --- Pillar 2: AI Movement & Calibration (0..20) ---
    ai_score = 10.0
    move_pct = float(pred.get("expected_move_pct") or 0.0)
    msum = pred.get("movement_summary") or {}
    agreement = float(msum.get("model_agreement_pct") or 50.0)
    beats_base = bool((pred.get("validation") or {}).get("beats_baseline"))
    if move_pct > 0.25:
        ai_score += min(6.0, move_pct * 3.5)
        catalysts.append(f"AI ensemble projects +{move_pct:.2f}% to close ({agreement:.0f}% model agreement)")
    elif move_pct < -0.25:
        ai_score -= min(6.0, abs(move_pct) * 3.5)
        risks.append(f"AI ensemble projects {move_pct:.2f}% to close ({agreement:.0f}% model agreement)")

    if beats_base:
        ai_score += 3.0
        catalysts.append("ML MAE beats random-walk baseline")
    else:
        ai_score -= 1.0
        risks.append("ML MAE does not beat random-walk baseline (use lower size)")
    if agreement >= 75.0:
        ai_score += 1.5
    ai_score = round(_clamp(ai_score, 0.0, 20.0), 1)

    # --- Pillar 3: Valuation vs Industry Peers & Analyst Targets (0..20) ---
    val_score = 10.0
    tt_rat = (tickertape or {}).get("ratios") or {}
    us_rat = (us_intel or {}).get("ratios") or {}
    yf = yahoo_fund or {}
    pe_vs_ind = tt_rat.get("pe_vs_industry_pct") if tt_rat.get("pe_vs_industry_pct") is not None else us_rat.get("pe_vs_industry_pct")
    ind_pe_val = tt_rat.get("industry_pe") if tt_rat.get("industry_pe") is not None else us_rat.get("industry_pe")
    val_src_label = "Tickertape" if tt_rat.get("pe_vs_industry_pct") is not None else "US Sector Median"
    if pe_vs_ind is not None:
        if pe_vs_ind <= -15.0:
            val_score += 5.0
            catalysts.append(f"{val_src_label} P/E is {abs(pe_vs_ind):.1f}% below peer median ({ind_pe_val})")
        elif pe_vs_ind <= 0.0:
            val_score += 2.5
        elif pe_vs_ind >= 40.0:
            val_score -= 4.5
            risks.append(f"{val_src_label} P/E is {pe_vs_ind:.1f}% above peer median ({ind_pe_val})")

    upside = yf.get("analyst_upside_pct")
    if upside is not None:
        if upside >= 20.0:
            val_score += 5.0
            catalysts.append(f"Analyst mean target implies +{upside:.1f}% upside")
        elif upside >= 8.0:
            val_score += 2.5
        elif upside <= -8.0:
            val_score -= 4.0
            risks.append(f"Trading {abs(upside):.1f}% above mean analyst target")

    fwd_pe = yf.get("forward_pe")
    ttm_pe = yf.get("trailing_pe") or tt_rat.get("ttm_pe")
    if fwd_pe and ttm_pe and ttm_pe > 0 and 0 < fwd_pe < ttm_pe * 0.85 and fwd_pe <= 32.0:
        val_score += 2.5
        catalysts.append(f"Forward P/E compression ({ttm_pe} -> {fwd_pe})")
    elif ttm_pe and ttm_pe > 55.0:
        val_score -= 2.5
        risks.append(f"Elevated trailing P/E ({ttm_pe})")
    val_score = round(_clamp(val_score, 0.0, 20.0), 1)

    # --- Pillar 4: Institutional Flow & Market Mood (0..20) ---
    flow_score = 10.0
    hq = (tickertape or {}).get("holdings_qoq") or {}
    us_own = (us_intel or {}).get("ownership") or {}
    fii_d = hq.get("fii_delta")
    dii_d = hq.get("dii_delta")
    prom_d = hq.get("promoter_delta")
    pledged = hq.get("pledged_pct")
    if fii_d is not None:
        if fii_d > 0.15:
            flow_score += 3.0
            catalysts.append(f"FII stake increased +{fii_d:.2f}% QoQ")
        elif fii_d < -0.35:
            flow_score -= 2.5
            risks.append(f"FII stake trimmed {fii_d:.2f}% QoQ")
    if dii_d is not None:
        if dii_d > 0.15:
            flow_score += 3.0
            catalysts.append(f"DII stake increased +{dii_d:.2f}% QoQ")
        elif dii_d < -0.35:
            flow_score -= 2.0
    if prom_d is not None and prom_d > 0.05:
        flow_score += 1.5
        catalysts.append(f"Promoter holding up +{prom_d:.2f}% QoQ")
    if pledged is not None and pledged > 15.0:
        flow_score -= 4.0
        risks.append(f"High promoter pledge ({pledged:.1f}%)")

    # US institutional / insider / short-float flow signals
    inst_pct = us_own.get("institutions_pct")
    short_pct = us_own.get("short_float_pct")
    if inst_pct is not None and inst_pct >= 65.0:
        flow_score += 2.0
        catalysts.append(f"Strong US institutional backing ({inst_pct:.1f}%)")
    if short_pct is not None and short_pct >= 12.0:
        flow_score -= 2.0
        risks.append(f"Elevated short interest ({short_pct:.1f}% of float)")

    is_in = symbol.upper().endswith((".NS", ".BO"))
    mmi_val = (mmi or {}).get("value") if is_in else None
    fg_val = (fear_greed or {}).get("value") if not is_in else None
    if mmi_val is not None:
        if mmi_val < 35.0:
            flow_score += 2.0
            catalysts.append(f"Tickertape MMI contrarian Fear zone ({mmi_val:.1f})")
        elif mmi_val > 72.0:
            flow_score -= 2.0
            risks.append(f"Tickertape MMI Extreme Greed ({mmi_val:.1f}) — pullback risk")
    elif fg_val is not None:
        if float(fg_val) < 30.0:
            flow_score += 2.0
            catalysts.append(f"US Fear & Greed contrarian zone ({fg_val}/100)")
        elif float(fg_val) > 75.0:
            flow_score -= 2.0
            risks.append(f"US Fear & Greed Extreme Greed ({fg_val}/100) — pullback risk")
    flow_score = round(_clamp(flow_score, 0.0, 20.0), 1)

    # --- Pillar 5: Fundamental Quality & Smoke Risk (0..15) ---
    qual_score = 7.5
    f_score = (fiscal or {}).get("fiscal_score")
    if f_score is not None:
        qual_score = _clamp((float(f_score) / 100.0) * 13.0, 1.0, 13.0)
    else:
        roe = yf.get("roe_pct") or tt_rat.get("roe_pct")
        if roe is not None:
            qual_score += 3.0 if roe >= 18.0 else (1.5 if roe >= 12.0 else (-2.0 if roe < 5.0 else 0.0))
        dte = yf.get("debt_to_equity")
        if dte is not None and dte > 150.0:
            qual_score -= 2.0
            risks.append(f"Elevated Debt/Equity ({dte:.1f})")

    smoke = pred.get("smoke_alert") or {}
    crash_smoke = float(smoke.get("crash_smoke_pct") or 0.0)
    if crash_smoke >= 50.0:
        qual_score -= 3.5
        risks.append(f"Smoke Detector warning: {crash_smoke:.0f}% downside risk")
    elif float(smoke.get("surge_smoke_pct") or 0.0) >= 50.0:
        qual_score += 2.0
    qual_score = round(_clamp(qual_score, 0.0, 15.0), 1)

    total = round(tech_score + ai_score + val_score + flow_score + qual_score, 1)
    if total >= 74.0:
        verdict = "STRONG CONVICTION BULLISH"
        tone = "BULLISH"
    elif total >= 61.0:
        verdict = "CONSTRUCTIVE BUY"
        tone = "BULLISH"
    elif total >= 46.0:
        verdict = "BALANCED WATCH"
        tone = "NEUTRAL"
    elif total >= 34.0:
        verdict = "CAUTIOUS / TRIM"
        tone = "BEARISH"
    else:
        verdict = "BEARISH / AVOID"
        tone = "BEARISH"

    # --- Suggested One-Click Alerts from Live Levels ---
    suggested_alerts: List[Dict[str, Any]] = []
    if price > 0:
        sr = snap.get("sr_zones") or {}
        sup = sr.get("support", [{}])[0] if sr.get("support") else {}
        res = sr.get("resistance", [{}])[0] if sr.get("resistance") else {}
        if res.get("high") and float(res["high"]) > price:
            suggested_alerts.append({
                "label": "Breakout Above Resistance",
                "condition": "ABOVE",
                "target_price": round(float(res["high"]), 2),
                "note": "Analyzer: Resistance breakout trigger",
            })
        if sup.get("low") and float(sup["low"]) < price:
            suggested_alerts.append({
                "label": "Dip Buy at Support",
                "condition": "BELOW",
                "target_price": round(float(sup["low"]), 2),
                "note": "Analyzer: Key support zone retest",
            })
        if bp.get("stop_loss"):
            suggested_alerts.append({
                "label": "Stop-Loss Guard",
                "condition": "BELOW" if bp.get("direction") == "LONG" else "ABOVE",
                "target_price": round(float(bp["stop_loss"]), 2),
                "note": f"Analyzer: Blueprint SL ({bp.get('action')})",
            })
        if bp.get("target_1"):
            suggested_alerts.append({
                "label": "Target 1 Hit",
                "condition": "ABOVE" if bp.get("direction") == "LONG" else "BELOW",
                "target_price": round(float(bp["target_1"]), 2),
                "note": "Analyzer: Blueprint Target 1 (1:1.5)",
            })
        if pred.get("predicted_close") and abs(move_pct) >= 0.35:
            suggested_alerts.append({
                "label": "AI Predicted Close",
                "condition": "ABOVE" if move_pct > 0 else "BELOW",
                "target_price": round(float(pred["predicted_close"]), 2),
                "note": f"AI Close Projection ({move_pct:+.2f}%)",
            })

    return {
        "symbol": symbol,
        "name": stock_data.get("name") or symbol,
        "currency": curr,
        "price": round(price, 2),
        "composite_score": total,
        "verdict": verdict,
        "tone": tone,
        "pillars": [
            {"name": "Technicals & TV Matrix", "score": tech_score, "max": 25.0},
            {"name": "AI Movement & Calibration", "score": ai_score, "max": 20.0},
            {"name": "Valuation & Peer P/E", "score": val_score, "max": 20.0},
            {"name": "Institutional Flow & MMI", "score": flow_score, "max": 20.0},
            {"name": "Quality & Smoke Risk", "score": qual_score, "max": 15.0},
        ],
        "catalysts": catalysts[:6],
        "risks": risks[:6],
        "cross_source_summary": {
            "tradingview_ta": tv_rating,
            "ai_bias": pred.get("bias") or "NEUTRAL",
            "ai_move_pct": round(move_pct, 2),
            "ai_beats_baseline": beats_base,
            "tickertape_pe_vs_ind_pct": pe_vs_ind,
            "tickertape_mmi": mmi_val,
            "fiscal_score": f_score,
            "analyst_upside_pct": upside,
            "screener_available": bool((screener_in or {}).get("available")),
        },
        "suggested_alerts": suggested_alerts[:5],
        "disclaimer": "Analytical synthesis from live public feeds; not SEBI-registered investment advice.",
    }

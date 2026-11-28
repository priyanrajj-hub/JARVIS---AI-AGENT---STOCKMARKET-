"""
Multi-Strategy Algo Engine:
  1. jarvis_youtube (DEFAULT): Exact Video 25YYLfgI0Kk Top-Down Heavyweight Logic
  2. jane_street_quant: Order-Flow Imbalance (OFI), VWAP Z-Score & Variance Ratio Stat-Arb
  3. blackrock_aladdin: Macro Risk-Parity, VIX/Cross-Asset Regime & 95% Historical VaR
  4. jpmorgan_momentum: Institutional VWAP Benchmark, Block Volume Z-Score & ADX Trend
  5. ml_ensemble: Walk-Forward HistGradientBoosting + Ridge & Monte Carlo Cone
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from .predictor import generate_trade_blueprint

STRATEGY_CATALOG = [
    {
        "id": "jarvis_youtube",
        "name": "J.A.R.V.I.S. Core (YouTube Top-Down)",
        "badge": "DEFAULT",
        "short": "J.A.R.V.I.S. Core",
        "description": "Video 25YYLfgI0Kk logic: Nifty Heavyweight Tug-of-War, 0.4%/1.5% thresholds, Sideways Conflict & S/R Zones.",
    },
    {
        "id": "jane_street_quant",
        "name": "Jane Street Quant (OFI & Stat-Arb)",
        "badge": "QUANT",
        "short": "Jane Street",
        "description": "Order-Flow Imbalance (OFI), VWAP Z-Score mean reversion, Variance Ratio & liquidity sweep signals.",
    },
    {
        "id": "blackrock_aladdin",
        "name": "BlackRock Aladdin (Risk-Parity & VaR)",
        "badge": "RISK",
        "short": "BlackRock",
        "description": "Cross-asset macro regime (VIX, Breadth, Gold, BTC), 95% Historical VaR, Sharpe & inverse-vol sizing.",
    },
    {
        "id": "jpmorgan_momentum",
        "name": "J.P. Morgan Institutional Flow",
        "badge": "INST",
        "short": "J.P. Morgan",
        "description": "VWAP institutional benchmark, block volume Z-score spikes, EMA 9/21/50 & ADX trend momentum.",
    },
    {
        "id": "ml_ensemble",
        "name": "AI Walk-Forward ML & Monte Carlo",
        "badge": "AI ML",
        "short": "AI ML",
        "description": "Pure out-of-sample HistGradientBoosting + Ridge forecast & 400-path Monte Carlo volatility cone.",
    },
]


def _make_levels(price: float, atr: float, direction: str, snapshot: Dict[str, Any], sl_mult: float = 1.5, rr1: float = 1.5, rr2: float = 2.5) -> Dict[str, Any]:
    atr_safe = max(atr, price * 0.003)
    if direction == "LONG":
        raw_sl = max(snapshot["swing_low"] - 0.2 * atr_safe, price - sl_mult * atr_safe)
        risk = max(price - raw_sl, 0.65 * atr_safe)
        sl = round(price - risk, 2)
        t1 = round(price + rr1 * risk, 2)
        t2 = round(price + rr2 * risk, 2)
    else:
        raw_sl = min(snapshot["swing_high"] + 0.2 * atr_safe, price + sl_mult * atr_safe)
        risk = max(raw_sl - price, 0.65 * atr_safe)
        sl = round(price + risk, 2)
        t1 = round(price - rr1 * risk, 2)
        t2 = round(price - rr2 * risk, 2)

    rr = round(abs(t2 - price) / max(abs(price - sl), 1e-6), 2)
    sl_pct = round(abs(price - sl) / max(price, 1e-6) * 100.0, 2)
    return {"stop_loss": sl, "target_1": t1, "target_2": t2, "risk_reward": rr, "sl_pct": sl_pct}


def _verdict_from_scores(bull_pts: float, bear_pts: float) -> tuple[str, str, float]:
    net = bull_pts - bear_pts
    conviction = round(min(96.0, max(bull_pts, bear_pts)), 1)
    if net >= 30 and conviction >= 66:
        return "STRONG BUY", "LONG", conviction
    if net >= 12 and conviction >= 50:
        return "BUY", "LONG", conviction
    if net <= -30 and conviction >= 66:
        return "STRONG SELL", "SHORT", conviction
    if net <= -12 and conviction >= 50:
        return "SELL", "SHORT", conviction
    return "WAIT", ("LONG" if bull_pts >= bear_pts else "SHORT"), conviction


def compute_all_strategies(
    df: pd.DataFrame,
    snapshot: Dict[str, Any],
    ml_pred: Dict[str, Any],
    quotes: Dict[str, Dict[str, Any]],
    nifty_pct: float = 0.0,
    sector_pct: float = 0.0,
    sector_rank: Optional[int] = None,
    is_sideways_conflict: bool = False,
    is_top3_heavyweight: bool = False,
) -> Dict[str, Any]:
    """Compute primary J.A.R.V.I.S. YouTube blueprint + all 4 institutional/quant strategy options."""
    price = float(snapshot["price"])
    vwap = float(snapshot["vwap"])
    atr = float(snapshot["atr14"])
    rsi = float(snapshot["rsi14"])
    rvol = float(snapshot["rvol"])
    adx = float(snapshot["adx14"])

    # 1. DEFAULT: J.A.R.V.I.S. Core Logic (YouTube Video 25YYLfgI0Kk)
    jarvis_bp = generate_trade_blueprint(
        snapshot=snapshot,
        ml_pred=ml_pred,
        nifty_pct=nifty_pct,
        sector_pct=sector_pct,
        sector_rank=sector_rank,
        is_sideways_conflict=is_sideways_conflict,
        is_top3_heavyweight=is_top3_heavyweight,
    )
    jarvis_bp["strategy_id"] = "jarvis_youtube"
    jarvis_bp["strategy_name"] = "J.A.R.V.I.S. Core (YouTube Top-Down)"

    # Shared quant math arrays from real OHLCV
    close = df["close"].to_numpy(dtype=float)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    vol = df["volume"].to_numpy(dtype=float)
    log_rets = np.diff(np.log(np.maximum(close, 1e-6))) if len(close) > 2 else np.array([0.0])

    # 2. Jane Street Quant: Order-Flow Imbalance (OFI), VWAP Z-Score, Variance Ratio
    rng = np.maximum(high - low, 1e-6)
    bar_pressure = ((close - low) - (high - close)) / rng
    ofi_series = bar_pressure * vol
    ofi_norm = float(np.sum(ofi_series[-12:]) / max(np.sum(vol[-12:]), 1.0))

    vwap_std = float(np.std(close[-24:] - df["vwap"].tail(24).to_numpy(dtype=float))) or max(atr * 0.5, 1e-3)
    vwap_z = float((price - vwap) / max(vwap_std, 1e-6))

    # Variance Ratio VR(4): < 1.0 indicates mean reversion, > 1.0 trending
    vr = 1.0
    if len(log_rets) >= 20:
        v1 = float(np.var(log_rets[-40:]))
        r4 = np.log(close[4:] / np.maximum(close[:-4], 1e-6))
        v4 = float(np.var(r4[-36:])) if len(r4) >= 8 else v1 * 4.0
        if v1 > 1e-12:
            vr = v4 / (4.0 * v1)

    js_bull = 30.0
    js_bear = 30.0
    js_factors: List[Dict[str, str]] = []
    if ofi_norm >= 0.15:
        js_bull += 26
        js_factors.append({"factor": "Order-Flow Imbalance (OFI)", "status": "BULLISH", "detail": f"Net buying pressure {ofi_norm:+.2f} over 12 bars"})
    elif ofi_norm <= -0.15:
        js_bear += 26
        js_factors.append({"factor": "Order-Flow Imbalance (OFI)", "status": "BEARISH", "detail": f"Net selling pressure {ofi_norm:+.2f} over 12 bars"})
    else:
        js_factors.append({"factor": "Order-Flow Imbalance (OFI)", "status": "NEUTRAL", "detail": f"Balanced microstructure flow ({ofi_norm:+.2f})"})

    # Mean reversion when VR < 1.0 and Z stretched, or momentum when VR >= 1.05
    if vr < 0.95 and vwap_z <= -1.4:
        js_bull += 24
        js_factors.append({"factor": "Stat-Arb VWAP Z-Score", "status": "BULLISH", "detail": f"Oversold Z={vwap_z:+.2f} in mean-reverting regime (VR={vr:.2f})"})
    elif vr < 0.95 and vwap_z >= 1.4:
        js_bear += 24
        js_factors.append({"factor": "Stat-Arb VWAP Z-Score", "status": "BEARISH", "detail": f"Overbought Z={vwap_z:+.2f} in mean-reverting regime (VR={vr:.2f})"})
    elif vr >= 1.05 and price > vwap:
        js_bull += 18
        js_factors.append({"factor": "Variance Ratio Regime", "status": "BULLISH", "detail": f"Trending flow (VR={vr:.2f}) above VWAP (Z={vwap_z:+.2f})"})
    elif vr >= 1.05 and price < vwap:
        js_bear += 18
        js_factors.append({"factor": "Variance Ratio Regime", "status": "BEARISH", "detail": f"Trending sell flow (VR={vr:.2f}) below VWAP (Z={vwap_z:+.2f})"})
    else:
        js_factors.append({"factor": "Stat-Arb VWAP Z-Score", "status": "NEUTRAL", "detail": f"Z={vwap_z:+.2f}, Variance Ratio={vr:.2f}"})

    if ml_pred["bias"] == "BULLISH":
        js_bull += 14
    elif ml_pred["bias"] == "BEARISH":
        js_bear += 14
    js_factors.append({"factor": "Quant Micro-Drift", "status": ml_pred["bias"], "detail": f"Expected {ml_pred['expected_move_pct']:+.2f}% (OFI + ML blend)"})

    js_act, js_dir, js_conv = _verdict_from_scores(js_bull, js_bear)
    js_lv = _make_levels(price, atr, js_dir, snapshot, sl_mult=1.25, rr1=1.4, rr2=2.2)
    jane_street_bp = {
        "strategy_id": "jane_street_quant",
        "strategy_name": "Jane Street Quant (OFI & Stat-Arb)",
        "action": js_act,
        "direction": js_dir,
        "conviction": js_conv,
        "bull_score": round(js_bull, 1),
        "bear_score": round(js_bear, 1),
        "regime": "MEAN-REVERTING" if vr < 0.95 else "MOMENTUM-FLOW",
        "entry": round(price, 2),
        **js_lv,
        "trailing_rule": f"Market-maker tight stop; scale 50% at T1 ({js_lv['target_1']}).",
        "factors": js_factors,
        "quant_metrics": {"ofi": round(ofi_norm, 3), "vwap_z": round(vwap_z, 2), "variance_ratio": round(vr, 2)},
    }

    # 3. BlackRock Aladdin: Macro Risk-Parity, VIX, Cross-Asset & 95% Historical VaR
    vix = float(quotes.get("^INDIAVIX", {}).get("price", 15.0))
    gold_pct = float(quotes.get("GC=F", {}).get("pct_change", 0.0))
    nvda_pct = float(quotes.get("NVDA", {}).get("pct_change", 0.0))
    btc_pct = float(quotes.get("BTC-USD", {}).get("pct_change", 0.0))

    hist_var_95 = float(np.percentile(log_rets, 5) * 100.0) if len(log_rets) >= 10 else -0.8
    bar_vol_pct = float(np.std(log_rets) * 100.0) if len(log_rets) >= 5 else 0.4
    mean_ret = float(np.mean(log_rets)) if len(log_rets) >= 5 else 0.0
    sharpe_proxy = float((mean_ret / max(np.std(log_rets), 1e-6)) * np.sqrt(75)) if len(log_rets) >= 10 else 0.0

    # Macro risk-on vs risk-off score
    macro_risk_on = (1 if nifty_pct > 0 else -1) + (1 if nvda_pct > 0 else -1) + (1 if btc_pct > 0 else -1) - (1 if gold_pct > 0.6 else 0)
    vol_regime = "HIGH VOL (REDUCE SIZE)" if vix >= 18.5 else ("CALM VOL (FULL RISK)" if vix <= 14.0 else "MODERATE VOL")
    risk_parity_scale = round(min(1.25, max(0.4, 15.0 / max(vix, 8.0))), 2)

    br_bull = 28.0
    br_bear = 28.0
    br_factors: List[Dict[str, str]] = [
        {"factor": "Aladdin Macro Regime", "status": "BULLISH" if macro_risk_on >= 1 else ("BEARISH" if macro_risk_on <= -1 else "NEUTRAL"), "detail": f"VIX {vix:.2f} ({vol_regime}) | Nifty {nifty_pct:+.2f}% | Gold {gold_pct:+.2f}%"},
        {"factor": "95% Value-at-Risk (VaR)", "status": "NEUTRAL", "detail": f"Bar VaR(95%): {hist_var_95:.2f}% | Risk-Parity Size Factor: {risk_parity_scale}x"},
        {"factor": "Sharpe & Trend Alignment", "status": "BULLISH" if sharpe_proxy > 0.4 and snapshot["ema9"] > snapshot["ema21"] else ("BEARISH" if sharpe_proxy < -0.4 and snapshot["ema9"] < snapshot["ema21"] else "NEUTRAL"), "detail": f"Intraday Sharpe Proxy: {sharpe_proxy:+.2f} | Sector Rank #{sector_rank or '-'}/15"},
    ]
    if macro_risk_on >= 1 and sector_pct > 0:
        br_bull += 34
    elif macro_risk_on <= -1 and sector_pct < 0:
        br_bear += 34
    if sharpe_proxy > 0.3:
        br_bull += 20
    elif sharpe_proxy < -0.3:
        br_bear += 20

    br_act, br_dir, br_conv = _verdict_from_scores(br_bull, br_bear)
    br_lv = _make_levels(price, atr, br_dir, snapshot, sl_mult=1.8, rr1=1.6, rr2=2.8)
    blackrock_bp = {
        "strategy_id": "blackrock_aladdin",
        "strategy_name": "BlackRock Aladdin (Risk-Parity & VaR)",
        "action": br_act,
        "direction": br_dir,
        "conviction": br_conv,
        "bull_score": round(br_bull, 1),
        "bear_score": round(br_bear, 1),
        "regime": vol_regime,
        "entry": round(price, 2),
        **br_lv,
        "trailing_rule": f"Risk-parity scale {risk_parity_scale}x normal lot size based on India VIX ({vix:.2f}).",
        "factors": br_factors,
        "quant_metrics": {"var_95_pct": round(hist_var_95, 3), "sharpe_proxy": round(sharpe_proxy, 2), "risk_parity_scale": risk_parity_scale},
    }

    # 4. J.P. Morgan Institutional Flow: VWAP Benchmark + Block Volume Z-Score + ADX
    vol_mean = float(np.mean(vol[-25:])) if len(vol) >= 5 else float(vol[-1])
    vol_std = float(np.std(vol[-25:])) if len(vol) >= 5 else 1.0
    block_vol_z = float((vol[-1] - vol_mean) / max(vol_std, 1.0))

    jpm_bull = 28.0
    jpm_bear = 28.0
    jpm_factors: List[Dict[str, str]] = []
    if price > vwap and snapshot["ema9"] > snapshot["ema21"] and snapshot["ema21"] > snapshot["ema50"]:
        jpm_bull += 28
        jpm_factors.append({"factor": "Institutional VWAP & Stack", "status": "BULLISH", "detail": f"Price > VWAP ({vwap}) & EMA9 > EMA21 > EMA50"})
    elif price < vwap and snapshot["ema9"] < snapshot["ema21"] and snapshot["ema21"] < snapshot["ema50"]:
        jpm_bear += 28
        jpm_factors.append({"factor": "Institutional VWAP & Stack", "status": "BEARISH", "detail": f"Price < VWAP ({vwap}) & EMA9 < EMA21 < EMA50"})
    else:
        if price >= vwap:
            jpm_bull += 12
        else:
            jpm_bear += 12
        jpm_factors.append({"factor": "Institutional VWAP & Stack", "status": "BULLISH" if price >= vwap else "BEARISH", "detail": f"VWAP {vwap}, EMA21 {snapshot['ema21']}"})

    if adx >= 23 and rvol >= 1.15:
        if snapshot["supertrend_bias"] == "BULLISH":
            jpm_bull += 24
        else:
            jpm_bear += 24
        jpm_factors.append({"factor": "ADX & Block Flow", "status": snapshot["supertrend_bias"], "detail": f"ADX {adx:.1f} strong trend | RVOL {rvol:.2f}x | Block Vol Z={block_vol_z:+.2f}"})
    else:
        jpm_factors.append({"factor": "ADX & Block Flow", "status": "NEUTRAL", "detail": f"ADX {adx:.1f} | RVOL {rvol:.2f}x | Block Vol Z={block_vol_z:+.2f}"})

    jpm_factors.append({"factor": "RSI Momentum Window", "status": "BULLISH" if 52 <= rsi <= 72 else ("BEARISH" if 28 <= rsi <= 48 else "NEUTRAL"), "detail": f"RSI(14) at {rsi:.1f}"})
    jpm_act, jpm_dir, jpm_conv = _verdict_from_scores(jpm_bull, jpm_bear)
    jpm_lv = _make_levels(price, atr, jpm_dir, snapshot, sl_mult=1.5, rr1=1.5, rr2=2.5)
    jpmorgan_bp = {
        "strategy_id": "jpmorgan_momentum",
        "strategy_name": "J.P. Morgan Institutional Flow",
        "action": jpm_act,
        "direction": jpm_dir,
        "conviction": jpm_conv,
        "bull_score": round(jpm_bull, 1),
        "bear_score": round(jpm_bear, 1),
        "regime": "INSTITUTIONAL TREND" if adx >= 23 else "CONSOLIDATION",
        "entry": round(price, 2),
        **jpm_lv,
        "trailing_rule": f"Follow VWAP ({vwap}) institutional trail once T1 ({jpm_lv['target_1']}) clears.",
        "factors": jpm_factors,
        "quant_metrics": {"block_vol_z": round(block_vol_z, 2), "adx14": round(adx, 1), "rvol": rvol},
    }

    # 5. Pure Walk-Forward AI ML + Monte Carlo Engine
    exp_move = float(ml_pred["expected_move_pct"])
    wf_acc = float(ml_pred["walk_forward_accuracy_pct"])
    ml_bull = 35.0 + (max(0.0, exp_move) * 35.0) + (max(0.0, wf_acc - 50.0) * 1.1 if exp_move > 0 else 0.0)
    ml_bear = 35.0 + (max(0.0, -exp_move) * 35.0) + (max(0.0, wf_acc - 50.0) * 1.1 if exp_move < 0 else 0.0)
    ml_act, ml_dir, ml_conv = _verdict_from_scores(ml_bull, ml_bear)
    ml_lv = _make_levels(price, atr, ml_dir, snapshot, sl_mult=1.5, rr1=1.5, rr2=2.5)
    ml_bp = {
        "strategy_id": "ml_ensemble",
        "strategy_name": "AI Walk-Forward ML & Monte Carlo",
        "action": ml_act,
        "direction": ml_dir,
        "conviction": ml_conv,
        "bull_score": round(min(95.0, ml_bull), 1),
        "bear_score": round(min(95.0, ml_bear), 1),
        "regime": f"WF ACC {wf_acc}%",
        "entry": round(price, 2),
        **ml_lv,
        "trailing_rule": f"Monte Carlo median target {ml_pred['horizons'][-1]['price']} ({ml_pred['horizons'][-1]['pct']:+.2f}%).",
        "factors": [
            {"factor": "Walk-Forward Validation", "status": ml_pred["bias"], "detail": f"Out-of-sample directional accuracy {wf_acc}% (MAE {ml_pred['walk_forward_mae_pct']}%)"},
            {"factor": "Monte Carlo P50 Target", "status": ml_pred["bias"], "detail": f"+60m Median {ml_pred['horizons'][-1]['price']} (Range {ml_pred['horizons'][-1]['low']}–{ml_pred['horizons'][-1]['high']})"},
        ],
        "quant_metrics": {"wf_accuracy": wf_acc, "expected_move_pct": exp_move, "mae_pct": ml_pred["walk_forward_mae_pct"]},
    }

    return {
        "default_strategy": "jarvis_youtube",
        "catalog": STRATEGY_CATALOG,
        "strategies": {
            "jarvis_youtube": jarvis_bp,
            "jane_street_quant": jane_street_bp,
            "blackrock_aladdin": blackrock_bp,
            "jpmorgan_momentum": jpmorgan_bp,
            "ml_ensemble": ml_bp,
        },
    }

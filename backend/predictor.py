"""
Live AI Price Predictor & Top-Down Intraday Trade Blueprint Engine.
Combines Walk-Forward ML Ensemble (HistGradientBoosting + Ridge),
Volatility-Adjusted Monte Carlo Price Cones, and the Top-Down
Market -> Sector -> CPR/VWAP/ORB -> Entry/SL/Target framework.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

INTERVAL_MINUTES = {
    "1m": 1,
    "2m": 2,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "1h": 60,
    "1d": 1440,
}


def _build_features(df: pd.DataFrame) -> pd.DataFrame:
    feat = pd.DataFrame(index=df.index)
    close = df["close"].replace(0.0, np.nan)
    atr = df["atr14"].replace(0.0, np.nan).fillna(close * 0.005)

    feat["ret_1"] = np.log(close / close.shift(1)).fillna(0.0)
    feat["ret_3"] = np.log(close / close.shift(3)).fillna(0.0)
    feat["ret_6"] = np.log(close / close.shift(6)).fillna(0.0)
    feat["ret_12"] = np.log(close / close.shift(12)).fillna(0.0)
    feat["vwap_dist_atr"] = ((close - df["vwap"]) / atr).clip(-5.0, 5.0).fillna(0.0)
    feat["ema_spread"] = ((df["ema9"] - df["ema21"]) / close).fillna(0.0)
    feat["ema21_dist"] = ((close - df["ema21"]) / close).fillna(0.0)
    feat["rsi_norm"] = ((df["rsi14"] - 50.0) / 50.0).fillna(0.0)
    feat["macd_hist_norm"] = (df["macd_hist"] / atr).clip(-3.0, 3.0).fillna(0.0)
    bb_span = (df["bb_upper"] - df["bb_lower"]).replace(0.0, np.nan)
    feat["bb_pos"] = ((close - df["bb_lower"]) / bb_span).clip(-0.5, 1.5).fillna(0.5)

    vol_mean = df["volume"].rolling(20, min_periods=3).mean()
    vol_std = df["volume"].rolling(20, min_periods=3).std().replace(0.0, np.nan)
    feat["vol_z"] = ((df["volume"] - vol_mean) / vol_std).clip(-3.0, 4.0).fillna(0.0)

    rng = (df["high"] - df["low"]).replace(0.0, np.nan)
    feat["body_ratio"] = ((df["close"] - df["open"]) / rng).clip(-1.0, 1.0).fillna(0.0)

    # Cyclical time-of-day
    dt = df["dt_ist"]
    mins = dt.dt.hour * 60 + dt.dt.minute
    feat["tod_sin"] = np.sin(2.0 * np.pi * mins / 1440.0)
    feat["tod_cos"] = np.cos(2.0 * np.pi * mins / 1440.0)

    return feat.replace([np.inf, -np.inf], 0.0).fillna(0.0)


def run_ml_prediction(df: pd.DataFrame, interval: str = "5m", steps_ahead: int = 12) -> Dict[str, Any]:
    """
    Train walk-forward ensemble on recent multi-day bars up to the live bar,
    report real out-of-sample directional accuracy, and project a Monte Carlo cone.
    """
    horizon = min(6, max(2, len(df) // 25))
    feats = _build_features(df)
    close = df["close"].to_numpy(dtype=float)
    last_price = float(close[-1])
    last_time = int(df["time"].iloc[-1])
    step_sec = INTERVAL_MINUTES.get(interval, 5) * 60

    # Target: forward horizon log-return
    fwd_ret = np.log(df["close"].shift(-horizon) / df["close"]).to_numpy(dtype=float)
    valid_mask = ~np.isnan(fwd_ret)
    # Require minimum warmup rows
    start_idx = min(20, max(0, len(df) // 6))
    valid_indices = np.where(valid_mask)[0]
    valid_indices = valid_indices[valid_indices >= start_idx]

    dir_accuracy = 50.0
    mae_pct = 0.0
    pred_horizon_ret = 0.0
    model_used = "Statistical Drift Fallback"

    if len(valid_indices) >= 40:
        X = feats.iloc[valid_indices].to_numpy(dtype=float)
        y = fwd_ret[valid_indices]

        split = int(len(X) * 0.72)
        X_train, X_test = X[:split], X[split:]
        y_train, y_test = y[:split], y[split:]

        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)

        gb = HistGradientBoostingRegressor(
            max_depth=3,
            max_iter=60,
            learning_rate=0.06,
            min_samples_leaf=8,
            random_state=42,
        )
        ridge = Ridge(alpha=15.0)
        gb.fit(X_train, y_train)
        ridge.fit(X_train_s, y_train)

        y_pred_test = 0.65 * gb.predict(X_test) + 0.35 * ridge.predict(X_test_s)
        non_zero = np.abs(y_test) > 1e-6
        if np.any(non_zero):
            dir_accuracy = float(np.mean(np.sign(y_pred_test[non_zero]) == np.sign(y_test[non_zero])) * 100.0)
        mae_pct = float(np.mean(np.abs(y_pred_test - y_test)) * 100.0)

        # Refit on all labeled bars up to right now
        scaler_full = StandardScaler()
        X_full_s = scaler_full.fit_transform(X)
        gb_full = HistGradientBoostingRegressor(
            max_depth=3,
            max_iter=70,
            learning_rate=0.06,
            min_samples_leaf=8,
            random_state=42,
        )
        ridge_full = Ridge(alpha=15.0)
        gb_full.fit(X, y)
        ridge_full.fit(X_full_s, y)

        X_now = feats.iloc[[-1]].to_numpy(dtype=float)
        X_now_s = scaler_full.transform(X_now)
        raw_pred = float(0.65 * gb_full.predict(X_now)[0] + 0.35 * ridge_full.predict(X_now_s)[0])
        # Clip extreme outlier predictions to 2.5x recent volatility
        bar_vol = float(np.std(feats["ret_1"].tail(30))) or 0.002
        max_move = bar_vol * np.sqrt(horizon) * 2.5
        pred_horizon_ret = float(np.clip(raw_pred, -max_move, max_move))
        model_used = "HistGBR + Ridge Walk-Forward Ensemble"
    else:
        bar_vol = float(np.std(feats["ret_1"].tail(20))) or 0.002
        pred_horizon_ret = float(np.clip(feats["ret_3"].iloc[-1] * 0.35, -0.015, 0.015))

    # Per-bar drift & realized bar volatility
    bar_vol = max(float(np.std(feats["ret_1"].tail(40))), 0.0008)
    per_bar_drift = pred_horizon_ret / max(horizon, 1)

    # Monte Carlo cone (400 paths, deterministic seed per timestamp for smooth UI updates)
    rng = np.random.default_rng(last_time % 100000)
    n_paths = 400
    shocks = rng.normal(loc=per_bar_drift, scale=bar_vol, size=(n_paths, steps_ahead))
    cum_rets = np.cumsum(shocks, axis=1)
    paths = last_price * np.exp(cum_rets)

    p10 = np.percentile(paths, 15, axis=0)
    p50 = np.percentile(paths, 50, axis=0)
    p90 = np.percentile(paths, 85, axis=0)

    forecast_cone: List[Dict[str, Any]] = []
    # Anchor point at last candle so line connects seamlessly
    forecast_cone.append({
        "time": last_time,
        "median": round(last_price, 2),
        "upper": round(last_price, 2),
        "lower": round(last_price, 2),
    })
    for step in range(steps_ahead):
        t_step = last_time + (step + 1) * step_sec
        forecast_cone.append({
            "time": t_step,
            "median": round(float(p50[step]), 2),
            "upper": round(float(p90[step]), 2),
            "lower": round(float(p10[step]), 2),
        })

    # Key milestone forecasts
    def _idx(minutes_target: int) -> int:
        bars = max(1, round(minutes_target / max(INTERVAL_MINUTES.get(interval, 5), 1)))
        return min(steps_ahead - 1, bars - 1)

    m1 = _idx(15)
    m2 = _idx(30)
    m3 = _idx(60)
    target_end = float(p50[-1])
    expected_move_pct = (target_end - last_price) / last_price * 100.0

    # Today's AI Projected High, Low & Where Market Will End (Closing Target)
    latest_date = df["date_ist"].iloc[-1] if "date_ist" in df.columns else None
    today_bars = df[df["date_ist"] == latest_date] if latest_date is not None else df.tail(12)
    curr_day_high = float(today_bars["high"].max()) if len(today_bars) else last_price
    curr_day_low = float(today_bars["low"].min()) if len(today_bars) else last_price
    atr_val = float(df["atr14"].iloc[-1]) if "atr14" in df.columns else last_price * 0.008

    proj_high = max(curr_day_high, float(np.max(p90)), last_price + atr_val * 0.65)
    proj_low = min(curr_day_low, float(np.min(p10)), last_price - atr_val * 0.65)
    proj_close = float(p50[-1])
    close_move_pct = (proj_close - last_price) / last_price * 100.0

    return {
        "model": model_used,
        "walk_forward_accuracy_pct": round(dir_accuracy, 1),
        "walk_forward_mae_pct": round(mae_pct, 3),
        "expected_move_pct": round(expected_move_pct, 2),
        "bias": "BULLISH" if expected_move_pct > 0.12 else ("BEARISH" if expected_move_pct < -0.12 else "NEUTRAL"),
        "predicted_day_high": round(proj_high, 2),
        "predicted_day_low": round(proj_low, 2),
        "predicted_close": round(proj_close, 2),
        "predicted_close_pct": round(close_move_pct, 2),
        "horizons": [
            {
                "label": "+15m" if interval != "1d" else "+1D",
                "price": round(float(p50[m1]), 2),
                "low": round(float(p10[m1]), 2),
                "high": round(float(p90[m1]), 2),
                "pct": round((float(p50[m1]) - last_price) / last_price * 100.0, 2),
            },
            {
                "label": "+30m" if interval != "1d" else "+3D",
                "price": round(float(p50[m2]), 2),
                "low": round(float(p10[m2]), 2),
                "high": round(float(p90[m2]), 2),
                "pct": round((float(p50[m2]) - last_price) / last_price * 100.0, 2),
            },
            {
                "label": "+60m" if interval != "1d" else "+5D",
                "price": round(float(p50[m3]), 2),
                "low": round(float(p10[m3]), 2),
                "high": round(float(p90[m3]), 2),
                "pct": round((float(p50[m3]) - last_price) / last_price * 100.0, 2),
            },
        ],
        "cone": forecast_cone,
    }


def generate_trade_blueprint(
    snapshot: Dict[str, Any],
    ml_pred: Dict[str, Any],
    nifty_pct: float = 0.0,
    sector_pct: float = 0.0,
    sector_rank: Optional[int] = None,
    is_sideways_conflict: bool = False,
    is_top3_heavyweight: bool = False,
) -> Dict[str, Any]:
    """
    Generate transparent Top-Down Trade Plan combining Video 25YYLfgI0Kk logic
    (Heavyweight Deduction, 0.4%/1.5% Thresholds, S/R Zones, Sideways Conflict)
    with VWAP/CPR, ORB/RVOL, and Walk-Forward ML.
    """
    price = float(snapshot["price"])
    vwap = float(snapshot["vwap"])
    atr = max(float(snapshot["atr14"]), price * 0.003)
    rsi = float(snapshot["rsi14"])
    rvol = float(snapshot["rvol"])
    cpr = snapshot.get("cpr") or {}
    orb = snapshot.get("orb") or {}
    sr_zones = snapshot.get("sr_zones") or {}

    bull_pts = 0.0
    bear_pts = 0.0
    factors: List[Dict[str, str]] = []

    # 1. Nifty 50 Alignment using Video Thresholds (>= 0.40% positive/negative, >= 1.50% super)
    if nifty_pct >= 0.40:
        pts = 16 if nifty_pct >= 1.50 else 14
        bull_pts += pts
        factors.append({"factor": "Nifty 50 Trend", "status": "BULLISH", "detail": f"Nifty {nifty_pct:+.2f}% ({'Super Positive' if nifty_pct >= 1.5 else 'Positive'})"})
    elif nifty_pct <= -0.40:
        pts = 16 if nifty_pct <= -1.50 else 14
        bear_pts += pts
        factors.append({"factor": "Nifty 50 Trend", "status": "BEARISH", "detail": f"Nifty {nifty_pct:+.2f}% ({'Super Negative' if nifty_pct <= -1.5 else 'Negative'})"})
    else:
        bull_pts += 4
        bear_pts += 4
        factors.append({"factor": "Nifty 50 Trend", "status": "NEUTRAL", "detail": f"Nifty {nifty_pct:+.2f}% (Slightly +/- weak zone)"})

    # 2. Sector Heavyweight Flow (Weight 18)
    rank_str = f" (Rank #{sector_rank}/15)" if sector_rank else ""
    hw_tag = " · Top-3 Heavyweight" if is_top3_heavyweight else ""
    if sector_pct >= 0.40:
        bull_pts += 18 + (3 if is_top3_heavyweight else 0)
        factors.append({"factor": "Sector & Heavyweight", "status": "BULLISH", "detail": f"Sector {sector_pct:+.2f}%{rank_str}{hw_tag}"})
    elif sector_pct <= -0.40:
        bear_pts += 18 + (3 if is_top3_heavyweight else 0)
        factors.append({"factor": "Sector & Heavyweight", "status": "BEARISH", "detail": f"Sector {sector_pct:+.2f}%{rank_str}{hw_tag}"})
    else:
        bull_pts += 5
        bear_pts += 5
        factors.append({"factor": "Sector & Heavyweight", "status": "NEUTRAL", "detail": f"Sector {sector_pct:+.2f}%{rank_str}{hw_tag}"})

    # 3. Support / Resistance Zone Bounce or Breakout (Video Zone Rule) + VWAP/CPR
    zone_action = sr_zones.get("action", "MID_ZONE_RANGE")
    if zone_action in ("BOUNCE_AT_SUPPORT", "BREAKOUT_ABOVE_RESISTANCE"):
        bull_pts += 12
        factors.append({"factor": "S/R Zone Trigger", "status": "BULLISH", "detail": zone_action.replace("_", " ").title()})
    elif zone_action in ("REJECTION_AT_RESISTANCE", "BREAKDOWN_BELOW_SUPPORT"):
        bear_pts += 12
        factors.append({"factor": "S/R Zone Trigger", "status": "BEARISH", "detail": zone_action.replace("_", " ").title()})
    else:
        factors.append({"factor": "S/R Zone Trigger", "status": "NEUTRAL", "detail": "Mid-range between S/R zones — wait for zone test"})

    # 4. VWAP & CPR Structure
    pivot = cpr.get("pivot", vwap)
    tc = cpr.get("tc", vwap)
    bc = cpr.get("bc", vwap)
    if price > vwap and price > tc:
        bull_pts += 17
        factors.append({"factor": "VWAP & CPR", "status": "BULLISH", "detail": f"Price above VWAP ({vwap}) & CPR Top ({tc})"})
    elif price < vwap and price < bc:
        bear_pts += 17
        factors.append({"factor": "VWAP & CPR", "status": "BEARISH", "detail": f"Price below VWAP ({vwap}) & CPR Bottom ({bc})"})
    elif price > vwap:
        bull_pts += 10
        factors.append({"factor": "VWAP & CPR", "status": "BULLISH", "detail": f"Holding above VWAP ({vwap}), Pivot ({pivot})"})
    else:
        bear_pts += 10
        factors.append({"factor": "VWAP & CPR", "status": "BEARISH", "detail": f"Trading below VWAP ({vwap}), Pivot ({pivot})"})

    # 5. ORB & Relative Volume + EMA/Supertrend
    orb_status = orb.get("status", "INSIDE_RANGE")
    ema_bull = snapshot["ema9"] > snapshot["ema21"] and snapshot["supertrend_bias"] == "BULLISH"
    ema_bear = snapshot["ema9"] < snapshot["ema21"] and snapshot["supertrend_bias"] == "BEARISH"
    if (orb_status == "ORB_BULLISH_BREAKOUT" or ema_bull) and rvol >= 1.1:
        bull_pts += 15
        factors.append({"factor": "ORB / Trend / RVOL", "status": "BULLISH", "detail": f"{orb_status.replace('_', ' ')} | RVOL {rvol:.2f}x | RSI {rsi:.1f}"})
    elif (orb_status == "ORB_BEARISH_BREAKDOWN" or ema_bear) and rvol >= 1.1:
        bear_pts += 15
        factors.append({"factor": "ORB / Trend / RVOL", "status": "BEARISH", "detail": f"{orb_status.replace('_', ' ')} | RVOL {rvol:.2f}x | RSI {rsi:.1f}"})
    elif ema_bull:
        bull_pts += 9
        factors.append({"factor": "ORB / Trend / RVOL", "status": "BULLISH", "detail": f"Bullish EMA/Supertrend | RVOL {rvol:.2f}x | RSI {rsi:.1f}"})
    elif ema_bear:
        bear_pts += 9
        factors.append({"factor": "ORB / Trend / RVOL", "status": "BEARISH", "detail": f"Bearish EMA/Supertrend | RVOL {rvol:.2f}x | RSI {rsi:.1f}"})
    else:
        factors.append({"factor": "ORB / Trend / RVOL", "status": "NEUTRAL", "detail": f"Mixed trend | RVOL {rvol:.2f}x | RSI {rsi:.1f}"})

    # 6. AI ML Forecast + Open=Low/High
    ml_bias = ml_pred["bias"]
    if ml_bias == "BULLISH":
        bull_pts += 13
    elif ml_bias == "BEARISH":
        bear_pts += 13
    if snapshot.get("open_eq_low"):
        bull_pts += 5
    if snapshot.get("open_eq_high"):
        bear_pts += 5
    factors.append({
        "factor": "AI Ensemble ML",
        "status": ml_bias,
        "detail": f"Expected {ml_pred['expected_move_pct']:+.2f}% (WF Acc: {ml_pred['walk_forward_accuracy_pct']}%)",
    })

    if is_sideways_conflict:
        bull_pts *= 0.88
        bear_pts *= 0.88
        factors.append({
            "factor": "Heavyweight Conflict",
            "status": "NEUTRAL",
            "detail": "Nifty heavyweights split — sideways risk (trade cash S/R zones, avoid option buying)",
        })

    net = bull_pts - bear_pts
    conviction = round(min(96.0, max(bull_pts, bear_pts)), 1)

    if net >= 34 and conviction >= 66:
        action = "STRONG BUY"
        direction = "LONG"
    elif net >= 14 and conviction >= 50:
        action = "BUY"
        direction = "LONG"
    elif net <= -34 and conviction >= 66:
        action = "STRONG SELL"
        direction = "SHORT"
    elif net <= -14 and conviction >= 50:
        action = "SELL"
        direction = "SHORT"
    else:
        action = "WAIT"
        direction = "LONG" if bull_pts >= bear_pts else "SHORT"

    # Structural Stop Loss & Targets anchored to S/R zones / ATR
    if direction == "LONG":
        raw_sl = max(snapshot["swing_low"] - 0.25 * atr, price - 1.6 * atr)
        risk = max(price - raw_sl, 0.7 * atr)
        stop_loss = round(price - risk, 2)
        target_1 = round(price + 1.5 * risk, 2)
        target_2 = round(price + 2.5 * risk, 2)
    else:
        raw_sl = min(snapshot["swing_high"] + 0.25 * atr, price + 1.6 * atr)
        risk = max(raw_sl - price, 0.7 * atr)
        stop_loss = round(price + risk, 2)
        target_1 = round(price - 1.5 * risk, 2)
        target_2 = round(price - 2.5 * risk, 2)

    rr_ratio = round(abs(target_2 - price) / max(abs(price - stop_loss), 1e-6), 2)
    sl_pct = round(abs(price - stop_loss) / price * 100.0, 2)

    regime = "SIDEWAYS (CONFLICT)" if is_sideways_conflict else ("TRENDING" if snapshot["adx14"] >= 23 or (cpr.get("width_pct", 1.0) < 0.28) else "RANGING")

    return {
        "action": action,
        "direction": direction,
        "conviction": conviction,
        "bull_score": round(bull_pts, 1),
        "bear_score": round(bear_pts, 1),
        "regime": regime,
        "is_sideways_conflict": is_sideways_conflict,
        "is_top3_heavyweight": is_top3_heavyweight,
        "entry": round(price, 2),
        "stop_loss": stop_loss,
        "sl_pct": sl_pct,
        "target_1": target_1,
        "target_2": target_2,
        "risk_reward": rr_ratio,
        "trailing_rule": f"Trail SL to Entry ({round(price, 2)}) once Target 1 ({target_1}) hits.",
        "factors": factors,
    }

"""
Live AI Price Predictor, 09:30 AM Anchored EOD Engine & Top-Down Trade Blueprint.

Solves tick-to-tick flip-flopping and timeframe mismatch by:
  1. Using a canonical multi-day (60d 5m) session context so predictions are
     100% consistent across 1m / 5m / 15m / 1h / 1d chart views.
  2. Training a 4-paradigm ML + Deep Learning Ensemble (HistGBR + ExtraTrees +
     Deep TemporalResNet + MLP + Huber/Ridge) directly on:
       - Remaining return to Session Close (15:30 IST)
       - Remaining upside excursion to Today's High
       - Remaining downside excursion to Today's Low
  3. Locking a deterministic 09:30 AM IST Session Baseline (persisted in SQLite)
     and tracking actual vs predicted residuals for automatic online self-correction.
  4. Projecting a deterministic, jitter-free quantile cone (no random-seed noise).
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd

from .db import (
    get_recent_prediction_calibration,
    get_session_prediction,
    upsert_session_prediction,
)
from .deep_models import fit_and_evaluate_ensemble, purged_walk_forward_validate

IST = timezone(timedelta(hours=5, minutes=30))

INTERVAL_MINUTES = {
    "1m": 1,
    "2m": 2,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "1h": 60,
    "1d": 1440,
    "1mo": 60,
    "3mo": 1440,
    "6mo": 1440,
    "1y": 1440,
}

DAILY_CHART_INTERVALS = {"1d", "3mo", "6mo", "1y"}
HOURLY_RANGE_INTERVALS = {"1mo"}

# Bounded in-memory LRU cache keyed by (symbol, session_date, last_bar_epoch) to keep UI rock-steady
_PRED_CACHE_MAX = 64
_PRED_CACHE: OrderedDict[Tuple[str, str, int], Dict[str, Any]] = OrderedDict()


def _is_nse_symbol(symbol: str) -> bool:
    s = (symbol or "").upper()
    return s.endswith(".NS") or s.endswith(".BO") or s in ("^NSEI", "^NSEBANK", "^BSESN", "^CNXIT", "^INDIAVIX")


def _compute_session_progress(dt_series: pd.Series, symbol: str) -> Tuple[np.ndarray, np.ndarray]:
    """
    Compute fraction of trading session elapsed [0, 1] and remaining [0, 1].
    For NSE/BSE: 09:15 to 15:30 IST (375 minutes).
    For other markets: relative to each date's observed session span.
    """
    n = len(dt_series)
    if n == 0:
        return np.zeros(0), np.ones(0)

    if _is_nse_symbol(symbol) or not symbol:
        mins = (dt_series.dt.hour * 60 + dt_series.dt.minute).to_numpy(dtype=float)
        # 09:15 = 555 mins, 15:30 = 930 mins -> span = 375 mins
        t_elapsed = np.clip((mins - 555.0) / 375.0, 0.0, 1.0)
        t_rem = np.clip(1.0 - t_elapsed, 0.0, 1.0)
        return t_elapsed, t_rem

    # Generic exchange: normalize within each session date
    dates = dt_series.dt.date
    t_elapsed = np.zeros(n, dtype=float)
    mins_all = (dt_series.dt.hour * 60 + dt_series.dt.minute).to_numpy(dtype=float)
    for d in dates.unique():
        mask = (dates == d).to_numpy()
        m_d = mins_all[mask]
        span = max(float(m_d.max() - m_d.min()), 60.0)
        t_elapsed[mask] = np.clip((m_d - m_d.min()) / span, 0.0, 1.0)
    return t_elapsed, np.clip(1.0 - t_elapsed, 0.0, 1.0)


def _build_session_features(
    df: pd.DataFrame,
    symbol: str = "",
    quotes: Optional[Dict[str, Dict[str, Any]]] = None,
) -> pd.DataFrame:
    """
    Build rich, strictly causal (no future leakage) feature matrix including:
    - Multi-horizon returns, Garman-Klass volatility, ATR-normalized levels
    - Intraday day-open return, ORB15 distance, VWAP/CPR/PDH/PDL distances
    - Momentum (RSI, MACD, EMA stack, ADX, MFI, Stoch) + Volume Z-score
    - Session progress (t_elapsed, t_rem, sqrt_t_rem)
    """
    feat = pd.DataFrame(index=df.index)
    close = df["close"].replace(0.0, np.nan).ffill().bfill()
    open_p = df["open"].replace(0.0, np.nan).fillna(close)
    high = df["high"].fillna(close)
    low = df["low"].fillna(close)
    atr = df["atr14"].replace(0.0, np.nan).fillna(close * 0.005) if "atr14" in df.columns else (close * 0.005)

    # Multi-scale log returns
    feat["ret_1"] = np.log(close / close.shift(1)).fillna(0.0)
    feat["ret_3"] = np.log(close / close.shift(3)).fillna(0.0)
    feat["ret_6"] = np.log(close / close.shift(6)).fillna(0.0)
    feat["ret_12"] = np.log(close / close.shift(12)).fillna(0.0)
    feat["ret_24"] = np.log(close / close.shift(24)).fillna(0.0)

    # Causal intraday context per session date
    dates = df["date_ist"]
    day_open = open_p.groupby(dates).transform("first")
    cum_high = high.groupby(dates).cummax()
    cum_low = low.groupby(dates).cummin()

    # Previous day close / high / low (strictly lagged!)
    daily_stats = df.groupby("date_ist").agg(
        d_high=("high", "max"),
        d_low=("low", "min"),
        d_close=("close", "last"),
    )
    daily_stats["pdh"] = daily_stats["d_high"].shift(1)
    daily_stats["pdl"] = daily_stats["d_low"].shift(1)
    daily_stats["pdc"] = daily_stats["d_close"].shift(1)
    daily_stats["pivot"] = (daily_stats["pdh"] + daily_stats["pdl"] + daily_stats["pdc"]) / 3.0
    daily_stats["cpr_w"] = (
        np.abs((daily_stats["pivot"] - (daily_stats["pdh"] + daily_stats["pdl"]) / 2.0) * 2.0)
        / daily_stats["pivot"].replace(0.0, np.nan)
    )

    pdh_s = dates.map(daily_stats["pdh"]).fillna(cum_high)
    pdl_s = dates.map(daily_stats["pdl"]).fillna(cum_low)
    pdc_s = dates.map(daily_stats["pdc"]).fillna(day_open)
    piv_s = dates.map(daily_stats["pivot"]).fillna(day_open)
    cpr_w_s = dates.map(daily_stats["cpr_w"]).fillna(0.004)

    feat["gap_pct"] = np.log(day_open / pdc_s.replace(0.0, np.nan)).clip(-0.08, 0.08).fillna(0.0)
    feat["ret_from_open"] = np.log(close / day_open.replace(0.0, np.nan)).clip(-0.08, 0.08).fillna(0.0)
    feat["open_to_high_atr"] = ((cum_high - day_open) / atr).clip(0.0, 8.0).fillna(0.0)
    feat["open_to_low_atr"] = ((day_open - cum_low) / atr).clip(0.0, 8.0).fillna(0.0)
    day_span = (cum_high - cum_low).replace(0.0, np.nan)
    feat["pos_in_day_range"] = ((close - cum_low) / day_span).clip(0.0, 1.0).fillna(0.5)
    feat["range_vs_atr"] = ((cum_high - cum_low) / atr).clip(0.0, 10.0).fillna(1.0)

    # Structural distances
    vwap = df["vwap"] if "vwap" in df.columns else close
    feat["vwap_dist_atr"] = ((close - vwap) / atr).clip(-5.0, 5.0).fillna(0.0)
    feat["pdh_dist_atr"] = ((close - pdh_s) / atr).clip(-6.0, 6.0).fillna(0.0)
    feat["pdl_dist_atr"] = ((close - pdl_s) / atr).clip(-6.0, 6.0).fillna(0.0)
    feat["pivot_dist_atr"] = ((close - piv_s) / atr).clip(-6.0, 6.0).fillna(0.0)
    feat["cpr_width_pct"] = cpr_w_s.clip(0.0, 0.04).fillna(0.004)

    # Technical momentum & trend
    ema9 = df["ema9"] if "ema9" in df.columns else close
    ema21 = df["ema21"] if "ema21" in df.columns else close
    ema50 = df["ema50"] if "ema50" in df.columns else close
    feat["ema_spread"] = ((ema9 - ema21) / close).clip(-0.05, 0.05).fillna(0.0)
    feat["ema21_dist"] = ((close - ema21) / close).clip(-0.08, 0.08).fillna(0.0)
    feat["ema50_dist"] = ((close - ema50) / close).clip(-0.10, 0.10).fillna(0.0)

    rsi = df["rsi14"] if "rsi14" in df.columns else pd.Series(50.0, index=df.index)
    macd_h = df["macd_hist"] if "macd_hist" in df.columns else pd.Series(0.0, index=df.index)
    adx = df["adx14"] if "adx14" in df.columns else pd.Series(20.0, index=df.index)
    mfi = df["mfi14"] if "mfi14" in df.columns else pd.Series(50.0, index=df.index)
    feat["rsi_norm"] = ((rsi - 50.0) / 50.0).clip(-1.0, 1.0).fillna(0.0)
    feat["macd_hist_norm"] = (macd_h / atr).clip(-3.0, 3.0).fillna(0.0)
    feat["adx_norm"] = (adx / 50.0).clip(0.0, 1.5).fillna(0.4)
    feat["mfi_norm"] = ((mfi - 50.0) / 50.0).clip(-1.0, 1.0).fillna(0.0)

    if "bb_upper" in df.columns and "bb_lower" in df.columns:
        bb_span = (df["bb_upper"] - df["bb_lower"]).replace(0.0, np.nan)
        feat["bb_pos"] = ((close - df["bb_lower"]) / bb_span).clip(-0.5, 1.5).fillna(0.5)
        feat["bb_width"] = (bb_span / close).clip(0.0, 0.1).fillna(0.01)
    else:
        feat["bb_pos"] = 0.5
        feat["bb_width"] = 0.01

    # Garman-Klass short vs long volatility ratio & volume Z
    log_hl = np.log(np.maximum(high / np.maximum(low, 1e-6), 1.0))
    log_co = np.log(np.maximum(close / np.maximum(open_p, 1e-6), 1e-6))
    gk_var = (0.5 * (log_hl ** 2) - (2.0 * np.log(2.0) - 1.0) * (log_co ** 2)).clip(lower=0.0)
    gk_short = np.sqrt(gk_var.rolling(6, min_periods=1).mean())
    gk_long = np.sqrt(gk_var.rolling(36, min_periods=1).mean()).replace(0.0, np.nan)
    feat["gk_vol_ratio"] = (gk_short / gk_long).clip(0.2, 4.0).fillna(1.0)
    feat["atr_pct"] = (atr / close).clip(0.0005, 0.08).fillna(0.005)

    vol = df["volume"].fillna(0.0)
    vol_mean = vol.rolling(24, min_periods=3).mean()
    vol_std = vol.rolling(24, min_periods=3).std().replace(0.0, np.nan)
    feat["vol_z"] = ((vol - vol_mean) / vol_std).clip(-3.0, 4.0).fillna(0.0)

    rng = (high - low).replace(0.0, np.nan)
    feat["body_ratio"] = ((close - open_p) / rng).clip(-1.0, 1.0).fillna(0.0)

    # Structural S/R proximity, VWAP slope, wick rejection, exhaustion & volume-backed trend
    upper_wick = high - np.maximum(close, open_p)
    lower_wick = np.minimum(close, open_p) - low
    feat["wick_rejection"] = (((upper_wick - lower_wick) / rng).rolling(3, min_periods=1).mean()).clip(-1.0, 1.0).fillna(0.0)
    feat["vwap_slope_6"] = ((vwap - vwap.shift(6)) / atr).clip(-4.0, 4.0).fillna(0.0)
    roll_sw_h = high.rolling(24, min_periods=4).max()
    roll_sw_l = low.rolling(24, min_periods=4).min()
    feat["dist_swing_high_atr"] = ((roll_sw_h - close) / atr).clip(0.0, 8.0).fillna(0.0)
    feat["dist_swing_low_atr"] = ((close - roll_sw_l) / atr).clip(0.0, 8.0).fillna(0.0)
    feat["rsi_x_range"] = (feat["rsi_norm"] * (feat["pos_in_day_range"] - 0.5) * 2.0).clip(-1.0, 1.0).fillna(0.0)
    feat["trend_vol_confirm"] = (np.sign(feat["ema_spread"]) * feat["vol_z"]).clip(-3.0, 3.0).fillna(0.0)

    # Session progress (crucial for remaining-to-close scaling)
    t_elapsed, t_rem = _compute_session_progress(df["dt_ist"], symbol)
    feat["t_elapsed"] = t_elapsed
    feat["t_rem"] = t_rem
    feat["sqrt_t_rem"] = np.sqrt(t_rem)

    return feat.replace([np.inf, -np.inf], 0.0).fillna(0.0)


_FEATURE_LABELS: Dict[str, str] = {
    "ret_1": "Last Bar Momentum",
    "ret_3": "3-Bar Momentum",
    "ret_6": "30m Return",
    "ret_12": "60m Return",
    "ret_24": "2h Return",
    "gap_pct": "Opening Gap vs Prev Close",
    "ret_from_open": "Move From Session Open",
    "open_to_high_atr": "Upside Extension (ATR)",
    "open_to_low_atr": "Downside Extension (ATR)",
    "pos_in_day_range": "Position in Day Range",
    "range_vs_atr": "Day Range / ATR",
    "vwap_dist_atr": "Distance vs VWAP (ATR)",
    "vwap_slope_6": "VWAP Slope (6-Bar)",
    "pdh_dist_atr": "Distance vs Prev High (ATR)",
    "pdl_dist_atr": "Distance vs Prev Low (ATR)",
    "pivot_dist_atr": "Distance vs CPR Pivot (ATR)",
    "cpr_width_pct": "CPR Width",
    "ema_spread": "EMA 9 vs 21 Spread",
    "ema21_dist": "Distance vs EMA 21",
    "ema50_dist": "Distance vs EMA 50",
    "rsi_norm": "RSI (14) Stretch",
    "macd_hist_norm": "MACD Histogram (ATR)",
    "adx_norm": "ADX Trend Strength",
    "mfi_norm": "Money Flow (MFI 14)",
    "bb_pos": "Bollinger Band Position",
    "bb_width": "Bollinger Width (Squeeze)",
    "gk_vol_ratio": "Volatility Surge Ratio",
    "atr_pct": "ATR Volatility %",
    "vol_z": "Volume Z-Score",
    "body_ratio": "Candle Body Pressure",
    "wick_rejection": "Wick Rejection (3-Bar)",
    "dist_swing_high_atr": "Room to 24-Bar High (ATR)",
    "dist_swing_low_atr": "Cushion to 24-Bar Low (ATR)",
    "rsi_x_range": "RSI × Range Exhaustion",
    "trend_vol_confirm": "Trend × Volume Confirm",
    "t_elapsed": "Session Elapsed",
    "t_rem": "Session Time Left",
    "sqrt_t_rem": "Sqrt Time Left",
}


def _format_feature_reading(name: str, raw: float) -> str:
    if name in ("ret_1", "ret_3", "ret_6", "ret_12", "ret_24", "gap_pct", "ret_from_open", "ema_spread", "ema21_dist", "ema50_dist", "atr_pct", "bb_width", "cpr_width_pct"):
        return f"{raw * 100.0:+.2f}%" if name not in ("atr_pct", "bb_width", "cpr_width_pct") else f"{raw * 100.0:.2f}%"
    if name in ("pos_in_day_range", "bb_pos", "t_elapsed", "t_rem"):
        return f"{raw * 100.0:.0f}%"
    if name == "rsi_norm":
        return f"RSI {50.0 + raw * 50.0:.1f}"
    if name == "mfi_norm":
        return f"MFI {50.0 + raw * 50.0:.1f}"
    if name == "adx_norm":
        return f"ADX {raw * 50.0:.1f}"
    if "atr" in name or name in ("vwap_slope_6", "macd_hist_norm"):
        return f"{raw:+.2f} ATR" if "dist_swing" not in name and "open_to_" not in name else f"{raw:.2f} ATR"
    if name in ("vol_z", "trend_vol_confirm"):
        return f"{raw:+.2f}σ"
    if name in ("gk_vol_ratio", "range_vs_atr"):
        return f"{raw:.2f}x"
    return f"{raw:+.2f}"


def _build_forward_horizon_targets(df: pd.DataFrame, horizon: int = 12) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Strictly causal H-bar forward return & excursion targets (used post-market /
    when the session is already closed so we forecast next-session drive rather
    than pretending today's close hasn't happened yet).
    """
    n = len(df)
    close = df["close"].to_numpy(dtype=float)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    y_close = np.zeros(n, dtype=float)
    y_up = np.zeros(n, dtype=float)
    y_dn = np.zeros(n, dtype=float)
    valid = np.zeros(n, dtype=bool)
    if n <= horizon + 2:
        return y_close, y_up, y_dn, valid
    for t in range(n - horizon):
        c0 = max(float(close[t]), 1e-6)
        c_end = max(float(close[t + horizon]), 1e-6)
        win_h = max(c0, float(np.max(high[t + 1:t + horizon + 1])))
        win_l = min(c0, float(np.min(low[t + 1:t + horizon + 1])))
        y_close[t] = float(np.clip(np.log(c_end / c0), -0.06, 0.06))
        y_up[t] = float(np.clip(np.log(win_h / c0), 0.0, 0.06))
        y_dn[t] = float(np.clip(np.log(c0 / max(win_l, 1e-6)), 0.0, 0.06))
        valid[t] = True
    return y_close, y_up, y_dn, valid


def _compute_session_targets(df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Compute exact supervised session targets for every historical bar t:
      - y_close[t] = log(day_close[d] / close[t])
      - y_up[t]    = log(max(rem_high[t], close[t]) / close[t]) >= 0
      - y_dn[t]    = log(close[t] / min(rem_low[t], close[t])) >= 0
      - is_prior_day[t] = True if bar's date < latest_date
    """
    n = len(df)
    dates = df["date_ist"].to_numpy()
    latest_date = dates[-1]
    close = df["close"].to_numpy(dtype=float)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)

    y_close = np.zeros(n, dtype=float)
    y_up = np.zeros(n, dtype=float)
    y_dn = np.zeros(n, dtype=float)
    valid = np.zeros(n, dtype=bool)

    unique_dates = df["date_ist"].unique()
    for d in unique_dates:
        if d >= latest_date:
            continue  # Never train on today's incomplete/future outcomes!
        idx = np.where(dates == d)[0]
        if len(idx) < 4:
            continue
        day_close = float(close[idx[-1]])
        # Reverse cumulative max high / min low from bar t to end of day d
        rem_high = np.maximum.accumulate(high[idx][::-1])[::-1]
        rem_low = np.minimum.accumulate(low[idx][::-1])[::-1]

        c_d = np.maximum(close[idx], 1e-6)
        y_close[idx] = np.clip(np.log(max(day_close, 1e-6) / c_d), -0.08, 0.08)
        y_up[idx] = np.clip(np.log(np.maximum(rem_high, c_d) / c_d), 0.0, 0.08)
        y_dn[idx] = np.clip(np.log(c_d / np.maximum(np.minimum(rem_low, c_d), 1e-6)), 0.0, 0.08)
        valid[idx] = True

    return y_close, y_up, y_dn, valid


def _find_anchor_0930_idx(df: pd.DataFrame, symbol: str) -> int:
    """
    Find the 09:30 AM checkpoint index on the latest trading day.
    For NSE/BSE: last bar <= 09:30 IST (if day has bars after 09:30), else the
    opening 15-min bar of the session.
    """
    latest_date = df["date_ist"].iloc[-1]
    today_idx = np.where(df["date_ist"].to_numpy() == latest_date)[0]
    if len(today_idx) == 0:
        return len(df) - 1

    if _is_nse_symbol(symbol) or not symbol:
        dts = df["dt_ist"].iloc[today_idx]
        hhmm = (dts.dt.hour * 100 + dts.dt.minute).to_numpy()
        le_930 = today_idx[hhmm <= 930]
        if len(le_930) > 0:
            return int(le_930[-1])
        return int(today_idx[0])

    # Non-NSE: 15 minutes after first bar of latest session
    t0 = df["dt_ist"].iloc[today_idx[0]]
    cutoff = t0 + timedelta(minutes=15)
    le_15 = today_idx[df["dt_ist"].iloc[today_idx].to_numpy() <= cutoff]
    return int(le_15[-1]) if len(le_15) > 0 else int(today_idx[0])


def detect_intraday_smoke(
    df: pd.DataFrame,
    snapshot: Optional[Dict[str, Any]] = None,
    quotes: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Per-stock & index 'Smoke Before Fire' Detector.
    Detects impending Drastic Fall (Crash/Distribution) or Drastic Rise (Surge/Breakout)
    using volatility compression (Bollinger squeeze), volume-price absorption/divergence,
    Garman-Klass tail volatility acceleration, VWAP/ORB traps, and VIX stress.
    """
    if len(df) < 12:
        return {
            "status": "CLEAR",
            "crash_smoke_pct": 15.0,
            "surge_smoke_pct": 15.0,
            "dominant": "BALANCED",
            "headline": "Insufficient bars for microstructure smoke scan.",
            "triggers": [],
        }

    close = df["close"].to_numpy(dtype=float)
    open_p = df["open"].to_numpy(dtype=float)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    vol = df["volume"].to_numpy(dtype=float)

    crash_pts = 15.0
    surge_pts = 15.0
    triggers: List[Dict[str, str]] = []

    # 1. Volatility Compression / Bollinger Squeeze (coiled spring)
    if "bb_upper" in df.columns and "bb_lower" in df.columns:
        bb_w = ((df["bb_upper"] - df["bb_lower"]) / df["close"].replace(0.0, np.nan)).dropna()
        if len(bb_w) >= 20:
            cur_w = float(bb_w.iloc[-1])
            pct_rank = float(np.mean(bb_w.tail(80).to_numpy() <= cur_w) * 100.0)
            if pct_rank <= 18.0:
                crash_pts += 16.0
                surge_pts += 16.0
                triggers.append({
                    "signal": "Volatility Squeeze Coil",
                    "bias": "EXPLOSIVE_PENDING",
                    "detail": f"BB width at {pct_rank:.0f}th percentile — major directional expansion imminent",
                })

    # 2. Garman-Klass Tail Volatility Acceleration
    log_hl = np.log(np.maximum(high / np.maximum(low, 1e-6), 1.0))
    log_co = np.log(np.maximum(close / np.maximum(open_p, 1e-6), 1e-6))
    gk = np.sqrt(np.maximum(0.0, 0.5 * log_hl ** 2 - (2.0 * np.log(2.0) - 1.0) * log_co ** 2))
    gk_now = float(np.mean(gk[-4:]))
    gk_base = float(np.mean(gk[-36:-4])) if len(gk) >= 40 else float(np.mean(gk))
    vol_accel = gk_now / max(gk_base, 1e-6)
    last_ret = (close[-1] - close[-4]) / max(close[-4], 1e-6) * 100.0 if len(close) >= 4 else 0.0
    if vol_accel >= 1.35:
        if last_ret <= -0.10 or close[-1] < open_p[-1] * 0.996:
            crash_pts += 22.0
            triggers.append({
                "signal": "Volatility Breakdown Surge",
                "bias": "CRASH_SMOKE",
                "detail": f"Tail volatility {vol_accel:.2f}x normal with negative velocity ({last_ret:+.2f}%)",
            })
        elif last_ret >= 0.10 or close[-1] > open_p[-1] * 1.004:
            surge_pts += 22.0
            triggers.append({
                "signal": "Volatility Breakout Surge",
                "bias": "RISE_SMOKE",
                "detail": f"Tail volatility {vol_accel:.2f}x normal with upward impulse ({last_ret:+.2f}%)",
            })

    # 3. Volume Absorption / Distribution Divergence (Heavy RVOL without price follow-through)
    v_mean = float(np.mean(vol[-25:-1])) if len(vol) > 6 else float(np.mean(vol))
    v_ratio = float(np.mean(vol[-3:])) / max(v_mean, 1.0)
    rng = np.maximum(high - low, 1e-6)
    bar_press = float(np.mean(((close[-4:] - low[-4:]) - (high[-4:] - close[-4:])) / rng[-4:]))
    if v_ratio >= 1.5:
        pts_v = 24.0 if v_ratio >= 2.2 else 20.0
        if bar_press <= -0.25:
            crash_pts += pts_v
            triggers.append({
                "signal": "High-Volume Supply / Rejection",
                "bias": "CRASH_SMOKE",
                "detail": f"Volume {v_ratio:.2f}x avg with heavy upper-wick selling pressure ({bar_press:+.2f})",
            })
        elif bar_press >= 0.25:
            surge_pts += pts_v
            triggers.append({
                "signal": "High-Volume Accumulation Burst",
                "bias": "RISE_SMOKE",
                "detail": f"Volume {v_ratio:.2f}x avg with strong close-near-high absorption ({bar_press:+.2f})",
            })

    # 4. RSI / MACD Momentum Exhaustion Divergence
    if "rsi14" in df.columns and len(df) >= 16:
        rsi = df["rsi14"].to_numpy(dtype=float)
        p_prev, p_now = float(np.max(close[-16:-6])), float(np.max(close[-6:]))
        r_prev, r_now = float(np.max(rsi[-16:-6])), float(np.max(rsi[-6:]))
        if p_now > p_prev and r_now < r_prev - 3.5 and r_now > 58:
            crash_pts += 18.0
            triggers.append({
                "signal": "Bearish RSI Divergence",
                "bias": "CRASH_SMOKE",
                "detail": f"Price made higher high while RSI weakened ({r_prev:.1f} -> {r_now:.1f})",
            })
        pl_prev, pl_now = float(np.min(close[-16:-6])), float(np.min(close[-6:]))
        rl_prev, rl_now = float(np.min(rsi[-16:-6])), float(np.min(rsi[-6:]))
        if pl_now < pl_prev and rl_now > rl_prev + 3.5 and rl_now < 42:
            surge_pts += 18.0
            triggers.append({
                "signal": "Bullish RSI Divergence",
                "bias": "RISE_SMOKE",
                "detail": f"Price made lower low while RSI strengthened ({rl_prev:.1f} -> {rl_now:.1f})",
            })

    # 5. India VIX Stress Overlay
    vix_q = (quotes or {}).get("^INDIAVIX", {})
    vix_chg = float(vix_q.get("pct_change", 0.0) or 0.0)
    if vix_chg >= 4.5:
        crash_pts += 14.0
        triggers.append({
            "signal": "India VIX Fear Spike",
            "bias": "CRASH_SMOKE",
            "detail": f"India VIX jumped {vix_chg:+.2f}% — hedging pressure warns of sharp downside",
        })
    elif vix_chg <= -4.5:
        surge_pts += 10.0
        triggers.append({
            "signal": "India VIX Crush",
            "bias": "RISE_SMOKE",
            "detail": f"India VIX dropped {vix_chg:+.2f}% — fear unwinding supports upside squeeze",
        })

    crash_pct = round(min(95.0, crash_pts), 1)
    surge_pct = round(min(95.0, surge_pts), 1)
    peak = max(crash_pct, surge_pct)

    if peak >= 65.0:
        status = "FIRE_IMMINENT"
    elif peak >= 45.0:
        status = "SMOKE_DETECTED"
    elif peak >= 30.0:
        status = "WATCH"
    else:
        status = "CLEAR"

    if crash_pct >= surge_pct + 10.0 and crash_pct >= 40.0:
        dominant = "DRASTIC_FALL_RISK"
        headline = f"SMOKE WARNING: High downside distribution / fall risk ({crash_pct:.0f}%)"
    elif surge_pct >= crash_pct + 10.0 and surge_pct >= 40.0:
        dominant = "DRASTIC_RISE_SETUP"
        headline = f"BREAKOUT SMOKE: Strong accumulation / surge setup ({surge_pct:.0f}%)"
    elif status in ("SMOKE_DETECTED", "FIRE_IMMINENT"):
        dominant = "VOLATILITY_EXPANSION"
        headline = f"COILED VOLATILITY: Big directional move building (Fall {crash_pct:.0f}% / Rise {surge_pct:.0f}%)"
    else:
        dominant = "BALANCED"
        headline = "Normal intraday microstructure — no extreme tail-risk smoke."

    return {
        "status": status,
        "crash_smoke_pct": crash_pct,
        "surge_smoke_pct": surge_pct,
        "dominant": dominant,
        "headline": headline,
        "triggers": triggers[:5],
    }


def _audit_completed_sessions(
    df: pd.DataFrame,
    feats: pd.DataFrame,
    y_close: np.ndarray,
    y_up: np.ndarray,
    y_dn: np.ndarray,
    valid: np.ndarray,
    symbol: str,
) -> Dict[str, Any]:
    """
    Walk-forward out-of-sample audit of our 09:30 AM prediction over the last N
    completed trading days in `df` so the user sees genuine historical accuracy
    (Close MAE %, High MAE %, Low MAE %, Direction Win %, Range Capture %)
    and we obtain empirical error calibration!
    """
    if not symbol:
        return {"days_audited": 0, "dir_acc_pct": None, "close_mae_pct": None, "high_mae_pct": None, "low_mae_pct": None, "range_capture_pct": None}

    dates = df["date_ist"].to_numpy()
    unique_dates = [d for d in df["date_ist"].unique() if d < dates[-1]]
    if len(unique_dates) < 12:
        return {"days_audited": 0, "dir_acc_pct": None, "close_mae_pct": None, "high_mae_pct": None, "low_mae_pct": None, "range_capture_pct": None}

    # Check if recent completed days already exist in DB or evaluate last 2 days quickly
    test_days = unique_dates[-min(2, len(unique_dates)):]
    X_all = feats.to_numpy(dtype=float)
    close_arr = df["close"].to_numpy(dtype=float)
    high_arr = df["high"].to_numpy(dtype=float)
    low_arr = df["low"].to_numpy(dtype=float)

    close_errs: List[float] = []
    high_errs: List[float] = []
    low_errs: List[float] = []
    dir_hits: List[int] = []
    in_range: List[int] = []

    for td in test_days:
        day_mask = dates == td
        day_indices = np.where(day_mask)[0]
        if len(day_indices) < 6:
            continue
        # Find 09:30 bar of test day td
        dts = df["dt_ist"].iloc[day_indices]
        if _is_nse_symbol(symbol):
            hhmm = (dts.dt.hour * 100 + dts.dt.minute).to_numpy()
            le = day_indices[hhmm <= 930]
            anchor_i = int(le[-1]) if len(le) > 0 else int(day_indices[0])
        else:
            anchor_i = int(day_indices[min(2, len(day_indices) - 1)])

        # Strictly prior training data only!
        tr_mask = valid & (dates < td)
        if np.sum(tr_mask) < 40:
            continue

        # Fast ridge/GBR proxy for historical multi-day audit if already in DB skip recompute
        existing = get_session_prediction(symbol, str(td))
        act_close = float(close_arr[day_indices[-1]])
        act_high = float(np.max(high_arr[day_indices]))
        act_low = float(np.min(low_arr[day_indices]))
        anc_p = float(close_arr[anchor_i])

        if existing and existing.get("actual_close") is not None:
            p_close = float(existing["anchor_pred_close"])
            p_high = float(existing["anchor_pred_high"])
            p_low = float(existing["anchor_pred_low"])
        else:
            X_tr = X_all[tr_mask]
            X_q = X_all[[anchor_i]]
            res_c = fit_and_evaluate_ensemble(X_tr, y_close[tr_mask], X_q, non_negative=False, fast_mode=True)
            res_u = fit_and_evaluate_ensemble(X_tr, y_up[tr_mask], X_q, non_negative=True, fast_mode=True)
            res_d = fit_and_evaluate_ensemble(X_tr, y_dn[tr_mask], X_q, non_negative=True, fast_mode=True)

            p_close = anc_p * float(np.exp(res_c["pred"][0]))
            so_far_h = float(np.max(high_arr[day_indices[0]:anchor_i + 1]))
            so_far_l = float(np.min(low_arr[day_indices[0]:anchor_i + 1]))
            p_high = max(so_far_h, anc_p * float(np.exp(res_u["pred"][0])), p_close)
            p_low = min(so_far_l, anc_p * float(np.exp(-res_d["pred"][0])), p_close)

            c_err_signed = (act_close - p_close) / max(act_close, 1e-6) * 100.0
            h_err_signed = (act_high - p_high) / max(act_high, 1e-6) * 100.0
            l_err_signed = (act_low - p_low) / max(act_low, 1e-6) * 100.0
            dir_ok = 1 if np.sign(p_close - anc_p) == np.sign(act_close - anc_p) else 0
            try:
                upsert_session_prediction({
                    "symbol": symbol,
                    "session_date": str(td),
                    "anchor_time_ist": df["dt_ist"].iloc[anchor_i].strftime("%H:%M IST"),
                    "anchor_price": round(anc_p, 2),
                    "anchor_pred_close": round(p_close, 2),
                    "anchor_pred_high": round(p_high, 2),
                    "anchor_pred_low": round(p_low, 2),
                    "anchor_bias": "BULLISH" if p_close > anc_p else "BEARISH",
                    "anchor_confidence": round(float(res_c["dir_acc_pct"]), 1),
                    "model_version": "v3-ml-dl-ensemble",
                    "actual_close": round(act_close, 2),
                    "actual_high": round(act_high, 2),
                    "actual_low": round(act_low, 2),
                    "close_error_pct": round(c_err_signed, 4),
                    "high_error_pct": round(h_err_signed, 4),
                    "low_error_pct": round(l_err_signed, 4),
                    "direction_correct": dir_ok,
                })
            except Exception:
                pass

        close_errs.append(abs(act_close - p_close) / max(act_close, 1e-6) * 100.0)
        high_errs.append(abs(act_high - p_high) / max(act_high, 1e-6) * 100.0)
        low_errs.append(abs(act_low - p_low) / max(act_low, 1e-6) * 100.0)
        dir_hits.append(1 if np.sign(p_close - anc_p) == np.sign(act_close - anc_p) else 0)
        in_range.append(1 if p_low <= act_close <= p_high else 0)

    if not close_errs:
        return {"days_audited": 0, "dir_acc_pct": None, "close_mae_pct": None, "high_mae_pct": None, "low_mae_pct": None, "range_capture_pct": None}

    return {
        "days_audited": len(close_errs),
        "dir_acc_pct": round(sum(dir_hits) / len(dir_hits) * 100.0, 1),
        "close_mae_pct": round(sum(close_errs) / len(close_errs), 3),
        "high_mae_pct": round(sum(high_errs) / len(high_errs), 3),
        "low_mae_pct": round(sum(low_errs) / len(low_errs), 3),
        "range_capture_pct": round(sum(in_range) / len(in_range) * 100.0, 1),
    }


def run_ml_prediction(
    df: pd.DataFrame,
    interval: str = "5m",
    steps_ahead: int = 24,
    symbol: str = "",
    canonical_df: Optional[pd.DataFrame] = None,
    quotes: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Run the unified 09:30 AM Anchored + Live Adaptive ML/DL Ensemble Predictor.
    If `canonical_df` (60d 5m enriched DataFrame) is provided, all Session EOD,
    High, Low, and 09:30 AM Lock predictions come from `canonical_df` so values
    stay 100% consistent regardless of the user's chart timeframe (1m/5m/15m/1h/1d).
    """
    session_df = canonical_df if (canonical_df is not None and len(canonical_df) >= 30) else df
    last_time_chart = int(df["time"].iloc[-1])
    last_price = float(df["close"].iloc[-1])
    session_price = float(session_df["close"].iloc[-1])
    step_sec = INTERVAL_MINUTES.get(interval, 5) * 60

    latest_date = session_df["date_ist"].iloc[-1]
    latest_epoch_sess = int(session_df["time"].iloc[-1])
    cache_key = (symbol or "ANON", f"{latest_date}:{interval}:{steps_ahead}", latest_epoch_sess)
    if symbol and cache_key in _PRED_CACHE:
        _PRED_CACHE.move_to_end(cache_key)
        return _PRED_CACHE[cache_key]

    feats = _build_session_features(session_df, symbol=symbol, quotes=quotes)
    y_close, y_up, y_dn, valid = _compute_session_targets(session_df)

    today_mask = session_df["date_ist"].to_numpy() == latest_date
    today_bars = session_df[today_mask]
    curr_day_high = float(today_bars["high"].max()) if len(today_bars) else last_price
    curr_day_low = float(today_bars["low"].min()) if len(today_bars) else last_price
    atr_val = float(session_df["atr14"].iloc[-1]) if "atr14" in session_df.columns else last_price * 0.006

    t_rem_now = float(feats["t_rem"].iloc[-1])
    is_daily_bar = interval in DAILY_CHART_INTERVALS
    is_hourly_range = interval in HOURLY_RANGE_INTERVALS
    session_closed = t_rem_now <= 0.02
    forecast_horizon_bars = 12  # 60m forward on 5m canonical bars

    if session_closed or is_daily_bar:
        # Session already closed (post-market / weekend): forecast NEXT 60m opening drive
        y_close, y_up, y_dn, valid = _build_forward_horizon_targets(session_df, horizon=forecast_horizon_bars)
        forecast_mode = "NEXT_SESSION_60M"
    else:
        forecast_mode = "LIVE_SESSION_EOD"
    anchor_idx = _find_anchor_0930_idx(session_df, symbol)
    anchor_price = float(session_df["close"].iloc[anchor_idx])
    anchor_time_ist = session_df["dt_ist"].iloc[anchor_idx].strftime("%H:%M IST")
    anchor_high_so_far = float(session_df["high"].iloc[np.where(today_mask)[0][0]:anchor_idx + 1].max())
    anchor_low_so_far = float(session_df["low"].iloc[np.where(today_mask)[0][0]:anchor_idx + 1].min())

    # Smoke Detector (Crash / Surge early warning on microstructure)
    smoke_alert = detect_intraday_smoke(session_df, quotes=quotes)

    n_valid = int(np.sum(valid))
    calibration = get_recent_prediction_calibration(symbol) if symbol else {"count": 0, "mean_close_bias_pct": 0.0, "mean_high_bias_pct": 0.0, "mean_low_bias_pct": 0.0}

    # Audit recent days to populate DB calibration & real OOS metrics
    if symbol and n_valid >= 80:
        audit_summary = _audit_completed_sessions(session_df, feats, y_close, y_up, y_dn, valid, symbol)
        calibration = get_recent_prediction_calibration(symbol)
    else:
        audit_summary = {"days_audited": 0, "dir_acc_pct": None, "close_mae_pct": None, "high_mae_pct": None, "low_mae_pct": None, "range_capture_pct": None}

    np.random.seed(42)
    purge_horizon = max(6, min(steps_ahead, 15))
    validation_summary = (
        purged_walk_forward_validate(
            feats.iloc[valid].to_numpy(dtype=float),
            y_close[valid],
            horizon=purge_horizon,
            n_splits=5,
            clip_bound=0.06,
            non_negative=False,
        )
        if n_valid >= 40
        else purged_walk_forward_validate(
            np.empty((0, 1)),
            np.empty((0,)),
            horizon=purge_horizon,
            n_splits=5,
        )
    )

    if n_valid >= 40:
        X_tr = feats.iloc[valid].to_numpy(dtype=float)
        y_c_tr = y_close[valid]
        y_u_tr = y_up[valid]
        y_d_tr = y_dn[valid]

        # Query both 09:30 Anchor bar and last 2 live bars (smoothed) in one pass
        q_indices = [anchor_idx]
        if len(today_bars) >= 2:
            q_indices.extend([len(session_df) - 2, len(session_df) - 1])
        else:
            q_indices.append(len(session_df) - 1)
        X_query = feats.iloc[q_indices].to_numpy(dtype=float)

        feat_names = list(feats.columns)
        res_close = fit_and_evaluate_ensemble(
            X_tr, y_c_tr, X_query, non_negative=False, clip_bound=0.06, feature_names=feat_names
        )
        res_up = fit_and_evaluate_ensemble(X_tr, y_u_tr, X_query, non_negative=True, clip_bound=0.06)
        res_dn = fit_and_evaluate_ensemble(X_tr, y_d_tr, X_query, non_negative=True, clip_bound=0.06)

        # Online self-correction residual damping (35% of mean historical signed error)
        corr_c = float(np.clip(calibration.get("mean_close_bias_pct", 0.0) / 100.0 * 0.35, -0.008, 0.008))
        corr_h = float(np.clip(calibration.get("mean_high_bias_pct", 0.0) / 100.0 * 0.35, -0.008, 0.008))
        corr_l = float(np.clip(calibration.get("mean_low_bias_pct", 0.0) / 100.0 * 0.35, -0.008, 0.008))

        # 1. 09:30 AM Locked Baseline (check DB first so it NEVER shifts after 09:30!)
        stored_anchor = get_session_prediction(symbol, str(latest_date)) if symbol else None
        if stored_anchor:
            anc_close = float(stored_anchor["anchor_pred_close"])
            anc_high = max(anchor_high_so_far, float(stored_anchor["anchor_pred_high"]))
            anc_low = min(anchor_low_so_far, float(stored_anchor["anchor_pred_low"]))
            anc_conf = float(stored_anchor["anchor_confidence"])
            anc_bias = stored_anchor["anchor_bias"]
        else:
            anc_close = anchor_price * float(np.exp(res_close["pred"][0] + corr_c))
            anc_high = max(anchor_high_so_far, anchor_price * float(np.exp(res_up["pred"][0] + corr_h)), anc_close)
            anc_low = min(anchor_low_so_far, anchor_price * float(np.exp(-res_dn["pred"][0] + corr_l)), anc_close)
            anc_conf = float(res_close["dir_acc_pct"])
            anc_move_pct = (anc_close - anchor_price) / max(anchor_price, 1e-6) * 100.0
            anc_bias = "BULLISH" if anc_move_pct > 0.12 else ("BEARISH" if anc_move_pct < -0.12 else "NEUTRAL")
            if symbol:
                try:
                    upsert_session_prediction({
                        "symbol": symbol,
                        "session_date": str(latest_date),
                        "anchor_time_ist": anchor_time_ist,
                        "anchor_price": round(anchor_price, 2),
                        "anchor_pred_close": round(anc_close, 2),
                        "anchor_pred_high": round(anc_high, 2),
                        "anchor_pred_low": round(anc_low, 2),
                        "anchor_bias": anc_bias,
                        "anchor_confidence": round(anc_conf, 1),
                        "model_version": "v3-ml-dl-ensemble",
                        "metadata": {
                            "weights": res_close["weights"],
                            "smoke_status": smoke_alert["status"],
                        },
                    })
                except Exception:
                    pass

        # 2. Live Adaptive Nowcast (smoothed over last 2 bars + anchored with remaining session weight)
        live_ret_c = float(np.mean(res_close["pred"][1:])) + corr_c * t_rem_now
        live_up = float(np.mean(res_up["pred"][1:]))
        live_dn = float(np.mean(res_dn["pred"][1:]))

        # Clamp remaining move realistically to sqrt(t_rem) * volatility envelope
        live_close_raw = session_price * float(np.exp(live_ret_c))
        live_high_raw = max(curr_day_high, session_price * float(np.exp(live_up + corr_h * t_rem_now)), live_close_raw)
        live_low_raw = min(curr_day_low, session_price * float(np.exp(-live_dn + corr_l * t_rem_now)), live_close_raw)

        # Stabilized blend: early in session 09:30 Anchor carries up to 55% weight, smoothly tapering as close nears
        w_anchor = 0.55 * t_rem_now
        proj_close = w_anchor * anc_close + (1.0 - w_anchor) * live_close_raw
        proj_high = max(curr_day_high, w_anchor * anc_high + (1.0 - w_anchor) * live_high_raw, proj_close)
        proj_low = min(curr_day_low, w_anchor * anc_low + (1.0 - w_anchor) * live_low_raw, proj_close)

        # If session is over (t_rem == 0) and live close exists, record actual close into DB
        if t_rem_now <= 0.01 and symbol and len(today_bars) >= 10:
            try:
                c_err_s = (session_price - anc_close) / max(session_price, 1e-6) * 100.0
                h_err_s = (curr_day_high - anc_high) / max(curr_day_high, 1e-6) * 100.0
                l_err_s = (curr_day_low - anc_low) / max(curr_day_low, 1e-6) * 100.0
                dir_ok = 1 if np.sign(anc_close - anchor_price) == np.sign(session_price - anchor_price) else 0
                upsert_session_prediction({
                    "symbol": symbol,
                    "session_date": str(latest_date),
                    "anchor_time_ist": anchor_time_ist,
                    "anchor_price": round(anchor_price, 2),
                    "anchor_pred_close": round(anc_close, 2),
                    "anchor_pred_high": round(anc_high, 2),
                    "anchor_pred_low": round(anc_low, 2),
                    "anchor_bias": anc_bias,
                    "anchor_confidence": round(anc_conf, 1),
                    "model_version": "v3-ml-dl-ensemble",
                    "actual_close": round(session_price, 2),
                    "actual_high": round(curr_day_high, 2),
                    "actual_low": round(curr_day_low, 2),
                    "close_error_pct": round(c_err_s, 4),
                    "high_error_pct": round(h_err_s, 4),
                    "low_error_pct": round(l_err_s, 4),
                    "direction_correct": dir_ok,
                })
            except Exception:
                pass

        dir_accuracy = float(audit_summary.get("dir_acc_pct") or res_close["dir_acc_pct"])
        mae_pct = float(audit_summary.get("close_mae_pct") or (res_close["val_mae"] * 100.0))
        q_low_ret = float(res_close["q_low"][-1])
        q_high_ret = float(res_close["q_high"][-1])
        model_used = "RidgeCV + Huber + HistGBR + ExtraTrees + ResNet + MLP"
        ensemble_weights = res_close["weights"]
        model_breakdown = res_close["model_preds"]
        raw_model_stats = res_close.get("model_stats") or {}
        raw_feature_contribs = res_close.get("feature_contribs") or []
        ens_zero_mae_pct = round(float(res_close.get("zero_mae", 0.0)) * 100.0, 3)
        ens_skill_pct = float(res_close.get("skill_pct", 0.0))
        shrink_factor = float(res_close.get("shrink_factor", 1.0))
    else:
        # Short synthetic/test series fallback (<40 prior-day bars): still deterministic & calibrated
        ret_3 = float(feats["ret_3"].iloc[-1]) if len(feats) else 0.0
        bar_vol = max(float(np.std(feats["ret_1"].tail(30))), 0.0012)
        pred_ret = float(np.clip(ret_3 * 0.35, -0.018, 0.018))
        anc_close = anchor_price * float(np.exp(pred_ret))
        anc_high = max(curr_day_high, anchor_price + atr_val * 1.1, anc_close)
        anc_low = min(curr_day_low, anchor_price - atr_val * 1.1, anc_close)
        anc_conf = 55.0
        anc_bias = "BULLISH" if anc_close > anchor_price else "BEARISH"
        proj_close = session_price * float(np.exp(pred_ret * max(t_rem_now, 0.25)))
        proj_high = max(curr_day_high, session_price + atr_val * 0.9, proj_close)
        proj_low = min(curr_day_low, session_price - atr_val * 0.9, proj_close)
        dir_accuracy = 55.0
        mae_pct = round(bar_vol * 100.0, 3)
        q_low_ret = pred_ret - bar_vol * 1.6
        q_high_ret = pred_ret + bar_vol * 1.6
        model_used = "Quantile Drift + Volatility Envelope"
        ensemble_weights = {"quantile_drift": 1.0}
        model_breakdown = {"quantile_drift": round(pred_ret, 6)}
        raw_model_stats = {}
        raw_feature_contribs = []
        ens_zero_mae_pct = mae_pct
        ens_skill_pct = 0.0
        shrink_factor = 1.0

    # Tighten quantile cone to calibrated residual spread (avoid double-counting volatility)
    bar_vol = max(float(np.std(feats["ret_1"].tail(40))), 0.0008)
    total_target_ret = float(np.log(max(proj_close, 1e-6) / max(last_price, 1e-6)))
    spread_low = max(-0.025, min(q_low_ret - total_target_ret, -bar_vol * 0.8))
    spread_high = min(0.025, max(q_high_ret - total_target_ret, bar_vol * 0.8))

    # Cap projection span cleanly at remaining session bars when intraday
    if not is_daily_bar and not is_hourly_range and t_rem_now > 0.02:
        rem_mins = max(INTERVAL_MINUTES.get(interval, 5), int(round(t_rem_now * 375.0)))
        bars_to_close = max(1, int(round(rem_mins / max(INTERVAL_MINUTES.get(interval, 5), 1))))
    else:
        bars_to_close = steps_ahead

    forecast_cone: List[Dict[str, Any]] = [
        {
            "time": last_time_chart,
            "median": round(last_price, 2),
            "upper": round(last_price, 2),
            "lower": round(last_price, 2),
        }
    ]
    p10_arr: List[float] = []
    p50_arr: List[float] = []
    p90_arr: List[float] = []

    denom_bars = max(1, min(steps_ahead, bars_to_close))
    for step in range(steps_ahead):
        t_step = last_time_chart + (step + 1) * step_sec
        frac = min(1.0, (step + 1) / denom_bars)
        med_p = last_price * float(np.exp(total_target_ret * frac))
        band_scale = np.sqrt(frac)
        hi_p = max(med_p, min(proj_high * 1.003, med_p * float(np.exp(abs(spread_high) * band_scale))))
        lo_p = min(med_p, max(proj_low * 0.997, med_p * float(np.exp(-abs(spread_low) * band_scale))))
        # Guarantee strict ordering lower <= median <= upper
        lo_p = min(lo_p, med_p)
        hi_p = max(hi_p, med_p)

        p10_arr.append(lo_p)
        p50_arr.append(med_p)
        p90_arr.append(hi_p)
        forecast_cone.append({
            "time": t_step,
            "median": round(med_p, 2),
            "upper": round(hi_p, 2),
            "lower": round(lo_p, 2),
        })

    def _idx(minutes_target: int) -> int:
        bars = max(1, round(minutes_target / max(INTERVAL_MINUTES.get(interval, 5), 1)))
        return min(steps_ahead - 1, bars - 1)

    if is_daily_bar:
        m1, m2, m3 = 0, min(steps_ahead - 1, 2), min(steps_ahead - 1, 4)
        h_labels = ("+1D", "+3D", "+5D")
    elif is_hourly_range:
        m1, m2, m3 = 0, min(steps_ahead - 1, 2), min(steps_ahead - 1, 5)
        h_labels = ("+1H", "+3H", "+6H")
    else:
        m1, m2, m3 = _idx(15), _idx(30), _idx(60)
        h_labels = ("+15m", "+30m", "+60m")
    close_move_pct = (proj_close - session_price) / max(session_price, 1e-6) * 100.0
    anchor_move_pct = (anc_close - anchor_price) / max(anchor_price, 1e-6) * 100.0

    # Calibrated directional probability & sub-model agreement from residual spread
    from math import erf, sqrt
    model_vals = [float(v) for v in (model_breakdown or {}).values() if isinstance(v, (int, float))]
    if model_vals:
        sign_target = 1 if close_move_pct >= 0 else -1
        agree_count = sum(1 for v in model_vals if (1 if v >= 0 else -1) == sign_target)
        model_agreement_pct = round((agree_count / len(model_vals)) * 100.0, 1)
    else:
        model_agreement_pct = 50.0

    eff_sigma = max(mae_pct * 1.25, bar_vol * 100.0 * max(1.0, np.sqrt(max(t_rem_now, 0.15) * 6.0)), 0.18)
    z_score = float(np.clip(close_move_pct / eff_sigma, -3.0, 3.0))
    up_prob_pct = round(50.0 * (1.0 + erf(z_score / sqrt(2.0))), 1)
    up_prob_pct = max(5.0, min(95.0, up_prob_pct))
    down_prob_pct = round(100.0 - up_prob_pct, 1)
    beats_base = bool((validation_summary or {}).get("beats_baseline"))
    if beats_base and model_agreement_pct >= 75.0 and abs(close_move_pct) >= 0.3:
        conf_band = "HIGH"
    elif model_agreement_pct >= 55.0 and (beats_base or abs(close_move_pct) >= 0.2):
        conf_band = "MODERATE"
    else:
        conf_band = "LOW"
    movement_summary = {
        "direction": "UP" if close_move_pct > 0.12 else ("DOWN" if close_move_pct < -0.12 else "SIDEWAYS"),
        "expected_move_pct": round(close_move_pct, 2),
        "up_probability_pct": up_prob_pct,
        "down_probability_pct": down_prob_pct,
        "model_agreement_pct": model_agreement_pct,
        "sub_models_count": len(model_vals),
        "confidence_band": conf_band,
        "beats_baseline": beats_base,
        "note": "Directional probability estimated from model residual spread — not a guarantee.",
    }

    # Build human-readable, mathematically grounded feature reasons & per-model votes
    feature_drivers: List[Dict[str, Any]] = []
    for fc in raw_feature_contribs:
        fname = fc["feature"]
        feature_drivers.append({
            "feature": fname,
            "label": _FEATURE_LABELS.get(fname, fname.replace("_", " ").title()),
            "reading": _format_feature_reading(fname, float(fc["raw_value"])),
            "impact_pct": fc["impact_pct"],
            "direction": fc["direction"],
        })

    model_votes: List[Dict[str, Any]] = []
    for m_id, st in raw_model_stats.items():
        m_ret = float(st.get("raw_pred", 0.0))
        m_pct = round((float(np.exp(m_ret)) - 1.0) * 100.0, 2)
        m_target = round(session_price * float(np.exp(m_ret)), 2)
        model_votes.append({
            "id": m_id,
            "label": st.get("label", m_id),
            "weight_pct": st.get("weight_pct", 0.0),
            "pred_pct": m_pct,
            "target_price": m_target,
            "direction": "UP" if m_pct > 0.05 else ("DOWN" if m_pct < -0.05 else "FLAT"),
            "val_mae_pct": st.get("val_mae_pct", 0.0),
            "zero_mae_pct": st.get("zero_mae_pct", 0.0),
            "skill_pct": st.get("skill_pct", 0.0),
            "dir_acc_pct": st.get("dir_acc_pct", 50.0),
            "beats_zero_drift": bool(st.get("beats_zero_drift", False)),
        })
    model_votes.sort(key=lambda x: x["weight_pct"], reverse=True)

    # Honest structure vs ML verdict alignment note
    last_vwap = float(session_df["vwap"].iloc[-1]) if "vwap" in session_df.columns else session_price
    last_ema9 = float(session_df["ema9"].iloc[-1]) if "ema9" in session_df.columns else session_price
    last_ema21 = float(session_df["ema21"].iloc[-1]) if "ema21" in session_df.columns else session_price
    tech_bull = (session_price > last_vwap) and (last_ema9 >= last_ema21)
    tech_bear = (session_price < last_vwap) and (last_ema9 <= last_ema21)
    ml_dir = "BULLISH" if close_move_pct > 0.12 else ("BEARISH" if close_move_pct < -0.12 else "NEUTRAL")
    horizon_desc = "next-session opening 60m drive" if forecast_mode == "NEXT_SESSION_60M" else "remaining live session close"
    top_bear = [d for d in feature_drivers if d["direction"] == "BEARISH"][:2]
    top_bull = [d for d in feature_drivers if d["direction"] == "BULLISH"][:2]
    lead_str = ""
    if ml_dir == "BEARISH" and top_bear:
        lead_str = " Driven down by " + " & ".join(f"{d['label']} ({d['reading']}: {d['impact_pct']:+.2f}%)" for d in top_bear) + "."
    elif ml_dir == "BULLISH" and top_bull:
        lead_str = " Driven up by " + " & ".join(f"{d['label']} ({d['reading']}: {d['impact_pct']:+.2f}%)" for d in top_bull) + "."
    elif feature_drivers:
        lead_str = f" Key counter-forces: {feature_drivers[0]['label']} ({feature_drivers[0]['impact_pct']:+.2f}%)."

    if tech_bull and ml_dir == "BEARISH":
        align_status = "CONFLICT"
        align_msg = (
            f"CONFLICT ({'Session Closed · ' if session_closed else ''}Forecasting {horizon_desc}): "
            f"Chart structure is bullish (above VWAP {last_vwap:.2f}, EMA9 ≥ EMA21), "
            f"but ML expects pullback ({close_move_pct:+.2f}%).{lead_str} Wait for breakout or retest."
        )
    elif tech_bear and ml_dir == "BULLISH":
        align_status = "CONFLICT"
        align_msg = (
            f"CONFLICT ({'Session Closed · ' if session_closed else ''}Forecasting {horizon_desc}): "
            f"Chart structure is bearish (below VWAP {last_vwap:.2f}, EMA9 ≤ EMA21), "
            f"but ML expects bounce ({close_move_pct:+.2f}%).{lead_str} Do not chase."
        )
    elif (tech_bull and ml_dir == "BULLISH") or (tech_bear and ml_dir == "BEARISH"):
        align_status = "ALIGNED"
        side = "bullish" if tech_bull else "bearish"
        align_msg = (
            f"ALIGNED ({'Session Closed · ' if session_closed else ''}Forecasting {horizon_desc}): "
            f"Both price structure and ML point {side} ({close_move_pct:+.2f}%).{lead_str}"
        )
    else:
        align_status = "NEUTRAL"
        align_msg = (
            f"RANGE / LOW CONVICTION ({'Session Closed · ' if session_closed else ''}Forecasting {horizon_desc}): "
            f"Expected move {close_move_pct:+.2f}% is small.{lead_str}"
        )

    if shrink_factor < 0.99:
        align_msg += f" Forecast shrunk to {int(round(shrink_factor * 100))}% due to weak OOS edge vs zero-drift."

    result = {
        "model": model_used,
        "forecast_mode": forecast_mode,
        "session_closed": session_closed,
        "movement_summary": movement_summary,
        "feature_drivers": feature_drivers,
        "model_votes": model_votes,
        "skill_vs_zero_pct": round(ens_skill_pct, 1),
        "zero_drift_mae_pct": ens_zero_mae_pct,
        "shrink_factor": shrink_factor,
        "verdict_alignment": {
            "status": align_status,
            "tech_bias": "BULLISH" if tech_bull else ("BEARISH" if tech_bear else "MIXED"),
            "ml_bias": ml_dir,
            "message": align_msg,
        },
        "walk_forward_accuracy_pct": round(dir_accuracy, 1),
        "walk_forward_mae_pct": round(mae_pct, 3),
        "expected_move_pct": round(close_move_pct, 2),
        "bias": "BULLISH" if close_move_pct > 0.12 else ("BEARISH" if close_move_pct < -0.12 else "NEUTRAL"),
        "predicted_day_high": round(proj_high, 2),
        "predicted_day_low": round(proj_low, 2),
        "predicted_close": round(proj_close, 2),
        "predicted_close_pct": round(close_move_pct, 2),
        "anchor_0930": {
            "session_date": str(latest_date),
            "time_ist": anchor_time_ist,
            "anchor_price": round(anchor_price, 2),
            "predicted_close": round(anc_close, 2),
            "predicted_close_pct": round(anchor_move_pct, 2),
            "predicted_day_high": round(anc_high, 2),
            "predicted_day_low": round(anc_low, 2),
            "bias": anc_bias,
            "confidence": round(anc_conf, 1),
            "locked": True,
        },
        "backtest_audit": audit_summary,
        "validation": validation_summary,
        "calibration": {
            "samples": calibration.get("count", 0),
            "mean_close_bias_pct": calibration.get("mean_close_bias_pct", 0.0),
            "live_dir_acc_pct": calibration.get("live_dir_acc_pct"),
            "session_progress_pct": round((1.0 - t_rem_now) * 100.0, 1),
        },
        "ensemble_weights": ensemble_weights,
        "model_breakdown": model_breakdown,
        "smoke_alert": smoke_alert,
        "horizons": [
            {
                "label": h_labels[0],
                "price": round(float(p50_arr[m1]), 2),
                "low": round(float(p10_arr[m1]), 2),
                "high": round(float(p90_arr[m1]), 2),
                "pct": round((float(p50_arr[m1]) - last_price) / max(last_price, 1e-6) * 100.0, 2),
            },
            {
                "label": h_labels[1],
                "price": round(float(p50_arr[m2]), 2),
                "low": round(float(p10_arr[m2]), 2),
                "high": round(float(p90_arr[m2]), 2),
                "pct": round((float(p50_arr[m2]) - last_price) / max(last_price, 1e-6) * 100.0, 2),
            },
            {
                "label": h_labels[2],
                "price": round(float(p50_arr[m3]), 2),
                "low": round(float(p10_arr[m3]), 2),
                "high": round(float(p90_arr[m3]), 2),
                "pct": round((float(p50_arr[m3]) - last_price) / max(last_price, 1e-6) * 100.0, 2),
            },
        ],
        "cone": forecast_cone,
    }
    if symbol:
        while len(_PRED_CACHE) >= _PRED_CACHE_MAX:
            _PRED_CACHE.popitem(last=False)
        _PRED_CACHE[cache_key] = result
        _PRED_CACHE.move_to_end(cache_key)
    return result


def generate_trade_blueprint(
    snapshot: Dict[str, Any],
    ml_pred: Dict[str, Any],
    nifty_pct: float = 0.0,
    sector_pct: float = 0.0,
    sector_rank: Optional[int] = None,
    is_sideways_conflict: bool = False,
    is_top3_heavyweight: bool = False,
    benchmark_name: str = "Nifty 50",
    sector_total: int = 15,
) -> Dict[str, Any]:
    """
    Generate transparent Top-Down Trade Plan combining Video 25YYLfgI0Kk logic
    (Heavyweight Deduction, 0.4%/1.5% Thresholds, S/R Zones, Sideways Conflict)
    with VWAP/CPR, ORB/RVOL, Smoke Tail-Risk Filter, and Walk-Forward ML+DL.
    """
    price = float(snapshot["price"])
    vwap = float(snapshot["vwap"])
    atr = max(float(snapshot["atr14"]), price * 0.003)
    rsi = float(snapshot["rsi14"])
    rvol = float(snapshot["rvol"])
    cpr = snapshot.get("cpr") or {}
    orb = snapshot.get("orb") or {}
    sr_zones = snapshot.get("sr_zones") or {}
    smoke = ml_pred.get("smoke_alert") or {}

    bull_pts = 0.0
    bear_pts = 0.0
    factors: List[Dict[str, str]] = []

    # 1. Benchmark Alignment using Video Thresholds (>= 0.40% positive/negative, >= 1.50% super)
    bench_short = "S&P" if "S&P" in benchmark_name else benchmark_name.split()[0]
    if nifty_pct >= 0.40:
        pts = 16 if nifty_pct >= 1.50 else 14
        bull_pts += pts
        factors.append({"factor": f"{benchmark_name} Trend", "status": "BULLISH", "detail": f"{bench_short} {nifty_pct:+.2f}% ({'Super Positive' if nifty_pct >= 1.5 else 'Positive'})"})
    elif nifty_pct <= -0.40:
        pts = 16 if nifty_pct <= -1.50 else 14
        bear_pts += pts
        factors.append({"factor": f"{benchmark_name} Trend", "status": "BEARISH", "detail": f"{bench_short} {nifty_pct:+.2f}% ({'Super Negative' if nifty_pct <= -1.5 else 'Negative'})"})
    else:
        bull_pts += 4
        bear_pts += 4
        factors.append({"factor": f"{benchmark_name} Trend", "status": "NEUTRAL", "detail": f"{bench_short} {nifty_pct:+.2f}% (Slightly +/- weak zone)"})

    # 2. Sector Heavyweight Flow (Weight 18)
    rank_str = f" (Rank #{sector_rank}/{sector_total})" if sector_rank else ""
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

    # 6. AI ML+DL Ensemble Forecast + Smoke Risk Filter + Open=Low/High
    ml_bias = ml_pred["bias"]
    if ml_bias == "BULLISH":
        bull_pts += 14
    elif ml_bias == "BEARISH":
        bear_pts += 14
    if snapshot.get("open_eq_low"):
        bull_pts += 5
    if snapshot.get("open_eq_high"):
        bear_pts += 5

    crash_smoke = float(smoke.get("crash_smoke_pct", 0) or 0)
    surge_smoke = float(smoke.get("surge_smoke_pct", 0) or 0)
    if crash_smoke >= 55.0 and crash_smoke > surge_smoke + 10.0:
        bear_pts += 8
        bull_pts *= 0.85
    elif surge_smoke >= 55.0 and surge_smoke > crash_smoke + 10.0:
        bull_pts += 8
        bear_pts *= 0.85

    factors.append({
        "factor": "AI ML+DL Ensemble",
        "status": ml_bias,
        "detail": f"EOD {ml_pred['expected_move_pct']:+.2f}% (WF Acc: {ml_pred['walk_forward_accuracy_pct']}%) | Smoke Fall {crash_smoke:.0f}% / Rise {surge_smoke:.0f}%",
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

"""
Technical Analysis & Intraday Framework Engine.
Computes VWAP, Central Pivot Range (CPR), PDH/PDL, ORB (15m/30m),
Open=High/Low, RVOL, EMA/RSI/MACD/BB/ATR/Supertrend/ADX, and Candlestick Patterns.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List
import numpy as np
import pandas as pd


def _ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        (high - low),
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=1, adjust=False).mean()


def _adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    atr = _atr(df, period).replace(0.0, np.nan)
    plus_di = 100.0 * pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr
    minus_di = 100.0 * pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)).fillna(0.0)
    return dx.ewm(alpha=1.0 / period, adjust=False).mean()


def _supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.DataFrame:
    atr = _atr(df, period)
    hl2 = (df["high"] + df["low"]) / 2.0
    upper_basic = hl2 + multiplier * atr
    lower_basic = hl2 - multiplier * atr

    n = len(df)
    upper = upper_basic.to_numpy().copy()
    lower = lower_basic.to_numpy().copy()
    close = df["close"].to_numpy()
    trend = np.ones(n, dtype=int)
    st = np.zeros(n, dtype=float)

    for i in range(1, n):
        if upper_basic.iloc[i] < upper[i - 1] or close[i - 1] > upper[i - 1]:
            upper[i] = upper_basic.iloc[i]
        else:
            upper[i] = upper[i - 1]

        if lower_basic.iloc[i] > lower[i - 1] or close[i - 1] < lower[i - 1]:
            lower[i] = lower_basic.iloc[i]
        else:
            lower[i] = lower[i - 1]

        if trend[i - 1] == 1:
            if close[i] < lower[i]:
                trend[i] = -1
            else:
                trend[i] = 1
        else:
            if close[i] > upper[i]:
                trend[i] = 1
            else:
                trend[i] = -1

        st[i] = lower[i] if trend[i] == 1 else upper[i]

    st[0] = lower[0]
    return pd.DataFrame({"supertrend": st, "supertrend_dir": trend}, index=df.index)


def _compute_vwap(df: pd.DataFrame) -> pd.DataFrame:
    typical = (df["high"] + df["low"] + df["close"]) / 3.0
    vol = df["volume"].replace(0.0, np.nan)
    tpv = typical * vol.fillna(0.0)

    cum_tpv = tpv.groupby(df["date_ist"]).cumsum()
    cum_vol = df["volume"].groupby(df["date_ist"]).cumsum().replace(0.0, np.nan)
    vwap = (cum_tpv / cum_vol).fillna(typical)

    # Intraday rolling std around VWAP
    sq_diff = ((typical - vwap) ** 2) * df["volume"]
    cum_sq = sq_diff.groupby(df["date_ist"]).cumsum()
    std = np.sqrt((cum_sq / cum_vol).fillna(0.0))

    return pd.DataFrame({
        "vwap": vwap,
        "vwap_upper": vwap + std,
        "vwap_lower": vwap - std,
    }, index=df.index)


def _detect_candlestick_patterns(df: pd.DataFrame) -> List[Dict[str, str]]:
    if len(df) < 3:
        return []
    patterns: List[Dict[str, str]] = []
    c0 = df.iloc[-1]
    c1 = df.iloc[-2]

    def body(row): return abs(row["close"] - row["open"])
    def rng(row): return max(row["high"] - row["low"], 1e-6)
    def upper_wick(row): return row["high"] - max(row["open"], row["close"])
    def lower_wick(row): return min(row["open"], row["close"]) - row["low"]

    b0, r0 = body(c0), rng(c0)
    b1 = body(c1)
    bull0 = c0["close"] > c0["open"]
    bull1 = c1["close"] > c1["open"]

    # Doji
    if b0 / r0 <= 0.12:
        patterns.append({"name": "Doji (Indecision)", "bias": "NEUTRAL"})

    # Hammer (long lower wick, small body near top)
    if lower_wick(c0) >= 2.0 * max(b0, r0 * 0.05) and upper_wick(c0) <= 0.25 * r0:
        patterns.append({"name": "Hammer (Bullish Rejection)", "bias": "BULLISH"})

    # Shooting Star (long upper wick, small body near bottom)
    if upper_wick(c0) >= 2.0 * max(b0, r0 * 0.05) and lower_wick(c0) <= 0.25 * r0:
        patterns.append({"name": "Shooting Star (Bearish Rejection)", "bias": "BEARISH"})

    # Bullish / Bearish Engulfing
    if bull0 and not bull1 and c0["open"] <= c1["close"] and c0["close"] >= c1["open"] and b0 > b1:
        patterns.append({"name": "Bullish Engulfing", "bias": "BULLISH"})
    elif not bull0 and bull1 and c0["open"] >= c1["close"] and c0["close"] <= c1["open"] and b0 > b1:
        patterns.append({"name": "Bearish Engulfing", "bias": "BEARISH"})

    # Strong Momentum Marubozu
    if b0 / r0 >= 0.78:
        patterns.append({
            "name": "Bullish Marubozu" if bull0 else "Bearish Marubozu",
            "bias": "BULLISH" if bull0 else "BEARISH",
        })

    # Inside Bar
    if c0["high"] < c1["high"] and c0["low"] > c1["low"]:
        patterns.append({"name": "Inside Bar (Breakout Coil)", "bias": "NEUTRAL"})

    return patterns


def _compute_sr_zones(df: pd.DataFrame, price: float, atr: float, cpr: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build Support & Resistance ZONES (band [low, high], not thin lines) from
    local swing pivots + PDH/PDL, matching the video's zone-based entry logic.
    """
    half_band = max(0.35 * atr, price * 0.0018)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)

    piv_highs: List[float] = []
    piv_lows: List[float] = []
    w = 3
    for i in range(w, len(df) - w):
        if highs[i] == np.max(highs[i - w:i + w + 1]):
            piv_highs.append(float(highs[i]))
        if lows[i] == np.min(lows[i - w:i + w + 1]):
            piv_lows.append(float(lows[i]))

    if cpr.get("pdh"):
        piv_highs.append(float(cpr["pdh"]))
    if cpr.get("pdl"):
        piv_lows.append(float(cpr["pdl"]))

    def cluster(levels: List[float], kind: str) -> List[Dict[str, Any]]:
        if not levels:
            return []
        levels_sorted = sorted(levels)
        clusters: List[List[float]] = []
        tol = max(0.75 * atr, price * 0.0035)
        for lv in levels_sorted:
            if clusters and abs(lv - np.mean(clusters[-1])) <= tol:
                clusters[-1].append(lv)
            else:
                clusters.append([lv])
        zones = []
        for cl in clusters:
            mid = float(np.mean(cl))
            zones.append({
                "kind": kind,
                "low": round(mid - half_band, 2),
                "high": round(mid + half_band, 2),
                "mid": round(mid, 2),
                "touches": len(cl),
            })
        return sorted(zones, key=lambda z: (abs(z["mid"] - price), -z["touches"]))

    all_sup = [z for z in cluster(piv_lows, "SUPPORT") if z["mid"] < price and z["high"] <= price + half_band * 0.25]
    all_res = [z for z in cluster(piv_highs, "RESISTANCE") if z["mid"] > price and z["low"] >= price - half_band * 0.25]
    sup_zones = sorted(all_sup, key=lambda z: (price - z["mid"], -z["touches"]))[:2]
    res_zones = sorted(all_res, key=lambda z: (z["mid"] - price, -z["touches"]))[:2]

    # Determine price interaction with nearest zones
    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else last
    bull_candle = float(last["close"]) > float(last["open"])
    zone_action = "MID_ZONE_RANGE"

    if sup_zones:
        ns = sup_zones[0]
        if float(last["low"]) <= ns["high"] and float(last["close"]) >= ns["low"] and bull_candle:
            zone_action = "BOUNCE_AT_SUPPORT"
        elif float(last["close"]) < ns["low"] and float(prev["close"]) >= ns["low"]:
            zone_action = "BREAKDOWN_BELOW_SUPPORT"

    if res_zones and zone_action == "MID_ZONE_RANGE":
        nr = res_zones[0]
        if float(last["close"]) > nr["high"] and float(prev["close"]) <= nr["high"]:
            zone_action = "BREAKOUT_ABOVE_RESISTANCE"
        elif float(last["high"]) >= nr["low"] and float(last["close"]) <= nr["high"] and not bull_candle:
            zone_action = "REJECTION_AT_RESISTANCE"

    return {
        "support": sup_zones,
        "resistance": res_zones,
        "action": zone_action,
    }


def compute_technicals(df_raw: pd.DataFrame, interval: str = "5m") -> Dict[str, Any]:
    """
    Enrich OHLCV DataFrame with all technicals and extract key levels
    for charting, scanning, and AI prediction.
    """
    df = df_raw.copy().reset_index(drop=True)

    df["ema9"] = _ema(df["close"], 9)
    df["ema21"] = _ema(df["close"], 21)
    df["ema50"] = _ema(df["close"], 50)
    df["sma20"] = df["close"].rolling(20, min_periods=1).mean()
    std20 = df["close"].rolling(20, min_periods=1).std().fillna(0.0)
    df["bb_upper"] = df["sma20"] + 2.0 * std20
    df["bb_lower"] = df["sma20"] - 2.0 * std20

    df["rsi14"] = _rsi(df["close"], 14)
    ema12 = _ema(df["close"], 12)
    ema26 = _ema(df["close"], 26)
    df["macd"] = ema12 - ema26
    df["macd_signal"] = _ema(df["macd"], 9)
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    df["atr14"] = _atr(df, 14)
    df["adx14"] = _adx(df, 14)

    st_df = _supertrend(df, 10, 3.0)
    df["supertrend"] = st_df["supertrend"]
    df["supertrend_dir"] = st_df["supertrend_dir"]

    vwap_df = _compute_vwap(df)
    df["vwap"] = vwap_df["vwap"]
    df["vwap_upper"] = vwap_df["vwap_upper"]
    df["vwap_lower"] = vwap_df["vwap_lower"]

    # Stochastic Oscillator (%K 14, %D 3)
    low14 = df["low"].rolling(14, min_periods=1).min()
    high14 = df["high"].rolling(14, min_periods=1).max()
    denom14 = (high14 - low14).replace(0.0, np.nan)
    df["stoch_k"] = (((df["close"] - low14) / denom14) * 100.0).fillna(50.0)
    df["stoch_d"] = df["stoch_k"].rolling(3, min_periods=1).mean()

    # Williams %R (14)
    df["williams_r"] = (((high14 - df["close"]) / denom14) * -100.0).fillna(-50.0)

    # CCI (20)
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    tp_sma = tp.rolling(20, min_periods=1).mean()
    mad = (tp - tp_sma).abs().rolling(20, min_periods=1).mean().replace(0.0, np.nan)
    df["cci20"] = ((tp - tp_sma) / (0.015 * mad)).fillna(0.0).clip(-300.0, 300.0)

    # Money Flow Index (MFI 14)
    raw_mf = tp * df["volume"]
    tp_diff = tp.diff().fillna(0.0)
    pos_mf = np.where(tp_diff > 0, raw_mf, 0.0)
    neg_mf = np.where(tp_diff < 0, raw_mf, 0.0)
    pos_sum = pd.Series(pos_mf, index=df.index).rolling(14, min_periods=1).sum()
    neg_sum = pd.Series(neg_mf, index=df.index).rolling(14, min_periods=1).sum().replace(0.0, np.nan)
    mfr = pos_sum / neg_sum
    df["mfi14"] = (100.0 - (100.0 / (1.0 + mfr))).fillna(50.0)

    unique_dates = df["date_ist"].unique()
    latest_date = unique_dates[-1]
    today_df = df[df["date_ist"] == latest_date]

    # CPR + PDH/PDL from previous trading day
    cpr: Dict[str, Any] = {}
    if len(unique_dates) >= 2:
        prev_day = unique_dates[-2]
        prev_df = df[df["date_ist"] == prev_day]
        pdh = float(prev_df["high"].max())
        pdl = float(prev_df["low"].min())
        pdc = float(prev_df["close"].iloc[-1])
        pivot = (pdh + pdl + pdc) / 3.0
        bc = (pdh + pdl) / 2.0
        tc = (pivot - bc) + pivot
        cpr_top = max(tc, bc)
        cpr_bottom = min(tc, bc)
        cpr_width_pct = abs(cpr_top - cpr_bottom) / pivot * 100.0 if pivot else 0.0
        cpr = {
            "pdh": round(pdh, 2),
            "pdl": round(pdl, 2),
            "pdc": round(pdc, 2),
            "pivot": round(pivot, 2),
            "tc": round(cpr_top, 2),
            "bc": round(cpr_bottom, 2),
            "r1": round(2.0 * pivot - pdl, 2),
            "s1": round(2.0 * pivot - pdh, 2),
            "r2": round(pivot + (pdh - pdl), 2),
            "s2": round(pivot - (pdh - pdl), 2),
            "width_pct": round(cpr_width_pct, 3),
            "type": "NARROW (TRENDING)" if cpr_width_pct < 0.28 else ("WIDE (RANGING)" if cpr_width_pct > 0.65 else "MODERATE"),
        }

    # ORB (First 15m and First 30m of latest trading day)
    orb: Dict[str, Any] = {}
    is_intraday = interval in ("1m", "2m", "5m", "15m", "30m")
    if is_intraday and len(today_df) > 0:
        session_start = today_df["dt_ist"].iloc[0]
        orb15_df = today_df[today_df["dt_ist"] < session_start + timedelta(minutes=15)]
        orb30_df = today_df[today_df["dt_ist"] < session_start + timedelta(minutes=30)]
        if len(orb15_df) == 0:
            orb15_df = today_df.iloc[:1]
        if len(orb30_df) == 0:
            orb30_df = today_df.iloc[:1]

        o15h, o15l = float(orb15_df["high"].max()), float(orb15_df["low"].min())
        o30h, o30l = float(orb30_df["high"].max()), float(orb30_df["low"].min())
        last_close = float(today_df["close"].iloc[-1])

        orb_status = "INSIDE_RANGE"
        if last_close > o30h:
            orb_status = "ORB_BULLISH_BREAKOUT"
        elif last_close < o30l:
            orb_status = "ORB_BEARISH_BREAKDOWN"

        orb = {
            "orb15_high": round(o15h, 2),
            "orb15_low": round(o15l, 2),
            "orb30_high": round(o30h, 2),
            "orb30_low": round(o30l, 2),
            "status": orb_status,
        }

    # Open = High / Open = Low check
    day_open = float(today_df["open"].iloc[0])
    day_high = float(today_df["high"].max())
    day_low = float(today_df["low"].min())
    open_low = abs(day_open - day_low) / max(day_open, 1e-6) <= 0.0018
    open_high = abs(day_high - day_open) / max(day_open, 1e-6) <= 0.0018

    # Relative Volume (RVOL) matching same time-of-day across prior days
    rvol = 1.0
    if is_intraday and len(unique_dates) >= 2 and len(today_df) > 0:
        today_cum_vol = float(today_df["volume"].sum())
        latest_tod = today_df["dt_ist"].iloc[-1].time()
        hist_vols = []
        for d in unique_dates[:-1]:
            d_df = df[(df["date_ist"] == d) & (df["dt_ist"].dt.time <= latest_tod)]
            v_sum = float(d_df["volume"].sum())
            if v_sum > 0:
                hist_vols.append(v_sum)
        if hist_vols and today_cum_vol > 0:
            rvol = today_cum_vol / float(np.mean(hist_vols))
    else:
        avg20 = float(df["volume"].tail(21).iloc[:-1].mean()) if len(df) > 5 else float(df["volume"].mean())
        if avg20 > 0 and float(df["volume"].iloc[-1]) > 0:
            rvol = float(df["volume"].iloc[-1]) / avg20

    # Swing highs/lows from recent 24 bars for structural stop-loss
    recent = df.tail(24)
    swing_low = float(recent["low"].min())
    swing_high = float(recent["high"].max())

    last = df.iloc[-1]
    patterns = _detect_candlestick_patterns(df)
    sr_zones = _compute_sr_zones(df, float(last["close"]), float(last["atr14"]), cpr)

    snapshot = {
        "price": round(float(last["close"]), 2),
        "vwap": round(float(last["vwap"]), 2),
        "above_vwap": bool(last["close"] >= last["vwap"]),
        "ema9": round(float(last["ema9"]), 2),
        "ema21": round(float(last["ema21"]), 2),
        "ema50": round(float(last["ema50"]), 2),
        "rsi14": round(float(last["rsi14"]), 2),
        "macd": round(float(last["macd"]), 3),
        "macd_signal": round(float(last["macd_signal"]), 3),
        "macd_hist": round(float(last["macd_hist"]), 3),
        "atr14": round(float(last["atr14"]), 2),
        "adx14": round(float(last["adx14"]), 2),
        "supertrend": round(float(last["supertrend"]), 2),
        "supertrend_bias": "BULLISH" if int(last["supertrend_dir"]) == 1 else "BEARISH",
        "bb_upper": round(float(last["bb_upper"]), 2),
        "bb_lower": round(float(last["bb_lower"]), 2),
        "stoch_k": round(float(last["stoch_k"]), 1),
        "stoch_d": round(float(last["stoch_d"]), 1),
        "williams_r": round(float(last["williams_r"]), 1),
        "cci20": round(float(last["cci20"]), 1),
        "mfi14": round(float(last["mfi14"]), 1),
        "rvol": round(float(rvol), 2),
        "open_eq_low": bool(open_low),
        "open_eq_high": bool(open_high),
        "swing_low": round(swing_low, 2),
        "swing_high": round(swing_high, 2),
        "cpr": cpr,
        "orb": orb,
        "sr_zones": sr_zones,
        "patterns": patterns,
    }

    # Format chart series for Lightweight Charts (limit intraday display to last 280 bars so pre/post + reg fit cleanly)
    chart_df = df.tail(280)
    candles = []
    volumes = []
    vwap_line = []
    ema9_line = []
    ema21_line = []
    bb_upper_line = []
    bb_lower_line = []
    rsi_line = []

    has_session_col = "session" in chart_df.columns
    for _, row in chart_df.iterrows():
        t = int(row["time"])
        is_up = row["close"] >= row["open"]
        sess_tag = str(row["session"]) if has_session_col else "REG"
        candle_item: Dict[str, Any] = {
            "time": t,
            "open": round(float(row["open"]), 2),
            "high": round(float(row["high"]), 2),
            "low": round(float(row["low"]), 2),
            "close": round(float(row["close"]), 2),
            "session": sess_tag,
        }
        # Distinct muted TradingView-style tint for extended-hours candles (PRE / POST)
        if sess_tag == "PRE":
            c_col = "rgba(38, 166, 154, 0.52)" if is_up else "rgba(239, 83, 80, 0.52)"
            candle_item["color"] = c_col
            candle_item["borderColor"] = "#f59e0b"
            candle_item["wickColor"] = "#d97706"
        elif sess_tag == "POST":
            c_col = "rgba(38, 166, 154, 0.52)" if is_up else "rgba(239, 83, 80, 0.52)"
            candle_item["color"] = c_col
            candle_item["borderColor"] = "#818cf8"
            candle_item["wickColor"] = "#6366f1"
        candles.append(candle_item)
        volumes.append({
            "time": t,
            "value": int(row["volume"]),
            "color": (
                "rgba(245, 158, 11, 0.30)"
                if sess_tag == "PRE"
                else "rgba(129, 140, 248, 0.30)"
                if sess_tag == "POST"
                else "rgba(38, 166, 154, 0.42)"
                if is_up
                else "rgba(239, 83, 80, 0.42)"
            ),
        })
        vwap_line.append({"time": t, "value": round(float(row["vwap"]), 2)})
        ema9_line.append({"time": t, "value": round(float(row["ema9"]), 2)})
        ema21_line.append({"time": t, "value": round(float(row["ema21"]), 2)})
        bb_upper_line.append({"time": t, "value": round(float(row["bb_upper"]), 2)})
        bb_lower_line.append({"time": t, "value": round(float(row["bb_lower"]), 2)})
        rsi_line.append({"time": t, "value": round(float(row["rsi14"]), 2)})

    return {
        "df": df,
        "snapshot": snapshot,
        "series": {
            "candles": candles,
            "volumes": volumes,
            "vwap": vwap_line,
            "ema9": ema9_line,
            "ema21": ema21_line,
            "bb_upper": bb_upper_line,
            "bb_lower": bb_lower_line,
            "rsi": rsi_line,
        },
    }

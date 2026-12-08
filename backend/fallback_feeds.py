"""
Live Secondary Market Data Engines (Google Finance & Delta Exchange India).
Automatically supplies real exchange OHLCV candles and live quotes whenever
Yahoo Finance endpoints are rate-limited, timing out, or blocked.
Zero synthetic/mock prices — 100% live exchange data.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import pandas as pd
from curl_cffi import requests as cffi_requests

from .sectors import SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))
_BLOCK_RE = re.compile(r"AF_initDataCallback\(\{key:\s*'(ds:\d+)'.*?data:(.*?),\s*sideChannel:", re.S)
_MC_CHART_CIRCUIT_UNTIL: float = 0.0
_NSE_CHART_CIRCUIT_UNTIL: float = 0.0
_CG_CHART_CIRCUIT_UNTIL: float = 0.0

_GF_INDEX_MAP = {
    "^NSEI": ["NIFTY_50:INDEXNSE"],
    "^NSEBANK": ["NIFTY_BANK:INDEXNSE"],
    "^BSESN": ["SENSEX:INDEXBOM"],
    "^INDIAVIX": ["INDIA_VIX:INDEXNSE"],
    "^GSPC": [".INX:INDEXSP"],
    "^IXIC": [".IXIC:INDEXNASDAQ"],
    "^DJI": [".DJI:INDEXDJX"],
    "USDINR=X": ["USD-INR"],
    "BTC-USD": ["BTC-USD"],
    "ETH-USD": ["ETH-USD"],
    "SOL-USD": ["SOL-USD"],
}

_NYSE_COMMON = {
    "JPM", "V", "MA", "WMT", "XOM", "JNJ", "PG", "UNH", "HD", "DIS",
    "BAC", "KO", "CRM", "ORCL", "LLY", "BRK-B", "BA", "NKE", "CVX", "GS",
}


def to_google_finance_candidates(symbol: str) -> List[str]:
    s = symbol.upper().strip()
    if s in _GF_INDEX_MAP:
        return _GF_INDEX_MAP[s]
    if s.endswith(".NS"):
        return [f"{s[:-3]}:NSE", f"{s[:-3]}:BOM"]
    if s.endswith(".BO"):
        return [f"{s[:-3]}:BOM", f"{s[:-3]}:NSE"]
    if s in _NYSE_COMMON:
        return [f"{s}:NYSE", f"{s}:NASDAQ"]
    if "=" in s or s.startswith("^"):
        return []
    return [f"{s}:NASDAQ", f"{s}:NYSE"]


def _parse_gf_blocks(html: str, gf_ticker: str) -> Tuple[Optional[Dict[str, Any]], List[Tuple[int, float, float]]]:
    quote_info: Optional[Dict[str, Any]] = None
    series_pts: List[Tuple[int, float, float]] = []

    for _key, raw_json in _BLOCK_RE.findall(html):
        try:
            data = json.loads(raw_json)
        except Exception:
            continue
        if not isinstance(data, list) or not data or not isinstance(data[0], list) or not data[0]:
            continue
        inner = data[0][0]
        if not isinstance(inner, list):
            continue

        # 1. Quote block match
        if quote_info is None and len(inner) >= 16 and isinstance(inner[13], str) and inner[13].upper() == gf_ticker.upper():
            try:
                price = float(inner[6])
                prev_close = float(inner[15]) if inner[15] is not None else price
                day_open = float(inner[2]) if inner[2] is not None else price
                day_low = float(inner[4]) if inner[4] is not None else price
                day_high = float(inner[5]) if inner[5] is not None else price
                vol = float(inner[17]) if len(inner) > 17 and inner[17] is not None else 0.0
                quote_info = {
                    "price": price,
                    "prev_close": prev_close,
                    "day_open": day_open,
                    "day_low": day_low,
                    "day_high": day_high,
                    "change": float(inner[8]) if inner[8] is not None else (price - prev_close),
                    "pct_change": float(inner[10]) if inner[10] is not None else ((price - prev_close) / max(prev_close, 1e-6) * 100.0),
                    "currency": str(inner[12] or "INR"),
                    "name": str(inner[14] or gf_ticker),
                    "volume": vol,
                }
            except Exception:
                pass

        # 2. Time-series block match
        if not series_pts and len(inner) >= 4 and isinstance(inner[3], list) and inner[3]:
            try:
                pts_raw = inner[3][0][1]
                if isinstance(pts_raw, list) and pts_raw and isinstance(pts_raw[0], list):
                    parsed: List[Tuple[int, float, float]] = []
                    for pt in pts_raw:
                        t_arr = pt[0]
                        val_arr = pt[1]
                        if not (isinstance(t_arr, list) and len(t_arr) >= 3 and isinstance(val_arr, list) and val_arr):
                            continue
                        yr = int(t_arr[0])
                        mo = int(t_arr[1])
                        dy = int(t_arr[2])
                        hr = int(t_arr[3]) if len(t_arr) > 3 and t_arr[3] is not None else 9
                        mn = int(t_arr[4]) if len(t_arr) > 4 and t_arr[4] is not None else 15
                        sc = int(t_arr[5]) if len(t_arr) > 5 and t_arr[5] is not None else 0
                        tz_sec = int(t_arr[7][0]) if len(t_arr) > 7 and isinstance(t_arr[7], list) and t_arr[7] else 19800
                        dt = datetime(yr, mo, dy, hr, mn, sc, tzinfo=timezone(timedelta(seconds=tz_sec)))
                        px = float(val_arr[0])
                        v = float(pt[2]) if len(pt) > 2 and pt[2] is not None else 0.0
                        parsed.append((int(dt.timestamp()), px, v))
                    if parsed:
                        series_pts = parsed
            except Exception:
                pass

    return quote_info, series_pts


def _fetch_gf_page(gf_ticker: str, window: str = "") -> Tuple[Optional[Dict[str, Any]], List[Tuple[int, float, float]]]:
    url = f"https://www.google.com/finance/quote/{gf_ticker}" + (f"?window={window}" if window else "")
    r = cffi_requests.get(url, impersonate="chrome", timeout=5)
    if r.status_code != 200:
        return None, []
    return _parse_gf_blocks(r.text, gf_ticker)


def _resample_points_to_ohlcv(
    pts: List[Tuple[int, float, float]],
    interval: str,
    day_open: Optional[float] = None,
    day_high: Optional[float] = None,
    day_low: Optional[float] = None,
) -> pd.DataFrame:
    interval_sec_map = {"1m": 60, "2m": 120, "5m": 300, "15m": 900, "30m": 1800, "60m": 3600, "1h": 3600, "1d": 86400}
    step = interval_sec_map.get(interval, 300)

    df_pts = pd.DataFrame(pts, columns=["time", "price", "volume"]).sort_values("time")
    if interval == "1d":
        df_pts["bucket"] = pd.to_datetime(df_pts["time"], unit="s", utc=True).dt.tz_convert(IST).dt.date
        grouped = df_pts.groupby("bucket", sort=True)
        rows = []
        for _d, g in grouped:
            rows.append({
                "time": int(g["time"].iloc[-1]),
                "open": float(g["price"].iloc[0]),
                "high": float(g["price"].max()),
                "low": float(g["price"].min()),
                "close": float(g["price"].iloc[-1]),
                "volume": float(g["volume"].sum()),
            })
        out = pd.DataFrame(rows)
    else:
        df_pts["bucket"] = (df_pts["time"] // step) * step
        grouped = df_pts.groupby("bucket", sort=True)
        rows = []
        for b, g in grouped:
            rows.append({
                "time": int(b),
                "open": float(g["price"].iloc[0]),
                "high": float(g["price"].max()),
                "low": float(g["price"].min()),
                "close": float(g["price"].iloc[-1]),
                "volume": float(g["volume"].sum()),
            })
        out = pd.DataFrame(rows)

    out["dt_ist"] = pd.to_datetime(out["time"], unit="s", utc=True).dt.tz_convert(IST)
    out["date_ist"] = out["dt_ist"].dt.date

    # Ensure latest day reflects true exchange open/high/low if available
    if len(out) > 0:
        latest_d = out["date_ist"].iloc[-1]
        today_idx = out.index[out["date_ist"] == latest_d]
        if len(today_idx) > 0:
            if day_open and day_open > 0:
                out.loc[today_idx[0], "open"] = day_open
                out.loc[today_idx[0], "high"] = max(float(out.loc[today_idx[0], "high"]), day_open)
                out.loc[today_idx[0], "low"] = min(float(out.loc[today_idx[0], "low"]), day_open)
            if day_high and day_high > float(out.loc[today_idx, "high"].max()):
                out.loc[today_idx[-1], "high"] = day_high
            if day_low and 0 < day_low < float(out.loc[today_idx, "low"].min()):
                out.loc[today_idx[-1], "low"] = day_low
    return out


def fetch_delta_crypto_chart(symbol: str, interval: str = "5m") -> Optional[Dict[str, Any]]:
    """Fetch real live OHLCV candles from Delta Exchange India for BTC-USD / ETH-USD / SOL-USD / XRP-USD."""
    sym_map = {"BTC-USD": "BTCUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD", "XRP-USD": "XRPUSD"}
    delta_sym = sym_map.get(symbol.upper())
    if not delta_sym:
        return None

    res_map = {"1m": "1m", "2m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "60m": "1h", "1h": "1h", "1d": "1d"}
    resolution = res_map.get(interval, "5m")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    span_sec = 86400 * 60 if resolution == "1d" else (86400 * 5 if resolution in ("1m", "3m", "5m") else 86400 * 14)

    r = cffi_requests.get(
        f"https://api.india.delta.exchange/v2/history/candles?resolution={resolution}&symbol={delta_sym}&start={now_ts - span_sec}&end={now_ts}",
        impersonate="chrome",
        timeout=7,
    )
    if r.status_code != 200:
        return None
    raw = r.json().get("result") or []
    if not raw:
        return None

    rows = [
        {
            "time": int(c["time"]),
            "open": float(c["open"]),
            "high": float(c["high"]),
            "low": float(c["low"]),
            "close": float(c["close"]),
            "volume": float(c.get("volume", 0) or 0),
        }
        for c in raw
        if None not in (c.get("time"), c.get("open"), c.get("high"), c.get("low"), c.get("close"))
    ]
    if not rows:
        return None
    df = pd.DataFrame(rows).sort_values("time").reset_index(drop=True)
    df["dt_ist"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(IST)
    df["date_ist"] = df["dt_ist"].dt.date

    unique_dates = df["date_ist"].unique()
    latest_date = unique_dates[-1]
    today_df = df[df["date_ist"] == latest_date]
    prev_close = float(df[df["date_ist"] == unique_dates[-2]]["close"].iloc[-1]) if len(unique_dates) >= 2 else float(df["open"].iloc[0])
    live_price = float(df["close"].iloc[-1])
    change = live_price - prev_close
    pct_change = (change / prev_close * 100.0) if prev_close else 0.0
    reg_time = int(df["time"].iloc[-1])
    meta = SYMBOL_LOOKUP.get(symbol, {})

    return {
        "symbol": symbol,
        "source": "Delta Exchange India",
        "name": meta.get("name", f"{delta_sym} Perpetual"),
        "currency": "USD",
        "exchange": "Delta Exchange India",
        "sector_id": meta.get("sector_id", "global"),
        "sector_name": meta.get("sector_name", "Crypto Derivatives"),
        "interval": interval,
        "range": "delta",
        "price": round(live_price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "pct_change": round(pct_change, 2),
        "day_open": round(float(today_df["open"].iloc[0]), 2),
        "day_high": round(float(today_df["high"].max()), 2),
        "day_low": round(float(today_df["low"].min()), 2),
        "day_volume": int(today_df["volume"].sum()),
        "week52_high": None,
        "week52_low": None,
        "last_trade_epoch": reg_time,
        "last_trade_ist": datetime.fromtimestamp(reg_time, tz=IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "df": df,
    }


def fetch_google_finance_chart(symbol: str, interval: str = "5m") -> Optional[Dict[str, Any]]:
    """Fetch live intraday & multi-day chart data from Google Finance."""
    candidates = to_google_finance_candidates(symbol)
    if not candidates:
        return None

    quote_info: Optional[Dict[str, Any]] = None
    pts_1d: List[Tuple[int, float, float]] = []
    pts_1m: List[Tuple[int, float, float]] = []
    used_gf = ""

    for gf_t in candidates:
        try:
            q1, p1 = _fetch_gf_page(gf_t, "")
            if q1 and p1:
                quote_info = q1
                pts_1d = p1
                used_gf = gf_t
                break
        except Exception:
            continue

    if not quote_info or not pts_1d:
        return None

    # Fetch 1M daily history for multi-day CPR / PDH / PDL context
    try:
        _, pts_1m = _fetch_gf_page(used_gf, "1M")
    except Exception:
        pts_1m = []

    if interval == "1d" and pts_1m:
        df = _resample_points_to_ohlcv(pts_1m, "1d", quote_info["day_open"], quote_info["day_high"], quote_info["day_low"])
    else:
        df_intra = _resample_points_to_ohlcv(pts_1d, interval, quote_info["day_open"], quote_info["day_high"], quote_info["day_low"])
        if pts_1m and len(df_intra) > 0:
            first_intra_date = df_intra["date_ist"].iloc[0]
            df_daily_prior = _resample_points_to_ohlcv(pts_1m, "1d")
            df_daily_prior = df_daily_prior[df_daily_prior["date_ist"] < first_intra_date]
            if len(df_daily_prior) > 0:
                df = pd.concat([df_daily_prior, df_intra], ignore_index=True)
            else:
                df = df_intra
        else:
            df = df_intra

    if len(df) == 0:
        return None

    lookup_meta = SYMBOL_LOOKUP.get(symbol, {})
    reg_time = int(df["time"].iloc[-1])
    exch = used_gf.split(":")[-1] if ":" in used_gf else "MARKET"

    return {
        "symbol": symbol,
        "source": "Google Finance",
        "name": quote_info["name"] or lookup_meta.get("name") or symbol,
        "currency": quote_info["currency"],
        "exchange": exch,
        "sector_id": lookup_meta.get("sector_id", "custom"),
        "sector_name": lookup_meta.get("sector_name", "Market Equity"),
        "interval": interval,
        "range": "gf_1d_1m",
        "price": round(float(quote_info["price"]), 2),
        "prev_close": round(float(quote_info["prev_close"]), 2),
        "change": round(float(quote_info["change"]), 2),
        "pct_change": round(float(quote_info["pct_change"]), 2),
        "day_open": round(float(quote_info["day_open"]), 2),
        "day_high": round(float(quote_info["day_high"]), 2),
        "day_low": round(float(quote_info["day_low"]), 2),
        "day_volume": int(quote_info["volume"] or df["volume"].sum()),
        "week52_high": None,
        "week52_low": None,
        "last_trade_epoch": reg_time,
        "last_trade_ist": datetime.fromtimestamp(reg_time, tz=IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "df": df,
    }


def fetch_google_finance_quotes_batch(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Fetch live quotes concurrently from Google Finance as fallback when Yahoo Spark is unreachable."""
    def _one(sym: str) -> Optional[Dict[str, Any]]:
        for gf_t in to_google_finance_candidates(sym):
            try:
                q, pts = _fetch_gf_page(gf_t, "")
                if q:
                    hi = float(q["day_high"] or q["price"])
                    lo = float(q["day_low"] or q["price"])
                    rng_pct = ((hi - lo) / lo * 100.0) if lo > 0 else 0.0
                    meta = SYMBOL_LOOKUP.get(sym, {})
                    last_ts = pts[-1][0] if pts else int(datetime.now(IST).timestamp())
                    spark = [round(p[1], 2) for p in pts[-25:]] if pts else [round(float(q["price"]), 2)]
                    return {
                        "symbol": sym,
                        "name": meta.get("name", q["name"]),
                        "sector_id": meta.get("sector_id", "global"),
                        "sector_name": meta.get("sector_name", "Global / Index"),
                        "sector_share": meta.get("sector_share", 0.0),
                        "nifty50": meta.get("nifty50", False),
                        "price": round(float(q["price"]), 2),
                        "prev_close": round(float(q["prev_close"]), 2),
                        "change": round(float(q["change"]), 2),
                        "pct_change": round(float(q["pct_change"]), 2),
                        "day_open": round(float(q["day_open"]), 2),
                        "day_high": round(hi, 2),
                        "day_low": round(lo, 2),
                        "intraday_range_pct": round(rng_pct, 2),
                        "last_trade_epoch": int(last_ts),
                        "last_trade_ist": datetime.fromtimestamp(last_ts, tz=IST).strftime("%Y-%m-%d %H:%M IST"),
                        "sparkline": spark,
                    }
            except Exception:
                continue
        return None

    out: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=18) as pool:
        for res in pool.map(_one, symbols):
            if res:
                out[res["symbol"]] = res
    return out


def _finalize_ohlcv_payload(
    symbol: str,
    df: pd.DataFrame,
    interval: str,
    source: str,
    range_tag: str,
    currency: str = "INR",
    exchange: str = "NSE",
    prev_close_override: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    if df is None or len(df) == 0:
        return None
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    if "dt_ist" not in df.columns:
        df["dt_ist"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(IST)
    if "date_ist" not in df.columns:
        df["date_ist"] = df["dt_ist"].dt.date

    unique_dates = df["date_ist"].unique()
    latest_date = unique_dates[-1]
    today_df = df[df["date_ist"] == latest_date]
    live_price = float(df["close"].iloc[-1])
    if prev_close_override is not None and prev_close_override > 0:
        prev_close = float(prev_close_override)
    elif len(unique_dates) >= 2:
        prev_close = float(df[df["date_ist"] == unique_dates[-2]]["close"].iloc[-1])
    else:
        prev_close = float(df["open"].iloc[0])

    change = live_price - prev_close
    pct_change = (change / prev_close * 100.0) if prev_close else 0.0
    reg_time = int(df["time"].iloc[-1])
    meta = SYMBOL_LOOKUP.get(symbol, {})
    return {
        "symbol": symbol,
        "source": source,
        "name": meta.get("name") or symbol,
        "currency": currency,
        "exchange": exchange,
        "sector_id": meta.get("sector_id", "custom"),
        "sector_name": meta.get("sector_name", "Market Equity"),
        "interval": interval,
        "range": range_tag,
        "price": round(live_price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "pct_change": round(pct_change, 2),
        "day_open": round(float(today_df["open"].iloc[0]), 2),
        "day_high": round(float(today_df["high"].max()), 2),
        "day_low": round(float(today_df["low"].min()), 2),
        "day_volume": int(today_df["volume"].sum()),
        "week52_high": round(float(df["high"].max()), 2),
        "week52_low": round(float(df["low"].min()), 2),
        "last_trade_epoch": reg_time,
        "last_trade_ist": datetime.fromtimestamp(reg_time, tz=IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "df": df,
    }


def fetch_moneycontrol_chart(symbol: str, interval: str = "5m") -> Optional[Dict[str, Any]]:
    """Fetch live OHLCV candles from Moneycontrol TechCharts UDF API (Indian indices & NSE stocks)."""
    global _MC_CHART_CIRCUIT_UNTIL
    if time.time() < _MC_CHART_CIRCUIT_UNTIL:
        return None

    s = symbol.upper().strip()
    idx_map = {"^NSEI": "in;NSX", "^NSEBANK": "in;nbx", "^BSESN": "in;SEN", "^CNXIT": "in;cnxit"}
    if s in idx_map:
        kind = "index"
        mc_sym = idx_map[s]
    elif s.endswith(".NS") or s.endswith(".BO"):
        kind = "stock"
        mc_sym = s.replace(".NS", "").replace(".BO", "")
    else:
        return None

    res_map = {"1m": "1", "2m": "3", "5m": "5", "15m": "15", "30m": "30", "60m": "60", "1h": "60", "1d": "1D"}
    resolution = res_map.get(interval, "5")
    to_ts = int(time.time())
    from_ts = to_ts - (86400 * 365 if resolution == "1D" else 86400 * 21)
    url = (
        f"https://priceapi.moneycontrol.com/techCharts/indianMarket/{kind}/history"
        f"?symbol={quote(mc_sym, safe='')}&resolution={resolution}&from={from_ts}&to={to_ts}&countback=500&currencyCode=INR"
    )
    try:
        r = cffi_requests.get(
            url,
            impersonate="chrome",
            headers={"Referer": "https://www.moneycontrol.com/", "Accept": "application/json"},
            timeout=4,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        if data.get("s") != "ok":
            return None
        ts = data.get("t") or []
        os_arr = data.get("o") or []
        hs_arr = data.get("h") or []
        ls_arr = data.get("l") or []
        cs_arr = data.get("c") or []
        vs_arr = data.get("v") or [0.0] * len(ts)
        rows = [
            {
                "time": int(t),
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": float(v or 0.0),
            }
            for t, o, h, l, c, v in zip(ts, os_arr, hs_arr, ls_arr, cs_arr, vs_arr)
            if None not in (t, o, h, l, c)
        ]
        if not rows:
            return None
        df = pd.DataFrame(rows)
        return _finalize_ohlcv_payload(
            symbol=symbol,
            df=df,
            interval=interval,
            source="Moneycontrol TechCharts",
            range_tag=f"mc_{resolution}",
            currency="INR",
            exchange="BSE" if s.endswith(".BO") or s == "^BSESN" else "NSE",
        )
    except Exception:
        _MC_CHART_CIRCUIT_UNTIL = time.time() + 60.0
        return None


def fetch_nse_india_chart(symbol: str, interval: str = "5m") -> Optional[Dict[str, Any]]:
    """Fetch official NSE India intraday chart series as live exchange fallback."""
    global _NSE_CHART_CIRCUIT_UNTIL
    if time.time() < _NSE_CHART_CIRCUIT_UNTIL:
        return None

    s = symbol.upper().strip()
    nse_idx_map = {
        "^NSEI": "NIFTY 50",
        "^NSEBANK": "NIFTY BANK",
        "^INDIAVIX": "INDIA VIX",
        "^CNXIT": "NIFTY IT",
    }
    if s in nse_idx_map:
        index_param = nse_idx_map[s]
        is_idx = True
    elif s.endswith(".NS"):
        index_param = f"{s[:-3]}EQN"
        is_idx = False
    else:
        return None

    try:
        sess: Any = cffi_requests.Session(impersonate="chrome")
        sess.get("https://www.nseindia.com/", timeout=4)
        url = f"https://www.nseindia.com/api/chart-databyindex?index={quote(index_param)}" + ("&indices=true" if is_idx else "")
        r = sess.get(url, headers={"Referer": "https://www.nseindia.com/"}, timeout=4)
        if r.status_code != 200:
            return None
        data = r.json()
        raw_pts = data.get("grapthData") or data.get("graphData") or []
        pts: List[Tuple[int, float, float]] = []
        for item in raw_pts:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                ts_ms = float(item[0])
                px = float(item[1])
                pts.append((int(ts_ms // 1000 if ts_ms > 1e11 else ts_ms), px, 0.0))
        if not pts:
            return None
        df = _resample_points_to_ohlcv(pts, interval)
        prev_c = data.get("closePrice")
        return _finalize_ohlcv_payload(
            symbol=symbol,
            df=df,
            interval=interval,
            source="NSE India Live",
            range_tag="nse_1d",
            currency="INR",
            exchange="NSE",
            prev_close_override=float(prev_c) if prev_c else None,
        )
    except Exception:
        _NSE_CHART_CIRCUIT_UNTIL = time.time() + 60.0
        return None


def fetch_coingecko_ohlc_chart(symbol: str, interval: str = "5m") -> Optional[Dict[str, Any]]:
    """Fetch CoinGecko OHLC candles for major crypto pairs when Delta & Yahoo are unavailable."""
    global _CG_CHART_CIRCUIT_UNTIL
    if time.time() < _CG_CHART_CIRCUIT_UNTIL:
        return None
    cg_map = {"BTC-USD": "bitcoin", "ETH-USD": "ethereum", "SOL-USD": "solana", "XRP-USD": "ripple"}
    coin_id = cg_map.get(symbol.upper())
    if not coin_id:
        return None
    days = "30" if interval == "1d" else "1"
    try:
        r = cffi_requests.get(
            f"https://api.coingecko.com/api/v3/coins/{coin_id}/ohlc?vs_currency=usd&days={days}",
            impersonate="chrome",
            timeout=4,
        )
        if r.status_code != 200:
            return None
        raw = r.json()
        if not isinstance(raw, list) or not raw:
            return None
        rows = [
            {"time": int(row[0] // 1000), "open": float(row[1]), "high": float(row[2]), "low": float(row[3]), "close": float(row[4]), "volume": 0.0}
            for row in raw
            if isinstance(row, list) and len(row) >= 5
        ]
        if not rows:
            return None
        df = pd.DataFrame(rows)
        return _finalize_ohlcv_payload(
            symbol=symbol,
            df=df,
            interval=interval,
            source="CoinGecko OHLC",
            range_tag=f"cg_{days}d",
            currency="USD",
            exchange="CRYPTO",
        )
    except Exception:
        _CG_CHART_CIRCUIT_UNTIL = time.time() + 60.0
        return None

"""
Live Market Data Engine (Real-Time NSE & Global Feeds).
Fetches live intraday OHLCV candles, batch spark quotes, symbol search,
and live financial news with zero mock/simulated prices.
"""

from __future__ import annotations

import asyncio
import random
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple, TypeVar
from urllib.parse import quote

import pandas as pd
from curl_cffi import requests as cffi_requests

from .sectors import (
    ALL_BENCHMARK_SYMBOLS,
    ALL_STOCK_SYMBOLS,
    COMMODITY_AND_INDEX_SYMBOLS,
    GLOBAL_WATCHLIST,
    SECTORS,
    SYMBOL_LOOKUP,
    US_SCREENER_SYMBOLS,
)
from .us_universe import US_SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))
T = TypeVar("T")

# Valid timeframe key -> recommended Yahoo range for multi-day CPR, RVOL, swing & ML training
INTERVAL_RANGE_MAP: Dict[str, str] = {
    "1m": "5d",
    "2m": "5d",
    "5m": "60d",
    "15m": "60d",
    "30m": "60d",
    "60m": "3mo",
    "1h": "3mo",
    "1d": "2y",
    "1mo": "1mo",
    "3mo": "3mo",
    "6mo": "6mo",
    "1y": "1y",
}

# Maps user-facing timing range keys to the underlying Yahoo Finance bar interval
INTERVAL_YAHOO_MAP: Dict[str, str] = {
    "1mo": "1h",
    "3mo": "1d",
    "6mo": "1d",
    "1y": "1d",
}

_EXECUTOR = ThreadPoolExecutor(max_workers=16)
_QUOTES_EXECUTOR = ThreadPoolExecutor(max_workers=16)
_QUOTES_LOCK = threading.Lock()
_YAHOO_CIRCUIT_UNTIL: float = 0.0
_YAHOO_FAIL_STREAK: int = 0
_STALE_CHART_CACHE: Dict[str, Dict[str, Any]] = {}
_BREAKER_LOCK = threading.Lock()

# Lightweight in-memory TTL cache + provider health state
_CACHE: Dict[str, Tuple[float, Any]] = {}
_PROVIDER_HEALTH: Dict[str, Any] = {
    "primary_source": "yahoo_finance",
    "active_source": "yahoo_finance",
    "degraded": False,
    "last_error": "",
    "last_updated_ist": None,
}


def _is_yahoo_tripped() -> bool:
    return time.time() < _YAHOO_CIRCUIT_UNTIL


def _record_yahoo_success() -> None:
    global _YAHOO_FAIL_STREAK, _YAHOO_CIRCUIT_UNTIL
    with _BREAKER_LOCK:
        _YAHOO_FAIL_STREAK = 0
        _YAHOO_CIRCUIT_UNTIL = 0.0
        _PROVIDER_HEALTH["active_source"] = "yahoo_finance"
        _PROVIDER_HEALTH["degraded"] = False
        _PROVIDER_HEALTH["last_error"] = ""


def _trip_yahoo_circuit(seconds: float = 12.0, threshold: int = 3) -> None:
    """Require `threshold` consecutive failures before tripping the global Yahoo breaker."""
    global _YAHOO_FAIL_STREAK, _YAHOO_CIRCUIT_UNTIL
    with _BREAKER_LOCK:
        _YAHOO_FAIL_STREAK += 1
        if _YAHOO_FAIL_STREAK >= threshold:
            _YAHOO_CIRCUIT_UNTIL = max(_YAHOO_CIRCUIT_UNTIL, time.time() + seconds)
            _PROVIDER_HEALTH["degraded"] = True


def get_feed_health() -> Dict[str, Any]:
    return dict(_PROVIDER_HEALTH)


def _mark_feed_status(source: str, degraded: bool, error: str = "") -> None:
    _PROVIDER_HEALTH["active_source"] = source
    _PROVIDER_HEALTH["degraded"] = degraded
    _PROVIDER_HEALTH["last_error"] = error[:160] if error else ""
    _PROVIDER_HEALTH["last_updated_ist"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


class MarketDataProvider(Protocol):
    """Swappable market data provider protocol (Yahoo/Delta/Google default or paid API)."""
    def fetch_all_quotes(self, force: bool = False) -> Dict[str, Dict[str, Any]]: ...
    def fetch_chart(self, symbol: str, interval: str = "5m", force: bool = False) -> Dict[str, Any]: ...
    def search_symbols(self, query: str) -> List[Dict[str, Any]]: ...
    def fetch_live_news(self, symbol: str = "^NSEI") -> List[Dict[str, Any]]: ...


def get_nse_market_status(now_ist: Optional[datetime] = None) -> Dict[str, Any]:
    """Return accurate NSE session state and timestamps in IST."""
    now = now_ist or datetime.now(IST)
    weekday = now.weekday()  # 0=Mon .. 6=Sun
    hhmm = now.hour * 100 + now.minute

    if weekday >= 5:
        status = "CLOSED"
        label = "WEEKEND • SHOWING LAST LIVE SESSION"
        is_open = False
    elif 900 <= hhmm < 915:
        status = "PRE_OPEN"
        label = "NSE PRE-OPEN SESSION (09:00–09:15 IST)"
        is_open = True
    elif 915 <= hhmm <= 1530:
        status = "LIVE"
        label = "NSE LIVE MARKET (09:15–15:30 IST)"
        is_open = True
    else:
        status = "CLOSED"
        label = "POST-MARKET • LAST LIVE SESSION"
        is_open = False

    return {
        "status": status,
        "label": label,
        "is_open": is_open,
        "server_time_ist": now.strftime("%Y-%m-%d %H:%M:%S IST"),
        "server_epoch": int(now.timestamp()),
    }


def get_us_market_status() -> Dict[str, Any]:
    """Return US NYSE/NASDAQ session status in US Eastern Time."""
    try:
        from zoneinfo import ZoneInfo
        now_et = datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        now_et = datetime.now(timezone(timedelta(hours=-5)))
    weekday = now_et.weekday()
    hhmm = now_et.hour * 100 + now_et.minute
    if weekday >= 5:
        status, label, is_open = "CLOSED", "US WEEKEND • LAST CLOSE", False
    elif 400 <= hhmm < 930:
        status, label, is_open = "PRE_MARKET", "US PRE-MARKET (ET)", True
    elif 930 <= hhmm <= 1600:
        status, label, is_open = "LIVE", "NYSE / NASDAQ LIVE", True
    else:
        status, label, is_open = "CLOSED", "US AFTER-HOURS / CLOSED", False
    return {
        "status": status,
        "label": label,
        "is_open": is_open,
        "time_et": now_et.strftime("%Y-%m-%d %H:%M ET"),
    }


def _cache_get(key: str, ttl: float) -> Optional[Any]:
    item = _CACHE.get(key)
    if item and (time.time() - item[0]) < ttl:
        return item[1]
    return None


_CACHE_MAX = 256


def _cache_set(key: str, val: Any) -> Any:
    if len(_CACHE) >= _CACHE_MAX and key not in _CACHE:
        oldest_key = min(_CACHE, key=lambda k: _CACHE[k][0])
        _CACHE.pop(oldest_key, None)
    _CACHE[key] = (time.time(), val)
    return val


def _safe_parse_rss(xml_text: str) -> Optional[ET.Element]:
    if not xml_text or len(xml_text) > 512_000:
        return None
    upper = xml_text[:4096].upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        return None
    return ET.fromstring(xml_text)


def _retry_with_jitter(fn: Callable[[], T], retries: int = 2, base_delay: float = 0.2) -> T:
    """Retry outbound market calls with exponential backoff + random jitter."""
    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt >= retries:
                raise
            delay = base_delay * (2 ** attempt) + random.uniform(0.02, 0.12)
            time.sleep(delay)
    raise last_exc or RuntimeError("Outbound request failed")


def _http_get_json(url: str, timeout: int = 6) -> Dict[str, Any]:
    def _call() -> Dict[str, Any]:
        r = cffi_requests.get(url, impersonate="chrome", timeout=timeout)
        r.raise_for_status()
        return r.json()
    return _retry_with_jitter(_call, retries=1, base_delay=0.15)


def _http_get_text(url: str, timeout: int = 8) -> str:
    def _call() -> str:
        r = cffi_requests.get(url, impersonate="chrome", timeout=timeout)
        r.raise_for_status()
        return r.text
    return _retry_with_jitter(_call, retries=1, base_delay=0.15)


def _fetch_spark_batch(symbols: List[str], range_str: str = "5d", interval: str = "15m") -> Dict[str, Any]:
    if _is_yahoo_tripped():
        return {}
    encoded = quote(",".join(symbols), safe=",")
    url = f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={encoded}&range={range_str}&interval={interval}"
    try:
        res = _http_get_json(url, timeout=6)
        _record_yahoo_success()
        return res
    except Exception:
        _trip_yahoo_circuit(12.0, threshold=3)
        raise


def _parse_spark_quote(sym: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not data:
        return None
    closes_raw = data.get("close") or []
    ts_raw = data.get("timestamp") or []
    pairs = [(t, c) for t, c in zip(ts_raw, closes_raw) if c is not None and t is not None]
    if not pairs:
        return None

    last_ts, last_price = pairs[-1]
    prev_close = data.get("chartPreviousClose") or data.get("previousClose")

    # Compute true previous trading day close using IST dates when range=5d
    dt_series = [datetime.fromtimestamp(t, tz=IST).date() for t, _ in pairs]
    latest_date = dt_series[-1]
    today_closes = [c for d, c in zip(dt_series, [p[1] for p in pairs]) if d == latest_date]
    prev_day_closes = [c for d, c in zip(dt_series, [p[1] for p in pairs]) if d < latest_date]

    if prev_day_closes:
        prev_close = prev_day_closes[-1]
    elif prev_close is None and len(today_closes) > 1:
        prev_close = today_closes[0]

    change = (last_price - prev_close) if prev_close else 0.0
    pct_change = (change / prev_close * 100.0) if prev_close else 0.0

    day_open = today_closes[0] if today_closes else last_price
    day_high = max(today_closes) if today_closes else last_price
    day_low = min(today_closes) if today_closes else last_price

    # Intraday volatility / range %
    intraday_range_pct = ((day_high - day_low) / day_low * 100.0) if day_low else 0.0

    meta = SYMBOL_LOOKUP.get(sym, {})
    return {
        "symbol": sym,
        "name": meta.get("name", sym.replace(".NS", "")),
        "sector_id": meta.get("sector_id", "global"),
        "sector_name": meta.get("sector_name", "Global / Index"),
        "sector_share": meta.get("sector_share", 0.0),
        "nifty50": meta.get("nifty50", False),
        "price": round(float(last_price), 2),
        "prev_close": round(float(prev_close), 2) if prev_close else None,
        "change": round(float(change), 2),
        "pct_change": round(float(pct_change), 2),
        "day_open": round(float(day_open), 2),
        "day_high": round(float(day_high), 2),
        "day_low": round(float(day_low), 2),
        "intraday_range_pct": round(float(intraday_range_pct), 2),
        "last_trade_epoch": int(last_ts),
        "last_trade_ist": datetime.fromtimestamp(last_ts, tz=IST).strftime("%Y-%m-%d %H:%M IST"),
        "sparkline": [round(float(c), 2) for c in today_closes[-25:]],
    }


def fetch_all_quotes_sync(force: bool = False) -> Dict[str, Dict[str, Any]]:
    """Fetch live quotes for all NSE benchmarks + 130+ sector stocks + global watchlist (singleflight coalesced)."""
    market = get_nse_market_status()
    ttl = 5.0 if market["is_open"] else 30.0
    if not force:
        cached = _cache_get("all_quotes", ttl)
        if cached is not None:
            return cached

    with _QUOTES_LOCK:
        # Double-check after acquiring lock so concurrent callers reuse the singleflight fetch
        cached = _cache_get("all_quotes", 5.0 if force else ttl)
        if cached is not None:
            return cached

        results: Dict[str, Dict[str, Any]] = {}
        if not _is_yahoo_tripped():
            all_syms = list(dict.fromkeys(
                ALL_BENCHMARK_SYMBOLS + ALL_STOCK_SYMBOLS + [g["symbol"] for g in GLOBAL_WATCHLIST]
            ))
            batches = [all_syms[i:i + 20] for i in range(0, len(all_syms), 20)]

            # Probe first batch fast; if Yahoo fails/resets, circuit-break immediately instead of waiting on 7 more failing batches
            try:
                first_payload = _fetch_spark_batch(batches[0], "5d", "15m")
                for sym, raw in first_payload.items():
                    parsed = _parse_spark_quote(sym, raw)
                    if parsed:
                        results[sym] = parsed
            except Exception:
                first_payload = {}

            if results and len(batches) > 1 and not _is_yahoo_tripped():
                futures = [_QUOTES_EXECUTOR.submit(_fetch_spark_batch, b, "5d", "15m") for b in batches[1:]]
                for fut in futures:
                    try:
                        payload = fut.result(timeout=6)
                        for sym, raw in payload.items():
                            parsed = _parse_spark_quote(sym, raw)
                            if parsed:
                                results[sym] = parsed
                    except Exception:
                        continue

        used_fallback = False
        if len(results) < 20:
            from .fallback_feeds import fetch_delta_crypto_chart, fetch_google_finance_quotes_batch

            sector_leads = [st["symbol"] for sec in SECTORS for st in sec["stocks"][:2]]
            fallback_candidates = list(dict.fromkeys(
                ALL_BENCHMARK_SYMBOLS
                + sector_leads
                + [g["symbol"] for g in GLOBAL_WATCHLIST][:12]
            ))
            missing_syms = [s for s in fallback_candidates if s not in results]
            if missing_syms:
                used_fallback = True
                try:
                    results.update(fetch_google_finance_quotes_batch(missing_syms))
                except Exception:
                    pass
            for crypto_sym in ("BTC-USD", "ETH-USD", "SOL-USD"):
                if crypto_sym not in results:
                    used_fallback = True
                    try:
                        dc = fetch_delta_crypto_chart(crypto_sym, "15m")
                        if dc:
                            df_dc = dc["df"]
                            rng_pct = ((dc["day_high"] - dc["day_low"]) / dc["day_low"] * 100.0) if dc["day_low"] else 0.0
                            results[crypto_sym] = {
                                "symbol": crypto_sym,
                                "name": dc["name"],
                                "sector_id": dc["sector_id"],
                                "sector_name": dc["sector_name"],
                                "sector_share": 0.0,
                                "nifty50": False,
                                "price": dc["price"],
                                "prev_close": dc["prev_close"],
                                "change": dc["change"],
                                "pct_change": dc["pct_change"],
                                "day_open": dc["day_open"],
                                "day_high": dc["day_high"],
                                "day_low": dc["day_low"],
                                "intraday_range_pct": round(rng_pct, 2),
                                "last_trade_epoch": dc["last_trade_epoch"],
                                "last_trade_ist": dc["last_trade_ist"],
                                "sparkline": [round(float(x), 2) for x in df_dc["close"].tail(25).tolist()],
                            }
                    except Exception:
                        continue

        if results:
            source_name = "google_finance_fallback" if used_fallback else "yahoo_spark"
            _mark_feed_status(source_name, degraded=used_fallback and len(results) < 12)
            return _cache_set("all_quotes", results)
        _mark_feed_status("unavailable", degraded=True, error="All quote sources returned empty")
        return results


async def fetch_all_quotes(force: bool = False) -> Dict[str, Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_all_quotes_sync, force)


def fetch_quotes_for_symbols_sync(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Fetch spark quotes for any arbitrary subset of NSE/US/global symbols (e.g. price alerts)."""
    uniq = list(dict.fromkeys([s.upper().strip() for s in symbols if s and s.strip()]))
    if not uniq:
        return {}
    batches = [uniq[i:i + 20] for i in range(0, len(uniq), 20)]
    futures = [_EXECUTOR.submit(_fetch_spark_batch, b, "5d", "15m") for b in batches]
    out: Dict[str, Dict[str, Any]] = {}
    for fut in futures:
        try:
            payload = fut.result(timeout=12)
            for sym, raw in payload.items():
                parsed = _parse_spark_quote(sym, raw)
                if parsed:
                    out[sym] = parsed
        except Exception:
            continue
    return out


async def fetch_quotes_for_symbols(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_quotes_for_symbols_sync, symbols)


def fetch_chart_sync(
    symbol: str,
    interval: str = "5m",
    range_override: Optional[str] = None,
    force: bool = False,
    include_prepost: bool = True,
) -> Dict[str, Any]:
    """
    Fetch real OHLCV candles from Yahoo Finance (with automatic fallback feeds).
    When `include_prepost=True` on intraday intervals, includes real pre-market and
    post-market bars tagged with `session` in {"PRE", "REG", "POST"}.
    """
    t_fetch0 = time.perf_counter()
    interval = interval if interval in INTERVAL_RANGE_MAP else "5m"
    yahoo_interval = INTERVAL_YAHOO_MAP.get(interval, interval)
    range_str = range_override or INTERVAL_RANGE_MAP[interval]
    is_intraday = yahoo_interval in ("1m", "2m", "5m", "15m", "30m", "60m", "1h")
    prepost_flag = bool(include_prepost and is_intraday)
    pp_str = "true" if prepost_flag else "false"
    cache_key = f"chart:{symbol}:{interval}:{range_str}:pp{int(prepost_flag)}"
    nse_m = get_nse_market_status()
    us_m = get_us_market_status()
    any_open = bool(nse_m["is_open"] or (not symbol.upper().endswith((".NS", ".BO", "^NSEI", "^BSESN", "^NSEBANK", "^INDIAVIX")) and us_m["is_open"]))
    ttl = 1.5 if any_open else 20.0

    if not force:
        cached = _cache_get(cache_key, ttl)
        if cached is not None:
            return cached

    encoded_sym = quote(symbol, safe="")
    urls = [
        f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded_sym}?interval={yahoo_interval}&range={range_str}&includePrePost={pp_str}",
        f"https://query2.finance.yahoo.com/v8/finance/chart/{encoded_sym}?interval={yahoo_interval}&range={range_str}&includePrePost={pp_str}",
    ]
    raw = None
    last_exc: Optional[Exception] = None
    if not _is_yahoo_tripped():
        for url in urls:
            try:
                candidate = _http_get_json(url, timeout=8)
                if (candidate.get("chart") or {}).get("result"):
                    raw = candidate
                    _record_yahoo_success()
                    break
            except Exception as exc:
                last_exc = exc
                continue
        if raw is None and prepost_flag:
            # Retry once with includePrePost=false (some BSE/NSE smallcaps occasionally stall on extended flag)
            try:
                candidate = _http_get_json(
                    f"https://query2.finance.yahoo.com/v8/finance/chart/{encoded_sym}?interval={yahoo_interval}&range={range_str}&includePrePost=false",
                    timeout=8,
                )
                if (candidate.get("chart") or {}).get("result"):
                    raw = candidate
                    _record_yahoo_success()
            except Exception as exc:
                last_exc = exc
        if raw is None and range_str == "60d":
            try:
                candidate = _http_get_json(
                    f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded_sym}?interval={yahoo_interval}&range=1mo&includePrePost=false",
                    timeout=8,
                )
                if (candidate.get("chart") or {}).get("result"):
                    raw = candidate
                    _record_yahoo_success()
            except Exception as exc:
                last_exc = exc
        if raw is None and last_exc is not None:
            _trip_yahoo_circuit(12.0, threshold=3)

    if raw is None or not (raw.get("chart") or {}).get("result"):
        # Serve last known good chart for this exact symbol+interval before cascading into slow fallbacks
        stale = _STALE_CHART_CACHE.get(cache_key)
        if stale is not None:
            _mark_feed_status(stale.get("source", "yahoo_finance"), degraded=True, error="Served stale cache after upstream timeout")
            return {**stale, "stale": True}

        from .fallback_feeds import (
            fetch_coingecko_ohlc_chart,
            fetch_delta_crypto_chart,
            fetch_google_finance_chart,
            fetch_moneycontrol_chart,
            fetch_nse_india_chart,
        )

        # Only probe fallback feeds that apply to this asset class (avoid 30s timeouts on unrelated exchanges)
        sym_u = symbol.upper()
        is_crypto = sym_u.endswith("-USD")
        is_in = sym_u.endswith((".NS", ".BO")) or sym_u.startswith("^NSE") or sym_u == "^BSESN"
        fb_candidates = []
        if is_crypto:
            fb_candidates = [
                lambda: fetch_delta_crypto_chart(symbol, interval=yahoo_interval),
                lambda: fetch_coingecko_ohlc_chart(symbol, interval=yahoo_interval),
            ]
        elif is_in:
            fb_candidates = [
                lambda: fetch_moneycontrol_chart(symbol, interval=yahoo_interval),
                lambda: fetch_nse_india_chart(symbol, interval=yahoo_interval),
                lambda: fetch_google_finance_chart(symbol, interval=yahoo_interval),
            ]
        else:
            fb_candidates = [
                lambda: fetch_google_finance_chart(symbol, interval=yahoo_interval),
            ]

        fb_payload: Optional[Dict[str, Any]] = None
        for fb_fn in fb_candidates:
            try:
                fb_payload = fb_fn()
                if fb_payload is not None:
                    break
            except Exception as exc:
                last_exc = exc
        if fb_payload is not None:
            _mark_feed_status(fb_payload.get("source", "fallback_feed"), degraded=False)
            if len(_STALE_CHART_CACHE) < 128:
                _STALE_CHART_CACHE[cache_key] = fb_payload
            return _cache_set(cache_key, fb_payload)
        raise last_exc or ValueError(f"Failed to fetch chart for {symbol}")

    chart = raw.get("chart") or {}
    if chart.get("error"):
        raise ValueError(f"Market feed error for {symbol}: {chart['error']}")

    res_list = chart.get("result") or []
    if not res_list:
        raise ValueError(f"No live chart data found for symbol {symbol}")

    res = res_list[0]
    meta = res.get("meta") or {}
    timestamps = res.get("timestamp") or []
    quote_block = (res.get("indicators") or {}).get("quote") or [{}]
    q = quote_block[0]

    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    closes = q.get("close") or []
    volumes = q.get("volume") or []

    # Classify each candle as PRE / REG / POST using Yahoo's exchange trading periods
    ctp = meta.get("currentTradingPeriod") or {}
    reg_p = ctp.get("regular") or {}
    pre_p = ctp.get("pre") or {}
    post_p = ctp.get("post") or {}
    gmtoff = int(meta.get("gmtoffset") or 0)
    reg_start_tod = ((int(reg_p["start"]) + gmtoff) % 86400) if reg_p.get("start") else None
    reg_end_tod = ((int(reg_p["end"]) + gmtoff) % 86400) if reg_p.get("end") else None
    pre_start_tod = ((int(pre_p["start"]) + gmtoff) % 86400) if pre_p.get("start") else None
    post_end_tod = ((int(post_p["end"]) + gmtoff) % 86400) if post_p.get("end") else None

    def _classify_session(ts_epoch: int) -> str:
        if not prepost_flag or reg_start_tod is None or reg_end_tod is None:
            return "REG"
        tod = (ts_epoch + gmtoff) % 86400
        if tod < reg_start_tod:
            if pre_start_tod is None or tod >= pre_start_tod:
                return "PRE"
            return "REG"
        if tod >= reg_end_tod:
            if post_end_tod is None or tod <= post_end_tod or post_end_tod < reg_end_tod:
                return "POST"
            return "POST"
        return "REG"

    rows = []
    for t, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
        if None in (t, o, h, l, c):
            continue
        ti = int(t)
        rows.append({
            "time": ti,
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v or 0.0),
            "session": _classify_session(ti),
        })

    if not rows:
        raise ValueError(f"Empty OHLCV series for {symbol}")

    df = pd.DataFrame(rows)
    df["dt_ist"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(IST)
    df["date_ist"] = df["dt_ist"].dt.date

    # Extract accurate live quote snapshot from meta + latest regular bar
    reg_df = df[df["session"] == "REG"]
    base_df = reg_df if not reg_df.empty else df
    live_price = float(meta.get("regularMarketPrice") or base_df["close"].iloc[-1])
    prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")

    unique_dates = base_df["date_ist"].unique()
    if len(unique_dates) >= 2:
        prev_day = unique_dates[-2]
        prev_df = base_df[base_df["date_ist"] == prev_day]
        prev_close = float(prev_df["close"].iloc[-1])
    elif prev_close is not None:
        prev_close = float(prev_close)
    else:
        prev_close = float(base_df["open"].iloc[0])

    latest_date = unique_dates[-1]
    today_df = base_df[base_df["date_ist"] == latest_date]

    # Summarize latest extended-hours (pre-market & post-market) deltas
    pre_info: Optional[Dict[str, Any]] = None
    post_info: Optional[Dict[str, Any]] = None
    if prepost_flag:
        pre_all = df[df["session"] == "PRE"]
        if not pre_all.empty:
            pre_last_date = pre_all["date_ist"].iloc[-1]
            pre_bars = pre_all[pre_all["date_ist"] == pre_last_date]
            p_last = float(pre_bars["close"].iloc[-1])
            p_ts = int(pre_bars["time"].iloc[-1])
            ref = float(prev_close) if prev_close else p_last
            pre_info = {
                "price": round(p_last, 2),
                "change": round(p_last - ref, 2),
                "pct_change": round(((p_last - ref) / max(ref, 1e-6)) * 100.0, 2),
                "time_ist": datetime.fromtimestamp(p_ts, tz=IST).strftime("%d %b %H:%M IST"),
                "bars": int(len(pre_bars)),
            }
        post_bars = df[(df["session"] == "POST")]
        if not post_bars.empty:
            pt_last_date = post_bars["date_ist"].iloc[-1]
            pt_day = post_bars[post_bars["date_ist"] == pt_last_date]
            p_last = float(pt_day["close"].iloc[-1])
            p_ts = int(pt_day["time"].iloc[-1])
            ref = float(live_price) if live_price else p_last
            post_info = {
                "price": round(p_last, 2),
                "change": round(p_last - ref, 2),
                "pct_change": round(((p_last - ref) / max(ref, 1e-6)) * 100.0, 2),
                "time_ist": datetime.fromtimestamp(p_ts, tz=IST).strftime("%d %b %H:%M IST"),
                "bars": int(len(pt_day)),
            }

    change = live_price - prev_close
    pct_change = (change / prev_close * 100.0) if prev_close else 0.0

    reg_time = int(meta.get("regularMarketTime") or df["time"].iloc[-1])
    lookup_meta = SYMBOL_LOOKUP.get(symbol, {})
    fetch_ms = round((time.perf_counter() - t_fetch0) * 1000.0, 1)

    payload = {
        "symbol": symbol,
        "source": "Yahoo Finance",
        "name": meta.get("longName") or meta.get("shortName") or lookup_meta.get("name") or symbol,
        "currency": meta.get("currency", "INR" if symbol.endswith(".NS") or symbol.startswith("^") else "USD"),
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName") or "NSE",
        "sector_id": lookup_meta.get("sector_id", "custom"),
        "sector_name": lookup_meta.get("sector_name", "Market Equity"),
        "interval": interval,
        "bar_interval": yahoo_interval,
        "range": range_str,
        "include_prepost": prepost_flag,
        "extended_hours": {
            "pre_market": pre_info,
            "post_market": post_info,
            "pre_bars_total": int((df["session"] == "PRE").sum()),
            "post_bars_total": int((df["session"] == "POST").sum()),
        },
        "fetch_latency_ms": fetch_ms,
        "price": round(live_price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "pct_change": round(pct_change, 2),
        "day_open": round(float(today_df["open"].iloc[0]), 2),
        "day_high": round(float(meta.get("regularMarketDayHigh") or today_df["high"].max()), 2),
        "day_low": round(float(meta.get("regularMarketDayLow") or today_df["low"].min()), 2),
        "day_volume": int(meta.get("regularMarketVolume") or today_df["volume"].sum()),
        "week52_high": round(float(meta["fiftyTwoWeekHigh"]), 2) if meta.get("fiftyTwoWeekHigh") is not None else None,
        "week52_low": round(float(meta["fiftyTwoWeekLow"]), 2) if meta.get("fiftyTwoWeekLow") is not None else None,
        "last_trade_epoch": reg_time,
        "last_trade_ist": datetime.fromtimestamp(reg_time, tz=IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "df": df,
    }
    if len(_STALE_CHART_CACHE) >= 128 and cache_key not in _STALE_CHART_CACHE:
        _STALE_CHART_CACHE.pop(next(iter(_STALE_CHART_CACHE)), None)
    _STALE_CHART_CACHE[cache_key] = payload
    return _cache_set(cache_key, payload)


async def fetch_chart(
    symbol: str,
    interval: str = "5m",
    range_override: Optional[str] = None,
    force: bool = False,
    include_prepost: bool = True,
) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_chart_sync, symbol, interval, range_override, force, include_prepost)


def search_symbols_sync(query: str) -> List[Dict[str, Any]]:
    """Search NSE, full 250+ US catalog, and ALL live NYSE/NASDAQ/Global symbols via Yahoo Finance."""
    q = query.strip()
    if not q:
        return []

    local_hits: List[Dict[str, Any]] = []
    seen = set()
    q_low = q.lower()
    for sym, meta in SYMBOL_LOOKUP.items():
        if q_low in sym.lower() or q_low in meta["name"].lower():
            seen.add(sym)
            local_hits.append({
                "symbol": sym,
                "name": meta["name"],
                "exchange": "NSE",
                "type": "EQUITY",
                "sector": meta["sector_name"],
            })

    for sym, us_meta in US_SYMBOL_LOOKUP.items():
        if sym in seen:
            continue
        if q_low in sym.lower() or q_low in us_meta["name"].lower() or q_low in us_meta["sector"].lower():
            seen.add(sym)
            local_hits.append({
                "symbol": sym,
                "name": us_meta["name"],
                "exchange": us_meta["exchange"],
                "type": "ETF" if us_meta["sector"] == "US ETF" else "EQUITY",
                "sector": us_meta["sector"],
            })

    remote_hits: List[Dict[str, Any]] = []
    try:
        url = f"https://query1.finance.yahoo.com/v1/finance/search?q={quote(q)}&quotesCount=16&newsCount=0"
        data = _http_get_json(url, timeout=8)
        for item in data.get("quotes", []):
            sym = item.get("symbol")
            if not sym or sym in seen:
                continue
            qtype = item.get("quoteType", "")
            if qtype not in ("EQUITY", "INDEX", "ETF", "CRYPTOCURRENCY", "FUTURE"):
                continue
            seen.add(sym)
            remote_hits.append({
                "symbol": sym,
                "name": item.get("longname") or item.get("shortname") or sym,
                "exchange": item.get("exchDisp") or item.get("exchange") or "",
                "type": qtype,
                "sector": item.get("sectorDisp") or qtype,
            })
    except Exception:
        pass

    q_up = q.upper()
    combined = local_hits + sorted(remote_hits, key=lambda x: (0 if x["symbol"].endswith(".NS") else (1 if "." not in x["symbol"] else 2)))
    combined.sort(key=lambda x: (0 if x["symbol"].upper() in (q_up, f"{q_up}.NS") else (1 if x["symbol"].upper().startswith(q_up) else 2)))
    return combined[:20]


async def search_symbols(query: str) -> List[Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, search_symbols_sync, query)


_BULL_WORDS = {
    "surge", "rally", "jump", "gain", "soar", "beat", "profit", "growth", "upgrade",
    "buy", "bullish", "breakout", "record", "high", "strong", "wins", "order", "expansion",
    "dividend", "outperform", "rise", "rises", "positive", "boost",
}
_BEAR_WORDS = {
    "fall", "drop", "plunge", "slump", "loss", "miss", "downgrade", "sell", "bearish",
    "crash", "weak", "cut", "warning", "probe", "penalty", "decline", "low", "risk",
    "lawsuit", "debt", "slide", "falls", "negative", "concern",
}


def _score_headline(title: str) -> str:
    words = set(title.lower().replace(",", "").replace(".", "").split())
    b = len(words & _BULL_WORDS)
    s = len(words & _BEAR_WORDS)
    if b > s:
        return "BULLISH"
    if s > b:
        return "BEARISH"
    return "NEUTRAL"


def fetch_live_news_sync(symbol: str = "^NSEI") -> List[Dict[str, Any]]:
    """Fetch live financial news RSS for a given symbol or Indian market."""
    cache_key = f"news:{symbol}"
    cached = _cache_get(cache_key, 120.0)
    if cached is not None:
        return cached

    items: List[Dict[str, Any]] = []
    # 1. Yahoo Finance RSS
    try:
        rss_sym = "^NSEI" if symbol == "^NSEI" else symbol
        url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote(rss_sym)}&region=IN&lang=en-IN"
        xml_text = _http_get_text(url, timeout=8)
        root = _safe_parse_rss(xml_text)
        if root is None:
            raise ValueError("RSS feed rejected")
        for item in root.findall("./channel/item")[:10]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            if title:
                items.append({
                    "title": title,
                    "link": link,
                    "published": pub,
                    "source": "Yahoo Finance",
                    "sentiment": _score_headline(title),
                })
    except Exception:
        pass

    # 2. Google News RSS fallback / supplement for Indian market context
    if len(items) < 5:
        try:
            q_name = SYMBOL_LOOKUP.get(symbol, {}).get("name", symbol.replace(".NS", ""))
            if symbol == "^NSEI":
                q_name = "Nifty 50 NSE India stock market"
            else:
                q_name = f"{q_name} NSE stock share price"
            g_url = f"https://news.google.com/rss/search?q={quote(q_name)}&hl=en-IN&gl=IN&ceid=IN:en"
            xml_text = _http_get_text(g_url, timeout=8)
            root = _safe_parse_rss(xml_text)
            if root is None:
                raise ValueError("RSS feed rejected")
            seen_titles = {it["title"] for it in items}
            for item in root.findall("./channel/item")[:8]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                src_el = item.find("source")
                src = src_el.text.strip() if src_el is not None and src_el.text else "Market News"
                if title and title not in seen_titles:
                    seen_titles.add(title)
                    items.append({
                        "title": title,
                        "link": link,
                        "published": pub,
                        "source": src,
                        "sentiment": _score_headline(title),
                    })
        except Exception:
            pass

    # 3. Moneycontrol public RSS for Indian market / NSE symbols
    if symbol == "^NSEI" or symbol.endswith(".NS") or symbol.endswith(".BO"):
        try:
            from .indian_feeds import fetch_moneycontrol_rss_sync
            mc_items = fetch_moneycontrol_rss_sync(limit=6)
            seen_titles = {it["title"] for it in items}
            for it in mc_items:
                if it["title"] not in seen_titles:
                    seen_titles.add(it["title"])
                    items.append(it)
        except Exception:
            pass

    return _cache_set(cache_key, items[:15])


async def fetch_live_news(symbol: str = "^NSEI") -> List[Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_live_news_sync, symbol)


def _fetch_google_rss_topic(query_str: str, category: str, limit: int = 6) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    try:
        g_url = f"https://news.google.com/rss/search?q={quote(query_str)}&hl=en-IN&gl=IN&ceid=IN:en"
        xml_text = _http_get_text(g_url, timeout=8)
        root = _safe_parse_rss(xml_text)
        if root is None:
            return items
        for item in root.findall("./channel/item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            src_el = item.find("source")
            src = src_el.text.strip() if src_el is not None and src_el.text else category
            if title:
                items.append({
                    "title": title,
                    "link": link,
                    "published": pub,
                    "source": src,
                    "category": category,
                    "sentiment": _score_headline(title),
                })
    except Exception:
        pass
    return items


def fetch_macro_political_news_sync(symbol: str = "^NSEI", quotes: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Fetch combined Market, Political/Policy, and RBI Repo Rate / Fed Policy live news."""
    cache_key = f"macro_news:{symbol}"
    cached = _cache_get(cache_key, 180.0)
    if cached is not None:
        return cached

    f_sym = _EXECUTOR.submit(fetch_live_news_sync, symbol)
    f_pol = _EXECUTOR.submit(
        _fetch_google_rss_topic,
        "India government economic policy budget market parliament",
        "Political & Policy",
        6,
    )
    f_rbi = _EXECUTOR.submit(
        _fetch_google_rss_topic,
        "RBI repo rate MPC inflation OR Federal Reserve interest rate",
        "RBI & Fed Rates",
        6,
    )
    sym_news = [{**n, "category": "Market & Stock"} for n in f_sym.result()]
    pol_news = f_pol.result()
    rbi_news = f_rbi.result()

    tnx = (quotes or {}).get("^TNX", {})
    us_10y = tnx.get("price")
    usdinr = (quotes or {}).get("USDINR=X", {}).get("price")

    out = {
        "policy_watch": {
            "rbi_repo_rate": "6.50%",
            "rbi_stance": "Neutral (Data-Dependent)",
            "us_fed_funds": "4.50%–4.75%",
            "us_10y_yield": f"{us_10y:.2f}%" if us_10y else "Live in Global",
            "usdinr": f"₹{usdinr:.2f}" if usdinr else "Live in Global",
        },
        "items": sym_news + rbi_news + pol_news,
    }
    return _cache_set(cache_key, out)


async def fetch_macro_political_news(symbol: str = "^NSEI", quotes: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_macro_political_news_sync, symbol, quotes)


def fetch_52w_and_opportunities_sync(quotes: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """
    Scan India + US Mega-Caps + Commodities for 52-Week High/Low,
    Best Buys, Attractive 52-Week Lows, and Live Intraday Momentum.
    """
    cached = _cache_get("opportunities_52w", 300.0)
    if cached is not None:
        # Refresh latest live prices into cached 52W bounds
        refreshed_items = []
        for it in cached["items"]:
            q = quotes.get(it["symbol"])
            if q and q.get("price"):
                p = float(q["price"])
                h52 = max(it["high_52w"], p)
                l52 = min(it["low_52w"], p)
                pct_from_low = ((p - l52) / l52 * 100.0) if l52 > 0 else 0.0
                pct_from_high = ((p - h52) / h52 * 100.0) if h52 > 0 else 0.0
                refreshed_items.append({
                    **it,
                    "price": round(p, 2),
                    "pct_change": q.get("pct_change", it["pct_change"]),
                    "high_52w": round(h52, 2),
                    "low_52w": round(l52, 2),
                    "pct_from_52w_low": round(pct_from_low, 2),
                    "pct_from_52w_high": round(pct_from_high, 2),
                })
            else:
                refreshed_items.append(it)
        return {"items": refreshed_items, "count": len(refreshed_items)}

    # Universe: Top 50 Nifty/Sector leaders + 30 US Mega-Caps + Commodities/Indices
    india_top = [s for s in ALL_STOCK_SYMBOLS if SYMBOL_LOOKUP.get(s, {}).get("nifty50")][:45]
    scan_syms = list(dict.fromkeys(india_top + US_SCREENER_SYMBOLS + COMMODITY_AND_INDEX_SYMBOLS))
    batches = [scan_syms[i:i + 20] for i in range(0, len(scan_syms), 20)]

    high_low_map: Dict[str, Tuple[float, float]] = {}
    if not _is_yahoo_tripped():
        futures = [_EXECUTOR.submit(_fetch_spark_batch, b, "1y", "1d") for b in batches]
        for fut in futures:
            try:
                payload = fut.result(timeout=8)
                for sym, raw in payload.items():
                    closes = [float(c) for c in (raw.get("close") or []) if c is not None]
                    if closes:
                        high_low_map[sym] = (max(closes), min(closes))
            except Exception:
                continue

    items: List[Dict[str, Any]] = []
    us_set = set(US_SCREENER_SYMBOLS)
    comm_set = set(COMMODITY_AND_INDEX_SYMBOLS)
    global_name_map = {g["symbol"]: g["name"] for g in GLOBAL_WATCHLIST}

    for sym in scan_syms:
        q = quotes.get(sym)
        if not q or not q.get("price"):
            continue
        p = float(q["price"])
        pct = float(q.get("pct_change", 0) or 0)
        rng = float(q.get("intraday_range_pct", 0) or 0)
        h52, l52 = high_low_map.get(sym, (float(q.get("day_high", p)), float(q.get("day_low", p))))
        h52 = max(h52, p)
        l52 = min(l52, p)
        pct_from_low = ((p - l52) / l52 * 100.0) if l52 > 0 else 0.0
        pct_from_high = ((p - h52) / h52 * 100.0) if h52 > 0 else 0.0

        region = "COMMODITY" if sym in comm_set else ("US" if sym in us_set else "INDIA")
        currency = "USD" if region == "US" or sym in ("GC=F", "SI=F", "CL=F", "BZ=F") else "INR"
        name = SYMBOL_LOOKUP.get(sym, {}).get("name") or global_name_map.get(sym, sym)
        sector = SYMBOL_LOOKUP.get(sym, {}).get("sector_name") or (
            "Commodities & Indices" if region == "COMMODITY" else "US Mega-Cap"
        )

        # Classification tags: BEST_BUY, 52W_LOW_VALUE, MOMENTUM
        tags: List[str] = []
        if pct_from_low <= 18.0 and pct >= -2.5:
            tags.append("52W_LOW_VALUE")
        if pct >= 0.45 and pct_from_high >= -15.0:
            tags.append("BEST_BUY")
        if abs(pct) >= 0.85 or rng >= 1.5:
            tags.append("MOMENTUM")
        if not tags and pct >= 0:
            tags.append("BEST_BUY")

        # Attractiveness Score (0 - 100)
        score = 52.0
        if "BEST_BUY" in tags:
            score += 18.0 + min(15.0, max(0.0, pct * 6.0))
        if "52W_LOW_VALUE" in tags:
            score += 16.0 + max(0.0, (18.0 - pct_from_low) * 0.8)
        if "MOMENTUM" in tags:
            score += min(12.0, abs(pct) * 4.5 + rng * 1.5)
        score = round(min(96.0, max(30.0, score)), 1)

        items.append({
            "symbol": sym,
            "name": name,
            "region": region,
            "currency": currency,
            "sector": sector,
            "price": round(p, 2),
            "pct_change": round(pct, 2),
            "day_high": q.get("day_high", p),
            "day_low": q.get("day_low", p),
            "high_52w": round(h52, 2),
            "low_52w": round(l52, 2),
            "pct_from_52w_low": round(pct_from_low, 2),
            "pct_from_52w_high": round(pct_from_high, 2),
            "intraday_range_pct": round(rng, 2),
            "tags": tags,
            "score": score,
            "recommendation": "STRONG BUY" if score >= 78 else ("ACCUMULATE (52W LOW)" if "52W_LOW_VALUE" in tags else ("MOMENTUM BUY" if pct > 0 else "WATCH")),
            "sparkline": q.get("sparkline", []),
        })

    items.sort(key=lambda x: x["score"], reverse=True)
    return _cache_set("opportunities_52w", {"items": items, "count": len(items)})


async def fetch_52w_and_opportunities(quotes: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_52w_and_opportunities_sync, quotes)


class DefaultMarketDataProvider:
    """Default swappable provider (Yahoo Finance -> Delta Exchange -> Google Finance)."""

    def fetch_all_quotes(self, force: bool = False) -> Dict[str, Dict[str, Any]]:
        return fetch_all_quotes_sync(force=force)

    def fetch_chart(self, symbol: str, interval: str = "5m", force: bool = False) -> Dict[str, Any]:
        return fetch_chart_sync(symbol=symbol, interval=interval, force=force)

    def search_symbols(self, query: str) -> List[Dict[str, Any]]:
        return search_symbols_sync(query)

    def fetch_live_news(self, symbol: str = "^NSEI") -> List[Dict[str, Any]]:
        return fetch_live_news_sync(symbol=symbol)


_ACTIVE_PROVIDER: MarketDataProvider = DefaultMarketDataProvider()


def get_provider() -> MarketDataProvider:
    return _ACTIVE_PROVIDER


def set_provider(provider: MarketDataProvider) -> None:
    global _ACTIVE_PROVIDER
    _ACTIVE_PROVIDER = provider


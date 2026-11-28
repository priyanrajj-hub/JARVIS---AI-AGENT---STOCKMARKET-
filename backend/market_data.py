"""
Live Market Data Engine (Real-Time NSE & Global Feeds).
Fetches live intraday OHLCV candles, batch spark quotes, symbol search,
and live financial news with zero mock/simulated prices.
"""

from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import numpy as np
import pandas as pd
from curl_cffi import requests as cffi_requests

from .sectors import ALL_BENCHMARK_SYMBOLS, ALL_STOCK_SYMBOLS, SYMBOL_LOOKUP, GLOBAL_WATCHLIST

IST = timezone(timedelta(hours=5, minutes=30))

# Valid Yahoo interval -> recommended range for multi-day CPR, RVOL & ML training
INTERVAL_RANGE_MAP: Dict[str, str] = {
    "1m": "5d",
    "2m": "5d",
    "5m": "1mo",
    "15m": "1mo",
    "30m": "1mo",
    "60m": "3mo",
    "1h": "3mo",
    "1d": "1y",
}

_EXECUTOR = ThreadPoolExecutor(max_workers=10)

# Lightweight in-memory TTL cache
_CACHE: Dict[str, Tuple[float, Any]] = {}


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


def _cache_set(key: str, val: Any) -> Any:
    _CACHE[key] = (time.time(), val)
    return val


def _http_get_json(url: str, timeout: int = 12) -> Dict[str, Any]:
    r = cffi_requests.get(url, impersonate="chrome", timeout=timeout)
    r.raise_for_status()
    return r.json()


def _http_get_text(url: str, timeout: int = 10) -> str:
    r = cffi_requests.get(url, impersonate="chrome", timeout=timeout)
    r.raise_for_status()
    return r.text


def _fetch_spark_batch(symbols: List[str], range_str: str = "5d", interval: str = "15m") -> Dict[str, Any]:
    encoded = quote(",".join(symbols), safe=",")
    url = f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={encoded}&range={range_str}&interval={interval}"
    return _http_get_json(url, timeout=15)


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
    """Fetch live quotes for all NSE benchmarks + 130+ sector stocks + global watchlist."""
    market = get_nse_market_status()
    ttl = 5.0 if market["is_open"] else 30.0
    if not force:
        cached = _cache_get("all_quotes", ttl)
        if cached is not None:
            return cached

    all_syms = list(dict.fromkeys(
        ALL_BENCHMARK_SYMBOLS + ALL_STOCK_SYMBOLS + [g["symbol"] for g in GLOBAL_WATCHLIST]
    ))
    batches = [all_syms[i:i + 20] for i in range(0, len(all_syms), 20)]

    futures = [_EXECUTOR.submit(_fetch_spark_batch, b, "5d", "15m") for b in batches]
    results: Dict[str, Dict[str, Any]] = {}
    for fut in futures:
        try:
            payload = fut.result(timeout=18)
            for sym, raw in payload.items():
                parsed = _parse_spark_quote(sym, raw)
                if parsed:
                    results[sym] = parsed
        except Exception:
            continue

    return _cache_set("all_quotes", results)


async def fetch_all_quotes(force: bool = False) -> Dict[str, Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_all_quotes_sync, force)


def fetch_chart_sync(symbol: str, interval: str = "5m", range_override: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
    """
    Fetch detailed OHLCV candle series + exchange metadata for a single symbol.
    Always returns multi-day history for intraday intervals so CPR, PDH/PDL, RVOL,
    and ML feature training have full context.
    """
    interval = interval if interval in INTERVAL_RANGE_MAP else "5m"
    range_str = range_override or INTERVAL_RANGE_MAP[interval]
    cache_key = f"chart:{symbol}:{interval}:{range_str}"
    market = get_nse_market_status()
    ttl = 3.0 if market["is_open"] else 25.0

    if not force:
        cached = _cache_get(cache_key, ttl)
        if cached is not None:
            return cached

    encoded_sym = quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded_sym}?interval={interval}&range={range_str}&includePrePost=false"
    raw = _http_get_json(url, timeout=15)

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

    rows = []
    for t, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
        if None in (t, o, h, l, c):
            continue
        rows.append({
            "time": int(t),
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v or 0.0),
        })

    if not rows:
        raise ValueError(f"Empty OHLCV series for {symbol}")

    df = pd.DataFrame(rows)
    df["dt_ist"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(IST)
    df["date_ist"] = df["dt_ist"].dt.date

    # Extract accurate live quote snapshot from meta + latest bar
    live_price = float(meta.get("regularMarketPrice") or df["close"].iloc[-1])
    prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")

    unique_dates = df["date_ist"].unique()
    if len(unique_dates) >= 2:
        prev_day = unique_dates[-2]
        prev_df = df[df["date_ist"] == prev_day]
        prev_close = float(prev_df["close"].iloc[-1])
    elif prev_close is not None:
        prev_close = float(prev_close)
    else:
        prev_close = float(df["open"].iloc[0])

    latest_date = unique_dates[-1]
    today_df = df[df["date_ist"] == latest_date]

    change = live_price - prev_close
    pct_change = (change / prev_close * 100.0) if prev_close else 0.0

    reg_time = int(meta.get("regularMarketTime") or df["time"].iloc[-1])
    lookup_meta = SYMBOL_LOOKUP.get(symbol, {})

    payload = {
        "symbol": symbol,
        "name": meta.get("longName") or meta.get("shortName") or lookup_meta.get("name") or symbol,
        "currency": meta.get("currency", "INR" if symbol.endswith(".NS") or symbol.startswith("^") else "USD"),
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName") or "NSE",
        "sector_id": lookup_meta.get("sector_id", "custom"),
        "sector_name": lookup_meta.get("sector_name", "Market Equity"),
        "interval": interval,
        "range": range_str,
        "price": round(live_price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "pct_change": round(pct_change, 2),
        "day_open": round(float(today_df["open"].iloc[0]), 2),
        "day_high": round(float(meta.get("regularMarketDayHigh") or today_df["high"].max()), 2),
        "day_low": round(float(meta.get("regularMarketDayLow") or today_df["low"].min()), 2),
        "day_volume": int(meta.get("regularMarketVolume") or today_df["volume"].sum()),
        "week52_high": round(float(meta.get("fiftyTwoWeekHigh")), 2) if meta.get("fiftyTwoWeekHigh") else None,
        "week52_low": round(float(meta.get("fiftyTwoWeekLow")), 2) if meta.get("fiftyTwoWeekLow") else None,
        "last_trade_epoch": reg_time,
        "last_trade_ist": datetime.fromtimestamp(reg_time, tz=IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "df": df,
    }
    return _cache_set(cache_key, payload)


async def fetch_chart(symbol: str, interval: str = "5m", range_override: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_chart_sync, symbol, interval, range_override, force)


def search_symbols_sync(query: str) -> List[Dict[str, Any]]:
    """Search NSE and global symbols live via Yahoo Finance search API + local universe."""
    q = query.strip()
    if not q:
        return []

    local_hits = []
    q_low = q.lower()
    for sym, meta in SYMBOL_LOOKUP.items():
        if q_low in sym.lower() or q_low in meta["name"].lower():
            local_hits.append({
                "symbol": sym,
                "name": meta["name"],
                "exchange": "NSE",
                "type": "EQUITY",
                "sector": meta["sector_name"],
            })

    remote_hits = []
    try:
        url = f"https://query1.finance.yahoo.com/v1/finance/search?q={quote(q)}&quotesCount=12&newsCount=0"
        data = _http_get_json(url, timeout=8)
        seen = {h["symbol"] for h in local_hits}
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

    # Prioritize NSE (.NS) symbols first, then others
    combined = local_hits + sorted(remote_hits, key=lambda x: (0 if x["symbol"].endswith(".NS") else 1))
    return combined[:15]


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
        root = ET.fromstring(xml_text)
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
            root = ET.fromstring(xml_text)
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

    return _cache_set(cache_key, items[:12])


async def fetch_live_news(symbol: str = "^NSEI") -> List[Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_live_news_sync, symbol)

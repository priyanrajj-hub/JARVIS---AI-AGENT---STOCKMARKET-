"""
Market Strategy Archetypes & Public FII/DII News Intelligence Engine.
Combines transparent textbook quant heuristics (Stat-Arb, Risk-Parity, Momentum,
Value/Macro) with public Google News RSS headlines on FII/DII & equity flows.
"""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Tuple
from urllib.parse import quote

from curl_cffi import requests as cffi_requests

from .market_data import _safe_parse_rss, _score_headline

_EXECUTOR = ThreadPoolExecutor(max_workers=4)
_SHARKS_CACHE: Tuple[float, Dict[str, Any]] | None = None

BIG_SHARK_PROFILES = [
    {
        "id": "risk_parity_macro",
        "name": "Risk-Parity & Cross-Asset Macro",
        "tier": "RISK ENGINE",
        "aum_focus": "Multi-Factor Risk Budgeting, VIX Volatility Scaling & 95% Historical VaR",
        "key_figures": "Public Risk-Parity Literature",
        "core_algo": "Multi-factor risk decomposition (VIX, Rates, VaR 95%) & inverse-volatility sizing.",
        "watch_tickers": ["RELIANCE.NS", "HDFCBANK.NS", "INFY.NS", "NVDA"],
    },
    {
        "id": "stat_arb_ofi",
        "name": "Statistical Arbitrage & Order-Flow",
        "tier": "STAT-ARB",
        "aum_focus": "Order-Flow Imbalance (OFI), VWAP Mean-Reversion & Microstructure Spreads",
        "key_figures": "Market Microstructure Heuristics",
        "core_algo": "Order-Flow Imbalance (OFI), VWAP Z-score mean-reversion, variance-ratio regimes.",
        "watch_tickers": ["^NSEBANK", "^NSEI", "HDFCBANK.NS", "ICICIBANK.NS"],
    },
    {
        "id": "momentum_vwap",
        "name": "Momentum & Volume-Weighted Flow",
        "tier": "MOMENTUM",
        "aum_focus": "VWAP Benchmarks, Volume Z-Score Spikes & Multi-EMA Trend Breaks",
        "key_figures": "Systematic Trend Literature",
        "core_algo": "Session VWAP benchmark alignment, volume Z-score surges & ADX trend momentum.",
        "watch_tickers": ["ICICIBANK.NS", "TCS.NS", "BHARTIARTL.NS", "AAPL"],
    },
    {
        "id": "factor_ml",
        "name": "Systematic Factor & Walk-Forward ML",
        "tier": "AI ML",
        "aum_focus": "Non-Linear Short-Horizon Returns & Cross-Sectional Factor Ranking",
        "key_figures": "TimeSeriesSplit + Huber Ensemble",
        "core_algo": "Purged walk-forward regression/classification with Monte Carlo scenario cones.",
        "watch_tickers": ["NVDA", "INFY.NS", "BAJFINANCE.NS", "TRENT.NS"],
    },
    {
        "id": "global_macro",
        "name": "Global Value & Macro Watchlist",
        "tier": "GLOBAL BENCHMARKS",
        "aum_focus": "Moat Fundamentals, Inflation/Growth Parity & Contrarian Value",
        "key_figures": "Global Equities & Precious Metals",
        "core_algo": "Quality/valuation multiples, inflation hedges & contrarian 52-week low screening.",
        "watch_tickers": ["AAPL", "NVDA", "TSLA", "GC=F"],
    },
    {
        "id": "indian_sharks",
        "name": "Indian Market FII/DII & Bulk Flows",
        "tier": "INDIA FLOWS",
        "aum_focus": "NSE Bulk/Block Deals, FII/DII Net Flows & Mid/Large-Cap Leadership",
        "key_figures": "Public Exchange & Press RSS",
        "core_algo": "Earnings growth + sector leadership + FII/DII flow news & bulk-deal breakouts.",
        "watch_tickers": ["TITAN.NS", "DMART.NS", "HAL.NS", "BSE.NS"],
    },
]


def _fetch_rss(query: str, category: str, limit: int = 8) -> List[Dict[str, Any]]:
    url = f"https://news.google.com/rss/search?q={quote(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    items: List[Dict[str, Any]] = []
    try:
        r = cffi_requests.get(url, impersonate="chrome", timeout=10)
        root = _safe_parse_rss(r.text)
        if root is None:
            return items
        for item in root.findall("./channel/item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            src_el = item.find("source")
            src = src_el.text.strip() if src_el is not None and src_el.text else "Financial Press"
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


def fetch_sharks_intel_sync(force: bool = False) -> Dict[str, Any]:
    global _SHARKS_CACHE
    if not force and _SHARKS_CACHE and (time.time() - _SHARKS_CACHE[0]) < 120.0:
        return _SHARKS_CACHE[1]

    feeds = [
        ("NSE India Nifty 50 market macro quantitative flows", "Macro & Flows"),
        ("FII DII NSE Nifty India equity flow", "FII / DII & NSE"),
        ("US equity market Federal Reserve earnings", "Global Markets"),
        ("NSE bulk deal block deal India stock market", "India Bulk Deals"),
    ]
    futures = [_EXECUTOR.submit(_fetch_rss, q, cat, 7) for q, cat in feeds]
    all_news: List[Dict[str, Any]] = []
    seen = set()
    for fut in futures:
        for it in fut.result(timeout=14):
            if it["title"] not in seen:
                seen.add(it["title"])
                all_news.append(it)

    bull_cnt = sum(1 for n in all_news if n["sentiment"] == "BULLISH")
    bear_cnt = sum(1 for n in all_news if n["sentiment"] == "BEARISH")
    overall = "BULLISH" if bull_cnt > bear_cnt + 1 else ("BEARISH" if bear_cnt > bull_cnt + 1 else "MIXED / NEUTRAL")

    payload = {
        "profiles": BIG_SHARK_PROFILES,
        "live_news": all_news,
        "sentiment_summary": {
            "overall": overall,
            "bullish_count": bull_cnt,
            "bearish_count": bear_cnt,
            "total": len(all_news),
        },
    }
    _SHARKS_CACHE = (time.time(), payload)
    return payload


async def fetch_sharks_intel(force: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_sharks_intel_sync, force)

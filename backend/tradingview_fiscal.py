"""
TradingView Technical Matrix & Fiscal.ai-Style Fundamental Quality Screener.

Combines:
  1. TradingView Scanner API (`scanner.tradingview.com/india/scan` & `america/scan`)
     with an automatic local OHLCV snapshot fallback so Oscillator & Moving Average
     Buy/Neutral/Sell matrices are always available.
  2. Fiscal.ai-style 4-Pillar Fundamental Scorecard (Profitability, Growth,
     Valuation, Financial Health -> 0-100 Quality Score) synthesized from
     Screener.in ratios/quarters + TradingView fundamentals + optional FISCAL_API_KEY.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Tuple

from curl_cffi import requests as cffi_requests

_TV_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_TV_CIRCUIT_UNTIL: float = 0.0

_TV_COLUMNS = [
    "name", "close", "change", "volume",
    "Recommend.All", "Recommend.MA", "Recommend.Other",
    "RSI", "MACD.macd", "MACD.signal", "ADX", "CCI20", "Stoch.K",
    "EMA20", "EMA50", "EMA200", "SMA20",
    "market_cap_basic", "price_earnings_ttm", "price_book_fq",
    "return_on_equity", "return_on_invested_capital", "debt_to_equity",
    "free_cash_flow_ttm", "total_revenue_yoy_growth_ttm",
    "earnings_per_share_diluted_yoy_growth_ttm",
    "operating_margin_ttm", "net_margin_ttm",
    "dividends_yield_current", "beta_1_year",
    "Perf.W", "Perf.1M", "Perf.3M", "Perf.Y",
]


def tv_rating_label(score: Optional[float]) -> str:
    if score is None:
        return "NEUTRAL"
    if score >= 0.5:
        return "STRONG BUY"
    if score >= 0.1:
        return "BUY"
    if score <= -0.5:
        return "STRONG SELL"
    if score <= -0.1:
        return "SELL"
    return "NEUTRAL"


def _to_tv_ticker(symbol: str) -> Tuple[str, str]:
    s = symbol.upper().strip()
    if s == "^NSEI":
        return "india", "NSE:NIFTY"
    if s == "^NSEBANK":
        return "india", "NSE:BANKNIFTY"
    if s == "^BSESN":
        return "india", "BSE:SENSEX"
    if s.endswith(".NS"):
        return "india", f"NSE:{s[:-3]}"
    if s.endswith(".BO"):
        return "india", f"BSE:{s[:-3]}"
    if s in ("^GSPC", "^IXIC", "^DJI"):
        m = {"^GSPC": "SP:SPX", "^IXIC": "NASDAQ:IXIC", "^DJI": "DJ:DJI"}
        return "america", m[s]
    if "=" in s:
        return "global", s
    if s.endswith("-USD"):
        return "global", s
    return "america", s.replace("-", ".")


def compute_local_tv_matrix(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Compute a TradingView-equivalent Oscillators + Moving Averages rating matrix from live OHLCV snapshot."""
    price = float(snapshot.get("price", 0) or 0)
    rsi = float(snapshot.get("rsi14", 50) or 50)
    stoch_k = float(snapshot.get("stoch_k", 50) or 50)
    cci = float(snapshot.get("cci20", 0) or 0)
    will_r = float(snapshot.get("williams_r", -50) or -50)
    macd_h = float(snapshot.get("macd_hist", 0) or 0)
    mfi = float(snapshot.get("mfi14", 50) or 50)

    osc_votes: List[Tuple[str, str, str]] = []
    # RSI
    if rsi < 30:
        osc_votes.append(("RSI(14)", f"{rsi:.1f}", "BUY"))
    elif rsi > 70:
        osc_votes.append(("RSI(14)", f"{rsi:.1f}", "SELL"))
    elif rsi >= 55:
        osc_votes.append(("RSI(14)", f"{rsi:.1f}", "BUY"))
    elif rsi <= 45:
        osc_votes.append(("RSI(14)", f"{rsi:.1f}", "SELL"))
    else:
        osc_votes.append(("RSI(14)", f"{rsi:.1f}", "NEUTRAL"))

    # Stoch %K
    osc_votes.append(("Stoch %K", f"{stoch_k:.1f}", "BUY" if stoch_k > 55 and stoch_k < 85 else ("SELL" if stoch_k < 45 and stoch_k > 15 else "NEUTRAL")))
    # CCI(20)
    osc_votes.append(("CCI(20)", f"{cci:.1f}", "BUY" if cci > 50 else ("SELL" if cci < -50 else "NEUTRAL")))
    # Williams %R
    osc_votes.append(("Williams %R", f"{will_r:.1f}", "BUY" if will_r > -35 else ("SELL" if will_r < -65 else "NEUTRAL")))
    # MACD Hist
    osc_votes.append(("MACD Hist", f"{macd_h:+.2f}", "BUY" if macd_h > 0 else ("SELL" if macd_h < 0 else "NEUTRAL")))
    # MFI
    osc_votes.append(("MFI(14)", f"{mfi:.1f}", "BUY" if mfi >= 55 else ("SELL" if mfi <= 45 else "NEUTRAL")))

    ma_votes: List[Tuple[str, str, str]] = []
    for label, key in (("EMA(9)", "ema9"), ("EMA(21)", "ema21"), ("EMA(50)", "ema50"), ("VWAP", "vwap")):
        val = float(snapshot.get(key, price) or price)
        if price > val * 1.0005:
            ma_votes.append((label, f"{val:.2f}", "BUY"))
        elif price < val * 0.9995:
            ma_votes.append((label, f"{val:.2f}", "SELL"))
        else:
            ma_votes.append((label, f"{val:.2f}", "NEUTRAL"))
    st_bias = snapshot.get("supertrend_bias", "NEUTRAL")
    ma_votes.append(("Supertrend", str(snapshot.get("supertrend", "")), "BUY" if st_bias == "BULLISH" else ("SELL" if st_bias == "BEARISH" else "NEUTRAL")))

    def _tally(votes: List[Tuple[str, str, str]]) -> Dict[str, Any]:
        b = sum(1 for _, _, s in votes if s == "BUY")
        s = sum(1 for _, _, sig in votes if sig == "SELL")
        n = sum(1 for _, _, sig in votes if sig == "NEUTRAL")
        tot = max(1, len(votes))
        score = (b - s) / tot
        return {
            "rating": tv_rating_label(score),
            "score": round(score, 3),
            "buy": b,
            "neutral": n,
            "sell": s,
            "signals": [{"name": k, "value": v, "action": a} for k, v, a in votes],
        }

    osc = _tally(osc_votes)
    ma = _tally(ma_votes)
    all_score = round((osc["score"] + ma["score"]) / 2.0, 3)
    return {
        "source": "J.A.R.V.I.S. Local OHLCV Matrix",
        "summary_rating": tv_rating_label(all_score),
        "summary_score": all_score,
        "oscillators": osc,
        "moving_averages": ma,
        "fundamentals": {},
        "performance": {},
    }


def _build_tv_signals_from_columns(col_map: Dict[str, Any]) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    """Build real oscillator & MA signals from TradingView Scanner columns when snapshot is absent."""
    close = float(col_map.get("close") or 0.0)
    osc_sigs: List[Dict[str, str]] = []
    rsi = col_map.get("RSI")
    if rsi is not None:
        rf = float(rsi)
        osc_sigs.append({"name": "RSI(14)", "value": f"{rf:.1f}", "action": "BUY" if rf < 30 or rf >= 55 else ("SELL" if rf > 70 or rf <= 45 else "NEUTRAL")})
    stoch_k = col_map.get("Stoch.K")
    if stoch_k is not None:
        sk = float(stoch_k)
        osc_sigs.append({"name": "Stoch %K", "value": f"{sk:.1f}", "action": "BUY" if 55 < sk < 85 else ("SELL" if 15 < sk < 45 else "NEUTRAL")})
    cci = col_map.get("CCI20")
    if cci is not None:
        cf = float(cci)
        osc_sigs.append({"name": "CCI(20)", "value": f"{cf:.1f}", "action": "BUY" if cf > 50 else ("SELL" if cf < -50 else "NEUTRAL")})
    macd_v = col_map.get("MACD.macd")
    macd_s = col_map.get("MACD.signal")
    if macd_v is not None and macd_s is not None:
        mh = float(macd_v) - float(macd_s)
        osc_sigs.append({"name": "MACD Hist", "value": f"{mh:+.2f}", "action": "BUY" if mh > 0 else ("SELL" if mh < 0 else "NEUTRAL")})
    adx = col_map.get("ADX")
    if adx is not None:
        af = float(adx)
        osc_sigs.append({"name": "ADX(14)", "value": f"{af:.1f}", "action": "BUY" if af >= 25 else "NEUTRAL"})

    ma_sigs: List[Dict[str, str]] = []
    if close > 0:
        for label, key in (("SMA(20)", "SMA20"), ("EMA(20)", "EMA20"), ("EMA(50)", "EMA50"), ("EMA(200)", "EMA200")):
            mv = col_map.get(key)
            if mv is not None:
                mf = float(mv)
                act = "BUY" if close > mf * 1.0005 else ("SELL" if close < mf * 0.9995 else "NEUTRAL")
                ma_sigs.append({"name": label, "value": f"{mf:.2f}", "action": act})
    return osc_sigs, ma_sigs


def fetch_tradingview_technicals_sync(symbol: str, snapshot: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Fetch TradingView Scanner rating & fundamentals, falling back cleanly to local OHLCV matrix."""
    global _TV_CIRCUIT_UNTIL
    cached = _TV_CACHE.get(symbol)
    if cached and (time.time() - cached[0]) < 120.0:
        return cached[1]

    market, tv_ticker = _to_tv_ticker(symbol)
    local_matrix = compute_local_tv_matrix(snapshot or {})
    if market == "global" or time.time() < _TV_CIRCUIT_UNTIL:
        return local_matrix

    try:
        candidates = (
            [f"NASDAQ:{tv_ticker}", f"NYSE:{tv_ticker}", f"AMEX:{tv_ticker}"]
            if market == "america" and ":" not in tv_ticker
            else [tv_ticker]
        )
        r = cffi_requests.post(
            f"https://scanner.tradingview.com/{market}/scan",
            json={"symbols": {"tickers": candidates}, "columns": _TV_COLUMNS},
            impersonate="chrome",
            timeout=4,
        )
        if r.status_code == 200:
            rows = r.json().get("data") or []
            if rows and rows[0].get("d"):
                matched_ticker = rows[0].get("s") or tv_ticker
                vals = rows[0]["d"]
                col_map = dict(zip(_TV_COLUMNS, vals))
                rec_all = col_map.get("Recommend.All")
                rec_ma = col_map.get("Recommend.MA")
                rec_osc = col_map.get("Recommend.Other")

                tv_osc_sigs, tv_ma_sigs = _build_tv_signals_from_columns(col_map)
                use_osc = tv_osc_sigs if (not snapshot and tv_osc_sigs) else local_matrix["oscillators"]["signals"]
                use_ma = tv_ma_sigs if (not snapshot and tv_ma_sigs) else local_matrix["moving_averages"]["signals"]
                osc_b = sum(1 for s in use_osc if s["action"] == "BUY")
                osc_n = sum(1 for s in use_osc if s["action"] == "NEUTRAL")
                osc_s = sum(1 for s in use_osc if s["action"] == "SELL")
                ma_b = sum(1 for s in use_ma if s["action"] == "BUY")
                ma_n = sum(1 for s in use_ma if s["action"] == "NEUTRAL")
                ma_s = sum(1 for s in use_ma if s["action"] == "SELL")

                out = {
                    **local_matrix,
                    "source": f"TradingView Scanner ({matched_ticker})",
                    "tv_ticker": matched_ticker,
                    "summary_rating": tv_rating_label(rec_all) if rec_all is not None else local_matrix["summary_rating"],
                    "summary_score": round(float(rec_all), 3) if rec_all is not None else local_matrix["summary_score"],
                    "oscillators": {
                        "buy": osc_b,
                        "neutral": osc_n,
                        "sell": osc_s,
                        "signals": use_osc,
                        "rating": tv_rating_label(rec_osc) if rec_osc is not None else local_matrix["oscillators"]["rating"],
                        "score": round(float(rec_osc), 3) if rec_osc is not None else local_matrix["oscillators"]["score"],
                    },
                    "moving_averages": {
                        "buy": ma_b,
                        "neutral": ma_n,
                        "sell": ma_s,
                        "signals": use_ma,
                        "rating": tv_rating_label(rec_ma) if rec_ma is not None else local_matrix["moving_averages"]["rating"],
                        "score": round(float(rec_ma), 3) if rec_ma is not None else local_matrix["moving_averages"]["score"],
                    },
                    "fundamentals": {
                        "market_cap": col_map.get("market_cap_basic"),
                        "pe_ttm": col_map.get("price_earnings_ttm"),
                        "pb_fq": col_map.get("price_book_fq"),
                        "roe_pct": col_map.get("return_on_equity"),
                        "roic_pct": col_map.get("return_on_invested_capital"),
                        "debt_to_equity": col_map.get("debt_to_equity"),
                        "fcf_ttm": col_map.get("free_cash_flow_ttm"),
                        "rev_yoy_pct": col_map.get("total_revenue_yoy_growth_ttm"),
                        "eps_yoy_pct": col_map.get("earnings_per_share_diluted_yoy_growth_ttm"),
                        "op_margin_pct": col_map.get("operating_margin_ttm"),
                        "net_margin_pct": col_map.get("net_margin_ttm"),
                        "div_yield_pct": col_map.get("dividends_yield_current"),
                        "beta_1y": col_map.get("beta_1_year"),
                    },
                    "performance": {
                        "week_pct": col_map.get("Perf.W"),
                        "month_pct": col_map.get("Perf.1M"),
                        "quarter_pct": col_map.get("Perf.3M"),
                        "year_pct": col_map.get("Perf.Y"),
                    },
                }
                _TV_CACHE[symbol] = (time.time(), out)
                return out
    except Exception:
        _TV_CIRCUIT_UNTIL = time.time() + 60.0

    return local_matrix


def _parse_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = re.sub(r"[^0-9.-]", "", str(val).replace(",", ""))
    try:
        return float(s) if s else None
    except ValueError:
        return None


def build_fiscal_scorecard(
    symbol: str,
    tv_data: Optional[Dict[str, Any]] = None,
    screener_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Build a Fiscal.ai-style 4-Pillar Quality & Valuation Scorecard (0-100)
    combining Screener.in ratios/quarters + TradingView Scanner fundamentals.
    """
    rat = (screener_data or {}).get("ratios") or {}
    q_lat = (screener_data or {}).get("quarterly_latest") or {}
    sh = (screener_data or {}).get("shareholding") or {}
    tv_f = (tv_data or {}).get("fundamentals") or {}

    pe = tv_f.get("pe_ttm") or _parse_num(rat.get("Stock P/E"))
    roe = tv_f.get("roe_pct") or _parse_num(rat.get("ROE"))
    roce = _parse_num(rat.get("ROCE"))
    roic = tv_f.get("roic_pct") or roce
    pb = tv_f.get("pb_fq")
    de = tv_f.get("debt_to_equity")
    opm = tv_f.get("op_margin_pct") or _parse_num(q_lat.get("OPM %"))
    net_m = tv_f.get("net_margin_pct")
    rev_g = tv_f.get("rev_yoy_pct")
    eps_g = tv_f.get("eps_yoy_pct")
    div_y = tv_f.get("div_yield_pct") or _parse_num(rat.get("Dividend Yield"))
    prom = _parse_num(sh.get("Promoters"))

    # 1. Profitability (0-25)
    prof = 12.0
    if roe is not None:
        prof += 7.0 if roe >= 18 else (3.5 if roe >= 12 else -4.0)
    if roic is not None:
        prof += 4.0 if roic >= 16 else (1.5 if roic >= 10 else -2.0)
    if opm is not None:
        prof += 2.0 if opm >= 18 else (-2.0 if opm < 6 else 0.0)
    prof = round(max(2.0, min(25.0, prof)), 1)

    # 2. Growth (0-25)
    growth = 12.5
    if rev_g is not None:
        growth += 6.0 if rev_g >= 15 else (3.0 if rev_g >= 6 else -3.5)
    if eps_g is not None:
        growth += 6.5 if eps_g >= 18 else (3.0 if eps_g >= 6 else -3.5)
    growth = round(max(2.0, min(25.0, growth)), 1)

    # 3. Valuation (0-25)
    val_score = 13.0
    if pe is not None and pe > 0:
        if pe <= 18:
            val_score += 8.0
        elif pe <= 28:
            val_score += 4.0
        elif pe >= 60:
            val_score -= 6.0
    if div_y is not None and div_y >= 1.5:
        val_score += 2.5
    val_score = round(max(2.0, min(25.0, val_score)), 1)

    # 4. Financial Health & Ownership (0-25)
    health = 14.0
    if de is not None:
        health += 6.0 if de <= 0.4 else (2.0 if de <= 1.0 else -5.0)
    if prom is not None and prom >= 45.0:
        health += 4.0
    health = round(max(2.0, min(25.0, health)), 1)

    total = round(prof + growth + val_score + health, 1)
    tier = "ELITE QUALITY" if total >= 76 else ("HIGH QUALITY" if total >= 62 else ("FAIR / BLEND" if total >= 46 else "CAUTIOUS"))

    metrics = {
        "pe_ttm": round(pe, 2) if pe is not None else None,
        "pb_fq": round(pb, 2) if pb is not None else None,
        "roe_pct": round(roe, 2) if roe is not None else None,
        "roic_or_roce_pct": round(roic, 2) if roic is not None else None,
        "op_margin_pct": round(opm, 2) if opm is not None else None,
        "net_margin_pct": round(net_m, 2) if net_m is not None else None,
        "rev_yoy_pct": round(rev_g, 2) if rev_g is not None else None,
        "eps_yoy_pct": round(eps_g, 2) if eps_g is not None else None,
        "debt_to_equity": round(de, 2) if de is not None else None,
        "div_yield_pct": round(div_y, 2) if div_y is not None else None,
        "promoter_pct": round(prom, 2) if prom is not None else None,
    }

    return {
        "symbol": symbol,
        "fiscal_score": total,
        "quality_tier": tier,
        "pillars": {
            "profitability": prof,
            "growth": growth,
            "valuation": val_score,
            "financial_health": health,
        },
        "metrics": metrics,
        "quarterly_period": (screener_data or {}).get("quarterly_period", ""),
        "quarterly_latest": q_lat,
        "peers": (screener_data or {}).get("peers", []),
    }

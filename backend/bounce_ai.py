"""
Early Washout Reversal & Short-Term Circuit-Bounce AI Engine (`bounce_ai.py`).

Trains a strictly causal, walk-forward ML ensemble (`HistGradientBoostingClassifier`
+ `LogisticRegression`) on real 1-year daily OHLCV bars extracted via our native
Rust/C ABI feature kernel (`backend/fast_kernel.py`), then enriches top fallen /
52W-low / climax candidates with:
  1. Official NSE Live Quote & Exchange Timestamp (`nse_equity_quote`)
  2. Official NSE Corporate Filings & UPCOMING Board Meetings (`nse_bse_mcp`)
  3. Live Screener.in Fundamentals (Market Cap, Stock P/E, Book Value, ROCE/ROE)
  4. Multi-Week Google News RSS (`when:21d`) — past sell-off cause & upcoming catalysts

Honest constraint note: no model can guarantee an upper circuit. This engine ranks
5-day washout rebound probability (`>= +8%` high OR `>= +5%` close) with verified
out-of-sample ROC-AUC, precision@top-decile, and zero-peek Patanjali/Cupid replays.
"""

from __future__ import annotations

import asyncio
import email.utils
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import numpy as np
from curl_cffi import requests as cffi_requests
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

from .accumulation_radar import EXTRA_INDIA_STOCKS, INDIA_ETFS
from .fast_kernel import (
    FEATURE_NAMES,
    benchmark_batch_extraction,
    extract_washout_features,
    get_kernel_status,
)
from .nse_bse_mcp import (
    nse_board_meetings,
    nse_corporate_announcements,
    nse_equity_quote,
    nse_market_status,
)
from .screener_tools import fetch_screener_sync
from .sectors import ALL_STOCK_SYMBOLS, SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))
_CACHE_LOCK = threading.Lock()
_RESULT_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_CACHE_TTL_SEC = 180.0
_NEWS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_POOL = ThreadPoolExecutor(max_workers=12)

# Targeted India universe: high-liquidity rebound names + top NSE equities + key ETFs
_PRIORITY_SYMBOLS = list(dict.fromkeys(
    list(EXTRA_INDIA_STOCKS.keys())
    + [
        "SUZLON.NS", "ATGL.NS", "RAILTEL.NS", "VEDL.NS", "ASHOKLEY.NS", "DALBHARAT.NS",
        "KEC.NS", "NCC.NS", "NBCC.NS", "IRB.NS", "HFCL.NS", "IDEA.NS", "BHEL.NS",
        "SAIL.NS", "NATIONALUM.NS", "PFC.NS", "RECLTD.NS", "ADANIPOWER.NS", "ADANIGREEN.NS",
        "ADANIENSOL.NS", "TATAPOWER.NS", "INDUSINDBK.NS", "BANDHANBNK.NS", "SBIN.NS",
        "TCS.NS", "INFY.NS", "WIPRO.NS", "HCLTECH.NS", "TECHM.NS", "LTIM.NS",
        "RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "AXISBANK.NS", "KOTAKBANK.NS",
        "ITC.NS", "HINDUNILVR.NS", "DABUR.NS", "TATACONSUM.NS", "DMART.NS",
        "MARUTI.NS", "M&M.NS", "BAJAJ-AUTO.NS", "HEROMOTOCO.NS", "EICHERMOT.NS",
        "SUNPHARMA.NS", "DRREDDY.NS", "CIPLA.NS", "AUROPHARMA.NS", "LAURUSLABS.NS",
        "TATASTEEL.NS", "JSWSTEEL.NS", "HINDALCO.NS", "COALINDIA.NS", "ONGC.NS",
        "BPCL.NS", "IOC.NS", "GAIL.NS", "LT.NS", "SIEMENS.NS", "HAL.NS", "BEL.NS",
        "TRENT.NS", "TITAN.NS", "ETERNAL.NS", "SWIGGY.NS", "NYKAA.NS", "MCX.NS", "BSE.NS",
        "INDIGO.NS", "ADANIPORTS.NS", "DLF.NS", "NTPC.NS", "POWERGRID.NS", "JSWENERGY.NS",
    ]
    + list(INDIA_ETFS.keys())
))

_POS_CATALYST_WORDS = (
    "buyback", "board meeting", "bonus", "split", "dividend", "order win", "contract",
    "bagged", "rebound", "rally", "surge", "jump", "upgrade", "target raised", "profit jump",
    "record", "approval", "capex", "expansion", "f&o entry", "inclusion", "turnaround", "stake buy",
)
_NEG_CAUSE_WORDS = (
    "crash", "lower circuit", "plunge", "tumble", "slump", "fell", "fall", "drop",
    "selling pressure", "sell-off", "selloff", "dump", "block deal", "pledge", "sebi",
    "penalty", "notice", "loss", "miss", "downgrade", "probe", "fraud", "f&o debut", "margin",
    "weak", "pressure", "rut", "rout",
)
_UPCOMING_WORDS = (
    "board meeting", "buyback", "upcoming", "ahead of", "to consider", "results on",
    "earnings", "dividend", "agm", "egm", "split", "bonus", "q3", "q4", "f&o",
)


def _display_name(sym: str) -> str:
    if sym in EXTRA_INDIA_STOCKS:
        return EXTRA_INDIA_STOCKS[sym]["name"]
    if sym in INDIA_ETFS:
        return INDIA_ETFS[sym]["name"]
    if sym in SYMBOL_LOOKUP:
        return SYMBOL_LOOKUP[sym]["name"]
    return sym.replace(".NS", "").replace(".BO", "")


def _sector_name(sym: str) -> str:
    if sym in EXTRA_INDIA_STOCKS:
        return EXTRA_INDIA_STOCKS[sym]["sector"]
    if sym in INDIA_ETFS:
        return INDIA_ETFS[sym]["sector"]
    if sym in SYMBOL_LOOKUP:
        return SYMBOL_LOOKUP[sym]["sector_name"]
    return "NSE Equity"


def _fetch_1y_ohlcv(sym: str) -> Tuple[str, Optional[Dict[str, np.ndarray]]]:
    """Fetch 1-year daily OHLCV arrays for strictly causal ML training & replay."""
    try:
        r = cffi_requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d",
            impersonate="chrome",
            timeout=10,
        )
        if r.status_code != 200:
            return sym, None
        res = (r.json().get("chart") or {}).get("result") or []
        if not res:
            return sym, None
        q = ((res[0].get("indicators") or {}).get("quote") or [{}])[0]
        ts = res[0].get("timestamp") or []
        o_l, h_l, l_l, c_l, v_l = [], [], [], [], []
        t_l = []
        for t, o, h, lw, c, v in zip(ts, q.get("open") or [], q.get("high") or [], q.get("low") or [], q.get("close") or [], q.get("volume") or []):
            if c is None or h is None or lw is None or c <= 0:
                continue
            t_l.append(int(t))
            o_l.append(float(o if o is not None else c))
            h_l.append(float(h))
            l_l.append(float(lw))
            c_l.append(float(c))
            v_l.append(float(v if v is not None else 0.0))
        if len(c_l) < 60:
            return sym, None
        return sym, {
            "t": np.asarray(t_l, dtype=np.int64),
            "o": np.asarray(o_l, dtype=np.float64),
            "h": np.asarray(h_l, dtype=np.float64),
            "l": np.asarray(l_l, dtype=np.float64),
            "c": np.asarray(c_l, dtype=np.float64),
            "v": np.asarray(v_l, dtype=np.float64),
        }
    except Exception:
        return sym, None


def _build_supervised_dataset(
    ohlcv_map: Dict[str, Dict[str, np.ndarray]],
    horizon: int = 5,
    high_thr: float = 0.08,
    close_thr: float = 0.05,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any]]:
    """
    Build distressed/washout supervised dataset using the native Rust/C kernel.
    Returns (X, y, ts_arr, fwd_high_ret, sym_arr, kernel_bench).
    """
    X_parts: List[np.ndarray] = []
    y_parts: List[np.ndarray] = []
    t_parts: List[np.ndarray] = []
    r_parts: List[np.ndarray] = []
    s_parts: List[np.ndarray] = []
    total_bars = 0

    t_k0 = time.perf_counter()
    feat_cache: Dict[str, np.ndarray] = {}
    for sym, arr in ohlcv_map.items():
        feats = extract_washout_features(arr["o"], arr["h"], arr["l"], arr["c"], arr["v"])
        feat_cache[sym] = feats
        total_bars += len(arr["c"])
    kernel_us = (time.perf_counter() - t_k0) * 1_000_000.0
    kernel_bench = benchmark_batch_extraction(total_bars, kernel_us)

    for sym, arr in ohlcv_map.items():
        feats = feat_cache[sym]
        c = arr["c"]
        h = arr["h"]
        t = arr["t"]
        n = len(c)
        if n <= 35 + horizon:
            continue

        # Only build labeled rows from bar 25 up to n - horizon - 1
        start = 25
        end = n - horizon
        f_sub = feats[start:end]
        # Focus specifically on distressed / 52W-low / climax setups
        mask = (
            (f_sub[:, 2] <= -2.5)     # dd_5d <= -2.5%
            | (f_sub[:, 5] <= 28.0)   # within 28% of 52W low
            | (f_sub[:, 9] >= 1.25)   # vol_ratio_20 >= 1.25x
            | (f_sub[:, 7] <= 44.0)   # RSI <= 44
        )
        sel = np.where(mask)[0]
        if len(sel) == 0:
            continue

        bar_idx = start + sel
        c0 = np.maximum(c[bar_idx], 1e-6)
        fwd_h = np.array([float(np.max(h[i + 1:i + 1 + horizon])) for i in bar_idx], dtype=np.float64)
        fwd_c = c[bar_idx + horizon]
        hi_ret = (fwd_h / c0) - 1.0
        cl_ret = (fwd_c / c0) - 1.0
        y_sub = ((hi_ret >= high_thr) | (cl_ret >= close_thr)).astype(np.int32)

        X_parts.append(f_sub[sel])
        y_parts.append(y_sub)
        t_parts.append(t[bar_idx])
        r_parts.append(hi_ret)
        s_parts.append(np.full(len(sel), sym, dtype=object))

    if not X_parts:
        empty_f = np.zeros((0, len(FEATURE_NAMES)), dtype=np.float64)
        return empty_f, np.zeros(0, dtype=np.int32), np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0, dtype=object), kernel_bench

    return (
        np.vstack(X_parts),
        np.concatenate(y_parts),
        np.concatenate(t_parts),
        np.concatenate(r_parts),
        np.concatenate(s_parts),
        {**kernel_bench, "feat_cache": feat_cache},
    )


def _fit_blend(X_tr: np.ndarray, y_tr: np.ndarray) -> Tuple[HistGradientBoostingClassifier, LogisticRegression, StandardScaler]:
    scaler = StandardScaler()
    X_tr_s = np.clip(scaler.fit_transform(X_tr), -5.0, 5.0)
    gb = HistGradientBoostingClassifier(
        max_depth=3,
        max_iter=80,
        learning_rate=0.05,
        min_samples_leaf=30,
        l2_regularization=6.0,
        random_state=42,
    )
    gb.fit(X_tr, y_tr)
    lr = LogisticRegression(C=0.4, max_iter=300, random_state=42)
    lr.fit(X_tr_s, y_tr)
    return gb, lr, scaler


def _predict_blend(
    gb: HistGradientBoostingClassifier,
    lr: LogisticRegression,
    scaler: StandardScaler,
    X_q: np.ndarray,
) -> np.ndarray:
    p_gb = gb.predict_proba(X_q)[:, 1]
    X_q_s = np.clip(scaler.transform(X_q), -5.0, 5.0)
    p_lr = lr.predict_proba(X_q_s)[:, 1]
    return np.clip(0.65 * p_gb + 0.35 * p_lr, 0.01, 0.99)


def _replay_case(
    sym: str,
    target_date_str: str,
    ohlcv_map: Dict[str, Dict[str, np.ndarray]],
    feat_cache: Dict[str, np.ndarray],
    X_all: np.ndarray,
    y_all: np.ndarray,
    t_all: np.ndarray,
) -> Optional[Dict[str, Any]]:
    """
    Strict zero-peek replay: train ONLY on bars whose forward 5-day label window
    CLOSED strictly before `target_date_str` (timestamp <= target_ts - 6 days),
    then score the crash/washout bar on `target_date_str`.
    """
    arr = ohlcv_map.get(sym)
    feats = feat_cache.get(sym)
    if arr is None or feats is None:
        return None
    dates = [datetime.fromtimestamp(int(ts), tz=IST).strftime("%Y-%m-%d") for ts in arr["t"]]
    matches = [i for i, d in enumerate(dates) if d == target_date_str]
    if not matches:
        return None
    idx = matches[0]
    target_ts = int(arr["t"][idx])
    # Require label end strictly before target_ts (purge 6 trading/calendar days -> 7 days safe)
    cutoff_ts = target_ts - 7 * 86400
    tr_mask = t_all <= cutoff_ts
    if int(np.sum(tr_mask)) < 200 or len(np.unique(y_all[tr_mask])) < 2:
        return None

    gb, lr, sc = _fit_blend(X_all[tr_mask], y_all[tr_mask])
    prob = float(_predict_blend(gb, lr, sc, feats[idx:idx + 1])[0])
    entry_close = float(arr["c"][idx])
    entry_low = float(arr["l"][idx])
    after_h = arr["h"][idx + 1:min(len(arr["h"]), idx + 6)]
    after_c = arr["c"][idx + 1:min(len(arr["c"]), idx + 6)]
    peak_after = float(np.max(after_h)) if len(after_h) else entry_close
    last_after = float(after_c[-1]) if len(after_c) else entry_close

    return {
        "symbol": sym,
        "name": _display_name(sym),
        "signal_date": target_date_str,
        "washout_low": round(entry_low, 2),
        "signal_close": round(entry_close, 2),
        "ml_prob_pct": round(prob * 100.0, 1),
        "alerted": prob >= 0.35,
        "actual_peak_after": round(peak_after, 2),
        "actual_last_after": round(last_after, 2),
        "gain_from_low_pct": round((peak_after / max(entry_low, 1e-6) - 1.0) * 100.0, 1),
        "gain_from_close_pct": round((peak_after / max(entry_close, 1e-6) - 1.0) * 100.0, 1),
        "train_bars_before_date": int(np.sum(tr_mask)),
        "zero_peek": True,
    }


def _fetch_multiweek_news(sym: str, company_name: str) -> Dict[str, Any]:
    """Read real Google News RSS headlines over the past 21 days for sell-off cause & upcoming catalysts."""
    clean_key = sym.upper()
    cached = _NEWS_CACHE.get(clean_key)
    if cached and (time.time() - cached[0]) < 600.0:
        return cached[1]

    query_term = f"{company_name.split('(')[0].strip()} NSE stock when:21d"
    url = f"https://news.google.com/rss/search?q={quote(query_term)}&hl=en-IN&gl=IN&ceid=IN:en"
    items: List[Dict[str, str]] = []
    pos_hits = 0
    neg_hits = 0
    upcoming_hits = 0
    try:
        r = cffi_requests.get(url, impersonate="chrome", timeout=7)
        if r.status_code == 200 and "<rss" in r.text[:300]:
            root = ET.fromstring(r.text)
            for it in root.findall(".//item")[:20]:
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                pub = (it.findtext("pubDate") or "").strip()
                src_el = it.find("source")
                src = (src_el.text or "").strip() if src_el is not None else "Google News"
                dt_label = pub[:16]
                sort_ts = 0.0
                try:
                    dt_obj = email.utils.parsedate_to_datetime(pub)
                    sort_ts = dt_obj.timestamp()
                    dt_label = dt_obj.astimezone(IST).strftime("%d %b %Y")
                except Exception:
                    pass
                tl = title.lower()
                tag = "NEUTRAL"
                if any(w in tl for w in _NEG_CAUSE_WORDS):
                    neg_hits += 1
                    tag = "SELL_OFF_CAUSE"
                if any(w in tl for w in _POS_CATALYST_WORDS):
                    pos_hits += 1
                    tag = "CATALYST" if tag == "NEUTRAL" else "REVERSAL_CATALYST"
                if any(w in tl for w in _UPCOMING_WORDS):
                    upcoming_hits += 1
                items.append({
                    "title": title,
                    "source": src,
                    "date": dt_label,
                    "url": link,
                    "tag": tag,
                    "_ts": str(sort_ts),
                })
    except Exception:
        pass

    items.sort(key=lambda x: float(x.get("_ts") or 0.0), reverse=True)
    for x in items:
        x.pop("_ts", None)

    selloff_news = [x for x in items if "SELL_OFF" in x["tag"]][:3]
    catalyst_news = [x for x in items if "CATALYST" in x["tag"]][:3]
    score = round(max(-10.0, min(12.0, (pos_hits * 1.6) - (neg_hits * 0.4) + (upcoming_hits * 1.8))), 1)
    payload = {
        "total_headlines_21d": len(items),
        "positive_hits": pos_hits,
        "negative_hits": neg_hits,
        "upcoming_hits": upcoming_hits,
        "catalyst_score": score,
        "selloff_headlines": selloff_news,
        "catalyst_headlines": catalyst_news,
        "latest_headlines": items[:6],
        "fetched_ist": datetime.now(IST).strftime("%H:%M:%S IST"),
    }
    _NEWS_CACHE[clean_key] = (time.time(), payload)
    return payload


def _parse_nse_date(raw: str) -> Optional[datetime]:
    for fmt in ("%d-%b-%Y", "%d-%b-%Y %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw.strip(), fmt).replace(tzinfo=IST)
        except Exception:
            continue
    return None


def _enrich_live_candidate(row: Dict[str, Any], today_date: datetime) -> Dict[str, Any]:
    sym = row["symbol"]
    clean = sym.replace(".NS", "").replace(".BO", "")
    company = row["name"]

    nse_q: Dict[str, Any] = nse_equity_quote(clean) if sym.endswith(".NS") else {"available": False}
    ann: Dict[str, Any] = nse_corporate_announcements(clean) if sym.endswith(".NS") else {"available": False, "announcements": []}
    bm: Dict[str, Any] = nse_board_meetings(clean) if sym.endswith(".NS") else {"available": False, "meetings": []}
    sc: Dict[str, Any] = fetch_screener_sync(clean) if sym.endswith(".NS") else {"available": False}
    news = _fetch_multiweek_news(sym, company)

    # Extract UPCOMING board meetings (>= today) and recent filings
    upcoming_meetings: List[Dict[str, str]] = []
    past_meetings: List[Dict[str, str]] = []
    for m in (bm.get("meetings") or [])[:12]:
        dt_m = _parse_nse_date(str(m.get("date") or ""))
        item = {
            "date": str(m.get("date") or ""),
            "purpose": str(m.get("purpose") or ""),
            "description": str(m.get("description") or "")[:140],
        }
        if dt_m and dt_m.date() >= today_date.date():
            if not any(u["date"] == item["date"] and u["purpose"] == item["purpose"] for u in upcoming_meetings):
                upcoming_meetings.append(item)
        elif len(past_meetings) < 3:
            past_meetings.append(item)

    recent_filings = [
        {
            "date": str(a.get("date") or ""),
            "category": str(a.get("category") or ""),
            "summary": str(a.get("summary") or "")[:140],
            "url": str(a.get("attachment_url") or ""),
        }
        for a in (ann.get("announcements") or [])[:5]
    ]

    # Prefer official NSE price & exact exchange timestamp when available
    live_price = float(nse_q["price"]) if (nse_q.get("available") and nse_q.get("price")) else row["price"]
    exchange_ts = str(nse_q.get("last_update_time") or row["last_bar_date"])
    feed_src = str(nse_q.get("source") or "Yahoo 1Y Daily OHLCV")
    delivery_pct = nse_q.get("delivery_pct")
    traded_val_cr = nse_q.get("traded_value_cr")
    nse_pe = nse_q.get("symbol_pe")
    sector_pe = nse_q.get("sector_pe")
    sc_ratios: Dict[str, Any] = sc.get("ratios") or {}
    sc_pe_str = sc_ratios.get("Stock P/E")
    sc_mcap = sc_ratios.get("Market Cap")
    sc_bv = sc_ratios.get("Book Value")
    sc_roce = sc_ratios.get("ROCE")
    sc_roe = sc_ratios.get("ROE")

    eff_pe: Optional[float] = None
    if isinstance(nse_pe, (int, float)) and nse_pe > 0:
        eff_pe = float(nse_pe)
    elif sc_pe_str:
        try:
            eff_pe = float(str(sc_pe_str).replace(",", "").strip())
        except ValueError:
            eff_pe = None

    # Transparent Catalyst + Quality adjustment on top of ML bounce probability
    cat_bonus = 0.0
    triggers: List[str] = list(row["base_reasons"])
    if upcoming_meetings:
        has_buyback = any("buyback" in (m["purpose"] + " " + m["description"]).lower() for m in upcoming_meetings)
        cat_bonus += 14.0 if has_buyback else 8.0
        triggers.insert(0, f"UPCOMING NSE: {upcoming_meetings[0]['purpose']} ({upcoming_meetings[0]['date']})")
    if news["catalyst_score"] >= 5.0:
        cat_bonus += 7.0
        triggers.append(f"Strong 21D news catalysts ({news['positive_hits']} pos / {news['upcoming_hits']} upcoming)")
    elif news["catalyst_score"] >= 2.0:
        cat_bonus += 3.5

    pe_adj = 0.0
    pe_flag = "N/A"
    if eff_pe is not None:
        if eff_pe <= 20.0:
            pe_adj = 6.0
            pe_flag = "VALUE P/E"
            triggers.append(f"Value P/E {eff_pe:.1f}" + (f" vs sector {sector_pe:.1f}" if sector_pe else ""))
        elif eff_pe <= 40.0:
            pe_adj = 2.0
            pe_flag = "FAIR P/E"
        elif eff_pe >= 80.0:
            pe_adj = -7.0
            pe_flag = "SPECULATIVE P/E"
            triggers.append(f"High speculative P/E {eff_pe:.0f} — strict SL required")
        else:
            pe_flag = "GROWTH P/E"

    final_score = round(max(5.0, min(98.0, row["ml_prob_pct"] + cat_bonus + pe_adj)), 1)

    return {
        **row,
        "price": round(live_price, 2),
        "pct_change": float(nse_q["pct_change"]) if (nse_q.get("available") and nse_q.get("pct_change") is not None) else row["pct_change"],
        "vwap": nse_q.get("vwap"),
        "delivery_pct": delivery_pct,
        "traded_value_cr": traded_val_cr,
        "exchange_timestamp_ist": exchange_ts,
        "feed_source": feed_src,
        "nse_live": bool(nse_q.get("available")),
        "screener": {
            "available": bool(sc.get("available")),
            "market_cap": sc_mcap,
            "stock_pe": eff_pe,
            "sector_pe": sector_pe,
            "book_value": sc_bv,
            "roce": sc_roce,
            "roe": sc_roe,
            "pe_flag": pe_flag,
            "pros": (sc.get("pros") or [])[:2],
            "cons": (sc.get("cons") or [])[:2],
            "url": sc.get("url") or f"https://www.screener.in/company/{clean}/consolidated/",
        },
        "nse_filings": {
            "upcoming_meetings": upcoming_meetings[:3],
            "past_meetings": past_meetings[:2],
            "recent_announcements": recent_filings[:3],
        },
        "news_21d": news,
        "final_conviction_score": final_score,
        "catalyst_bonus": round(cat_bonus, 1),
        "pe_adj": round(pe_adj, 1),
        "triggers": triggers[:5],
    }


def build_circuit_bounce_ai_sync(force: bool = False) -> Dict[str, Any]:
    """Train walk-forward Bounce AI on live 1Y data + enrich top candidates with NSE/Screener/News."""
    now = time.time()
    cached = _RESULT_CACHE.get("data")
    if not force and cached is not None and (now - float(_RESULT_CACHE["ts"])) < _CACHE_TTL_SEC:
        return cached

    with _CACHE_LOCK:
        now = time.time()
        cached = _RESULT_CACHE.get("data")
        if not force and cached is not None and (now - float(_RESULT_CACHE["ts"])) < _CACHE_TTL_SEC:
            return cached

        t_total = time.perf_counter()
        ms = nse_market_status()
        today_dt = datetime.now(IST)

        # Combine priority universe + remaining NSE core stocks capped cleanly for speed
        scan_syms = list(dict.fromkeys(_PRIORITY_SYMBOLS + ALL_STOCK_SYMBOLS))[:120]

        ohlcv_map: Dict[str, Dict[str, np.ndarray]] = {}
        futs = [_POOL.submit(_fetch_1y_ohlcv, s) for s in scan_syms]
        for fut in futs:
            try:
                s, arr = fut.result(timeout=14)
                if arr is not None:
                    ohlcv_map[s] = arr
            except Exception:
                continue

        X_all, y_all, t_all, r_all, _, k_info = _build_supervised_dataset(ohlcv_map, horizon=5, high_thr=0.08, close_thr=0.05)
        feat_cache: Dict[str, np.ndarray] = k_info.pop("feat_cache", {})

        # Strict chronological train/test split with 5-trading-day (7-calendar-day) purge gap
        metrics: Dict[str, Any] = {
            "train_samples": 0,
            "test_samples": 0,
            "base_rate_pct": 0.0,
            "roc_auc": None,
            "precision_top_decile_pct": None,
            "lift_x": None,
            "avg_5d_high_ret_top_decile_pct": None,
            "avg_5d_high_ret_all_pct": None,
        }
        if len(y_all) >= 300:
            t_split = int(np.quantile(t_all, 0.78))
            tr_mask = t_all <= (t_split - 7 * 86400)
            te_mask = t_all > t_split
            if int(np.sum(tr_mask)) >= 150 and int(np.sum(te_mask)) >= 60 and len(np.unique(y_all[tr_mask])) == 2:
                gb_oos, lr_oos, sc_oos = _fit_blend(X_all[tr_mask], y_all[tr_mask])
                probs_te = _predict_blend(gb_oos, lr_oos, sc_oos, X_all[te_mask])
                y_te = y_all[te_mask]
                r_te = r_all[te_mask]
                auc = float(roc_auc_score(y_te, probs_te)) if len(np.unique(y_te)) == 2 else 0.5
                base = float(np.mean(y_te))
                thr_top = float(np.quantile(probs_te, 0.90))
                top_mask = probs_te >= thr_top
                prec_top = float(np.mean(y_te[top_mask])) if np.any(top_mask) else base
                metrics = {
                    "train_samples": int(np.sum(tr_mask)),
                    "test_samples": int(np.sum(te_mask)),
                    "base_rate_pct": round(base * 100.0, 1),
                    "roc_auc": round(auc, 3),
                    "precision_top_decile_pct": round(prec_top * 100.0, 1),
                    "lift_x": round(prec_top / max(base, 1e-4), 2),
                    "avg_5d_high_ret_top_decile_pct": round(float(np.mean(r_te[top_mask])) * 100.0, 2) if np.any(top_mask) else 0.0,
                    "avg_5d_high_ret_all_pct": round(float(np.mean(r_te)) * 100.0, 2),
                    "train_end_date": datetime.fromtimestamp(t_split - 7 * 86400, tz=IST).strftime("%d %b %Y"),
                    "test_start_date": datetime.fromtimestamp(t_split, tz=IST).strftime("%d %b %Y"),
                }

        # Zero-peek historical replays for Patanjali (2026-12-30) & Cupid (2026-12-30 / 2026-12-31)
        replays: List[Dict[str, Any]] = []
        for r_sym, r_dt in (
            ("PATANJALI.NS", "2026-12-30"),
            ("CUPID.NS", "2026-12-30"),
            ("CUPID.NS", "2026-12-31"),
        ):
            rc = _replay_case(r_sym, r_dt, ohlcv_map, feat_cache, X_all, y_all, t_all)
            if rc:
                replays.append(rc)

        # Fit final live model on all labeled historical rows (or reuse persisted AutoML Champion)
        from . import automl_arena

        champ_art = automl_arena.load_champion_artifact()
        champ_reg = (automl_arena.load_registry().get("champion") or {}) if champ_art else {}
        using_automl_champ = champ_art is not None
        active_champ_info: Dict[str, Any] = {
            "source": "automl_champion" if using_automl_champ else "inline_blend",
            "id": champ_art.get("id") if champ_art else "hist_gbr_lr_blend",
            "label": champ_art.get("label") if champ_art else "HistGradientBoosting (65%) + LogisticRegression (35%)",
            "trained_at_ist": champ_art.get("trained_at_ist") if champ_art else datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "roc_auc": champ_reg.get("roc_auc") if using_automl_champ else metrics.get("roc_auc"),
            "precision_top10_pct": champ_reg.get("precision_top10_pct") if using_automl_champ else metrics.get("precision_top_decile_pct"),
            "lift_x": champ_reg.get("lift_x") if using_automl_champ else metrics.get("lift_x"),
            "selection_score": champ_reg.get("selection_score") if using_automl_champ else None,
        }

        scored_rows: List[Dict[str, Any]] = []
        if len(y_all) >= 200 and len(np.unique(y_all)) == 2:
            gb_full: Optional[HistGradientBoostingClassifier] = None
            lr_full: Optional[LogisticRegression] = None
            sc_full: Optional[StandardScaler] = None
            if not using_automl_champ:
                gb_full, lr_full, sc_full = _fit_blend(X_all, y_all)
            for sym, arr in ohlcv_map.items():
                feats = feat_cache.get(sym)
                if feats is None or len(feats) < 10:
                    continue
                last_f = feats[-1:]
                if using_automl_champ and champ_art is not None:
                    try:
                        prob = float(automl_arena.predict_with_champion(champ_art, last_f)[0])
                    except Exception:
                        if gb_full is None or lr_full is None or sc_full is None:
                            gb_full, lr_full, sc_full = _fit_blend(X_all, y_all)
                            using_automl_champ = False
                            active_champ_info["source"] = "inline_blend_fallback"
                        prob = float(_predict_blend(gb_full, lr_full, sc_full, last_f)[0])
                else:
                    assert gb_full is not None and lr_full is not None and sc_full is not None
                    prob = float(_predict_blend(gb_full, lr_full, sc_full, last_f)[0])
                c_now = float(arr["c"][-1])
                c_prev = float(arr["c"][-2]) if len(arr["c"]) >= 2 else c_now
                pct_1d = ((c_now / max(c_prev, 1e-6)) - 1.0) * 100.0
                w3_low = float(np.min(arr["l"][-3:]))
                w5_low = float(np.min(arr["l"][-5:]))
                l52 = float(np.min(arr["l"][-min(252, len(arr["l"])):]))
                h52 = float(np.max(arr["h"][-min(252, len(arr["h"])):]))
                dd5 = float(last_f[0, 2])
                dd20 = float(last_f[0, 3])
                dist_low = float(last_f[0, 5])
                rsi = float(last_f[0, 7])
                vol_r = float(last_f[0, 9])
                climax = float(last_f[0, 10])
                close_pos = float(last_f[0, 12]) * 100.0
                is_etf = sym in INDIA_ETFS

                # Focus live recommendations on fallen / 52W-low / high-volatility / climax setups
                if not (dist_low <= 30.0 or dd20 <= -10.0 or dd5 <= -3.0 or climax >= 1.5 or sym in ("PATANJALI.NS", "CUPID.NS")):
                    continue

                base_reasons: List[str] = []
                if dist_low <= 10.0:
                    base_reasons.append(f"Near 52W low (+{dist_low:.1f}%)")
                if dd20 <= -15.0:
                    base_reasons.append(f"Down {dd20:.1f}% from 20D high")
                if climax >= 2.0:
                    base_reasons.append(f"Volume climax {climax:.1f}x avg")
                if rsi <= 36.0:
                    base_reasons.append(f"Oversold RSI {rsi:.1f}")
                if close_pos >= 65.0 and pct_1d > 0:
                    base_reasons.append(f"Buyer close ({close_pos:.0f}% of range)")

                sl = round(min(w3_low, c_now * 0.96) * 0.985, 2)
                tgt = round(c_now * (1.10 if is_etf else 1.12), 2)
                scored_rows.append({
                    "symbol": sym,
                    "name": _display_name(sym),
                    "sector": _sector_name(sym),
                    "asset_type": "ETF" if is_etf else "STOCK",
                    "price": round(c_now, 2),
                    "pct_change": round(pct_1d, 2),
                    "washout_low_3d": round(w3_low, 2),
                    "washout_low_5d": round(w5_low, 2),
                    "low_52w": round(l52, 2),
                    "high_52w": round(h52, 2),
                    "dist_52w_low_pct": round(dist_low, 1),
                    "dd_5d_pct": round(dd5, 1),
                    "dd_20d_pct": round(dd20, 1),
                    "rsi14": round(rsi, 1),
                    "vol_ratio_20": round(vol_r, 2),
                    "climax_vol_3": round(climax, 2),
                    "close_pos_pct": round(close_pos, 0),
                    "ml_prob_pct": round(prob * 100.0, 1),
                    "buy_zone_low": round(min(c_now, w3_low * 1.03), 2),
                    "buy_zone_high": round(c_now * 1.015, 2),
                    "target_5d": tgt,
                    "stop_loss": sl,
                    "last_bar_date": datetime.fromtimestamp(int(arr["t"][-1]), tz=IST).strftime("%d-%b-%Y"),
                    "base_reasons": base_reasons[:3],
                })

        # Shortlist top 12 by ML probability + always include PATANJALI.NS / CUPID.NS if present
        scored_rows.sort(key=lambda x: x["ml_prob_pct"], reverse=True)
        shortlist = scored_rows[:10]
        seen_s = {r["symbol"] for r in shortlist}
        for pinned in ("PATANJALI.NS", "CUPID.NS"):
            if pinned not in seen_s:
                match = next((r for r in scored_rows if r["symbol"] == pinned), None)
                if match:
                    shortlist.append(match)
                    seen_s.add(pinned)

        # Parallel live enrichment: Official NSE Quote + NSE Filings + Screener.in + 21D News!
        enriched: List[Dict[str, Any]] = []
        efuts = [_POOL.submit(_enrich_live_candidate, r, today_dt) for r in shortlist]
        for efut in efuts:
            try:
                enriched.append(efut.result(timeout=18))
            except Exception:
                continue

        enriched.sort(key=lambda x: x["final_conviction_score"], reverse=True)

        cm_state: Dict[str, Any] = next(
            (s for s in (ms.get("states") or []) if s.get("market") == "Capital Market"),
            {},
        )
        payload = {
            "updated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "scan_elapsed_ms": round((time.perf_counter() - t_total) * 1000.0, 1),
            "nse_status": {
                "available": bool(ms.get("available")),
                "source": ms.get("source", "NSE India Official API"),
                "status": cm_state.get("status", "UNKNOWN"),
                "trade_date": cm_state.get("trade_date", ""),
                "nifty_last": cm_state.get("last"),
                "nifty_pct": cm_state.get("pct_change"),
            },
            "kernel": {**get_kernel_status(), **k_info},
            "model": {
                "architecture": active_champ_info["label"],
                "active_champion": active_champ_info,
                "target": "5-trading-day surge >= +8% intraday high OR >= +5% close after washout/52W dip",
                "symbols_trained": len(ohlcv_map),
                "total_bars_scanned": k_info.get("bars_processed", 0),
                "replay_model_note": "Zero-peek replays use fast causal HistGBR+LogReg baseline trained strictly 7+ days before each crash.",
                **metrics,
            },
            "zero_peek_replays": replays,
            "count": len(enriched),
            "items": enriched,
            "note": "No model can guarantee an upper circuit. Probabilities reflect out-of-sample 5-day surge frequency after historical sell-offs/climax bars. Always honor the washout-low stop-loss.",
        }
        if enriched:
            _RESULT_CACHE["ts"] = now
            _RESULT_CACHE["data"] = payload
        return payload


async def build_circuit_bounce_ai(force: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, build_circuit_bounce_ai_sync, force)

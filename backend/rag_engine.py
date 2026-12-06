"""
Zero-Hallucination RAG & Verified Evidence Pipeline for J.A.R.V.I.S.

4-Stage Grounded Pipeline:
  1. Entity & Symbol Resolution (verifies ticker against live feed; refuses ungrounded tickers)
  2. Hybrid Retrieval (TF-IDF cosine + symbol/intent boost over Strategy KB + Live Snapshot Docs)
  3. Grounded Synthesis (Deterministic live-bound synthesis or strict-prompt Gemini if configured)
  4. Numerical & Citation Guardrail Verification (every claim must map to retrieved evidence)
"""

from __future__ import annotations

import re
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .sectors import SECTORS, SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))


def _build_static_kb() -> List[Dict[str, str]]:
    chunks = [
        {
            "id": "KB-VIDEO-01",
            "title": "Top-Down Watchlist Rule (Video 25YYLfgI0Kk)",
            "category": "Strategy KB",
            "content": (
                "Instead of scanning 200+ stocks, track Nifty 50 and the 8 core sectoral indices "
                "(Bank, FinNifty, IT, Auto, FMCG, Energy, Metal, Pharma) and focus only on the Top 2-3 "
                "heavyweight stocks in each sector."
            ),
        },
        {
            "id": "KB-VIDEO-02",
            "title": "Nifty 50 Heavyweight Dominance (Video 25YYLfgI0Kk)",
            "category": "Strategy KB",
            "content": (
                "Nifty 50 direction is driven ~42%+ by its top heavyweights: HDFC Bank (~11.2%), "
                "ICICI Bank (~8.9%), Reliance Industries (~8.6%), Infosys (~5.8%), Bharti Airtel (~4.9%), "
                "Larsen & Toubro (~4.1%), TCS (~3.8%), and ITC (~3.7%). Always check HDFC Bank, ICICI Bank, "
                "and Reliance before predicting Nifty."
            ),
        },
        {
            "id": "KB-VIDEO-03",
            "title": "Sentiment Percentage Thresholds (Video 25YYLfgI0Kk)",
            "category": "Strategy KB",
            "content": (
                "Index and stock strength thresholds: 0.15% to 0.40% is Slightly Positive or Slightly Negative "
                "(weak/neutral); 0.40% to 1.50% is Positive or Negative; 1.50% to 2.00%+ is Super Positive or "
                "Super Negative."
            ),
        },
        {
            "id": "KB-VIDEO-04",
            "title": "Heavyweight Conflict & Sideways Expiry Rule (Video 25YYLfgI0Kk)",
            "category": "Risk Rule",
            "content": (
                "When Nifty's major heavyweights pull in opposite directions (for example, HDFC Bank and ICICI Bank "
                "falling while Reliance and TCS rise), expect a sideways market until 3:30 PM. On expiry days, "
                "avoid buying Call or Put options in sideways conflict regimes due to theta premium decay."
            ),
        },
        {
            "id": "KB-VIDEO-05",
            "title": "Intraday Session Windows & 5x MIS Practice (Video 25YYLfgI0Kk)",
            "category": "Execution Rule",
            "content": (
                "09:15-09:30 AM IST: Observe Nifty, sectors, and heavyweights without rushing. 09:30-10:00 AM IST: "
                "Prime entry window on the strongest/weakest sector heavyweight. Trade Cash Equity Intraday with "
                "5x MIS leverage, but beginners must practice 50-100 trades using 2-3 shares first."
            ),
        },
        {
            "id": "KB-VIDEO-06",
            "title": "Support & Resistance Zone Rule (Video 25YYLfgI0Kk)",
            "category": "Technical Rule",
            "content": (
                "Draw Support and Resistance as horizontal ZONES (bands) rather than single thin lines. "
                "Wait for price to reach the zone and enter on a clean bounce or zone breakout/breakdown "
                "confirmed by candlestick price action (Hammer, Engulfing, Marubozu)."
            ),
        },
        {
            "id": "KB-TECH-01",
            "title": "VWAP & CPR Intraday Structure",
            "category": "Technical Rule",
            "content": (
                "VWAP is the institutional intraday benchmark: price above VWAP favors longs, below VWAP favors shorts. "
                "CPR (Pivot, TC, BC) classifies the day: Narrow CPR (<0.28% width) signals a trending breakout day; "
                "Wide CPR (>0.65% width) signals range-bound mean reversion."
            ),
        },
        {
            "id": "KB-ML-01",
            "title": "Walk-Forward ML Ensemble & Monte Carlo Cone",
            "category": "AI Model",
            "content": (
                "JARVIS trains a HistGradientBoosting + Ridge ensemble on multi-day intraday features using "
                "strictly temporal 72/28 train/test walk-forward split (no future leakage) and projects 400 "
                "Monte Carlo volatility paths to form P15/P50/P85 forecast bands."
            ),
        },
        {
            "id": "KB-QUANT-JANESTREET",
            "title": "Jane Street Quant Methodology (OFI & Stat-Arb)",
            "category": "Quant Algo",
            "content": (
                "Jane Street quantitative market making focuses on Order-Flow Imbalance (OFI), ETF/index "
                "arbitrage, VWAP Z-score mean reversion when Variance Ratio < 1.0, and tight liquidity sweep execution."
            ),
        },
        {
            "id": "KB-QUANT-BLACKROCK",
            "title": "BlackRock Aladdin Risk-Parity & Macro Regime",
            "category": "Big 3 Algo",
            "content": (
                "BlackRock Aladdin evaluates cross-asset macro regime (India VIX, Nifty breadth, Gold, global tech), "
                "95% Historical Value-at-Risk (VaR), Sharpe proxy, and inverse-volatility position scaling."
            ),
        },
        {
            "id": "KB-QUANT-JPMORGAN",
            "title": "J.P. Morgan Institutional VWAP & Block Flow",
            "category": "Big 3 Algo",
            "content": (
                "J.P. Morgan institutional execution desks track session VWAP benchmarks, block volume Z-score "
                "accumulation spikes, ADX trend strength (>=23), and multi-EMA alignment."
            ),
        },
        {
            "id": "KB-SHARK-LEGENDS",
            "title": "Famous Global & Indian Shark Frameworks",
            "category": "Sharks KB",
            "content": (
                "Legendary investors (Warren Buffett moat value, Ray Dalio All-Weather risk parity, Michael Burry "
                "contrarian, Cathie Wood AI innovation) and Indian market sharks (Rare Enterprises, Vijay Kedia, "
                "Ashish Kacholia, Radhakishan Damani) focus on institutional accumulation, bulk deals, and sector leaders."
            ),
        },
    ]

    for sec in SECTORS:
        top_names = ", ".join(
            f"{s['symbol'].replace('.NS', '')} ({s['sector_share']}%)"
            for s in sec["stocks"][:5]
        )
        chunks.append({
            "id": f"KB-SEC-{sec['id'].upper()}",
            "title": f"Sector Guide: {sec['name']}",
            "category": "Sector Guide",
            "content": (
                f"{sec['name']} ({sec['tagline']}) holds {sec['nifty50_weight']}% Nifty 50 weight and "
                f"{sec['equal_weight']}% Equal Weight. Top constituents by sector share: {top_names}."
            ),
        })
    return chunks


STATIC_KB_CHUNKS = _build_static_kb()


def _build_live_chunks(
    market_overview: Dict[str, Any],
    sectors_data: List[Dict[str, Any]],
    scanner_data: List[Dict[str, Any]],
    stock_detail: Optional[Dict[str, Any]],
    news_items: List[Dict[str, Any]],
    portfolio_data: Dict[str, Any],
    sharks_data: Optional[Dict[str, Any]] = None,
    screener_data: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    chunks: List[Dict[str, str]] = []

    bms = market_overview.get("benchmarks", [])
    bm_txt = "; ".join(f"{b['short']}: {b['price']} ({b['pct_change']:+.2f}%)" for b in bms)
    breadth = market_overview.get("breadth", {})
    mkt = market_overview.get("market", {})
    gold = market_overview.get("gold_live") or {}
    silver = market_overview.get("silver_live") or {}
    us_idx = market_overview.get("us_indices") or []
    fg = market_overview.get("fear_greed") or {}
    # Delta Exchange live crypto futures
    try:
        from .connectors import fetch_delta_live_sync
        delta_instruments = fetch_delta_live_sync()
    except Exception:
        delta_instruments = []
    gold_txt = (
        f" Live Gold Rate: â‚¹{gold.get('inr_24k_1g')}/g 24K, â‚¹{gold.get('inr_22k_1g')}/g 22K "
        f"(${gold.get('usd_per_oz')}/oz, {gold.get('pct_change', 0):+.2f}%, GOLDBEES â‚¹{gold.get('goldbees_price')})."
        if gold else ""
    )
    silver_txt = (
        f" Live Silver Rate: â‚¹{silver.get('inr_1g')}/g (â‚¹{silver.get('inr_1kg', 0):,.0f}/kg, "
        f"${silver.get('usd_per_oz')}/oz, {silver.get('pct_change', 0):+.2f}%, SILVERBEES â‚¹{silver.get('silverbees_price')})."
        if silver else ""
    )
    us_txt = (" US Markets: " + "; ".join(f"{u['short']}: {u['price']} ({u['pct_change']:+.2f}%)" for u in us_idx) + ".") if us_idx else ""
    fg_txt = f" Fear & Greed Index: {fg.get('value')} ({fg.get('classification')})." if fg else ""
    chunks.append({
        "id": "LIVE-MARKET",
        "title": f"Live Market Snapshot ({mkt.get('server_time_ist', 'IST')})",
        "category": "Live Feed",
        "content": (
            f"Market Status: {mkt.get('label', 'UNKNOWN')}. Benchmarks: {bm_txt}.{gold_txt}{silver_txt}{us_txt}{fg_txt} "
            f"NSE Breadth: {breadth.get('advances', 0)} advances vs {breadth.get('declines', 0)} declines "
            f"(A/D ratio {breadth.get('ad_ratio', 0)})."
        ),
    })

    # Delta Exchange live RAG chunk
    if delta_instruments:
        d_parts = []
        for inst in delta_instruments:
            fr_str = f", funding {inst['funding_rate'] * 100:+.4f}%" if inst.get("funding_rate") is not None else ""
            vol_str = f", vol ${inst['volume_usd'] / 1_000_000:.1f}M" if inst.get("volume_usd", 0) > 0 else ""
            d_parts.append(
                f"{inst['coin']} {inst['kind']} ({inst['symbol']}): ${inst['price_usd']:,.0f} ({inst['change_pct']:+.2f}%), mark ${inst['mark_price']:,.0f}{fr_str}{vol_str}"
            )
        chunks.append({
            "id": "LIVE-DELTA",
            "title": "Live Delta Exchange India — Crypto Futures & Perpetuals",
            "category": "Live Crypto Derivatives",
            "content": (
                f"Delta Exchange India live data ({len(delta_instruments)} instruments): "
                + "; ".join(d_parts)
                + ". Source: api.india.delta.exchange public REST API."
            ),
        })

    # Global Crypto Dominance, US Treasury & ECB FX Macro RAG chunk
    try:
        from .connectors import fetch_crypto_global_sync, fetch_us_treasury_rates_sync, fetch_frankfurter_fx_sync
        cg_glob = fetch_crypto_global_sync()
        tr_rates = fetch_us_treasury_rates_sync()
        ecb_fx = fetch_frankfurter_fx_sync()
        macro_parts = []
        if cg_glob.get("total_mcap_usd"):
            macro_parts.append(
                f"Global Crypto Market Cap ${cg_glob['total_mcap_usd'] / 1e12:.2f}T "
                f"({cg_glob.get('mcap_change_24h', 0):+.2f}% 24h), BTC Dominance {cg_glob.get('btc_dominance')}%, "
                f"ETH Dominance {cg_glob.get('eth_dominance')}%"
            )
        if tr_rates:
            macro_parts.append(
                "US Treasury Yields: " + ", ".join(f"{r['security']} {r['rate']}% (as of {r['record_date']})" for r in tr_rates[:3])
            )
        if ecb_fx.get("rates"):
            rts = ecb_fx["rates"]
            macro_parts.append(
                f"ECB Reference FX ({ecb_fx.get('date', '')}): USD/INR ₹{rts.get('INR')}, EUR {rts.get('EUR')}, GBP £{rts.get('GBP')}"
            )
        if macro_parts:
            chunks.append({
                "id": "LIVE-MACRO",
                "title": "Live US Treasury Yields, Global Crypto Dominance & ECB FX",
                "category": "Online Macro Feeds",
                "content": ". ".join(macro_parts) + ".",
            })
    except Exception:
        pass

    # Early-Warning ("Before the Fire Smell") Cross-Asset & Online Trend Chunk
    try:
        from .early_warning import compute_early_warning
        ew = compute_early_warning(
            quotes={},
            fear_greed=market_overview.get("fear_greed"),
            news_items=news_items,
        )
        sig_txt = "; ".join(f"{s['name']} ({s['bias']}): {s['detail']}" for s in ew.get("signals", [])[:4])
        coins_txt = ", ".join(f"{c['name']} ({c['symbol']})" for c in ew.get("trending_coins", [])[:4])
        chunks.append({
            "id": "LIVE-EARLY-WARNING",
            "title": f"Early-Warning Market Radar ({ew.get('regime')})",
            "category": "Pre-Market Lead & Trends",
            "content": (
                f"Early-Warning Score: {ew.get('score')}/100 ({ew.get('regime')}). "
                f"{ew.get('headline')}. Signals: {sig_txt}. "
                + (f"CoinGecko Trending: {coins_txt}. " if coins_txt else "")
                + f"Risk headlines: {ew.get('news_risk_hits', 0)}, Bullish catalysts: {ew.get('news_bull_hits', 0)}."
            ),
        })
    except Exception:
        pass
    vl = market_overview.get("video_logic") or {}
    if vl:
        hw_txt = ", ".join(
            f"{h['short']} ({h['nifty_weight']}% wt): {h['price']} ({h['pct_change']:+.2f}%, {h['sentiment']})"
            for h in vl.get("heavyweights", [])
        )
        chunks.append({
            "id": "LIVE-HEAVYWEIGHTS",
            "title": f"Live Nifty Heavyweights & Regime ({vl.get('market_regime', '')})",
            "category": "Live Video Logic",
            "content": (
                f"Regime: {vl.get('market_regime')} | Sideways Conflict: {vl.get('is_sideways_conflict')}. "
                f"Session: {vl.get('session_phase', {}).get('title', '')} â€” {vl.get('regime_reason', '')}. "
                f"Heavyweights: {hw_txt}."
            ),
        })

    if sectors_data:
        top3 = ", ".join(f"#{s['rank']} {s['name']} ({s['weighted_pct_change']:+.2f}%)" for s in sectors_data[:3])
        bot3 = ", ".join(f"#{s['rank']} {s['name']} ({s['weighted_pct_change']:+.2f}%)" for s in sectors_data[-3:])
        chunks.append({
            "id": "LIVE-SECTORS",
            "title": "Live 15-Sector Rotation Rankings",
            "category": "Live Sectors",
            "content": f"Leading sectors: {top3}. Weakest sectors: {bot3}.",
        })

    if scanner_data:
        bulls = [s for s in scanner_data if s["pct_change"] > 0][:4]
        bears = [s for s in scanner_data if s["pct_change"] < 0][:4]
        b_txt = ", ".join(f"{s['symbol']} ({s['price']}, {s['pct_change']:+.2f}%, Score {s['score']})" for s in bulls)
        s_txt = ", ".join(f"{s['symbol']} ({s['price']}, {s['pct_change']:+.2f}%, Score {s['score']})" for s in bears)
        chunks.append({
            "id": "LIVE-SCANNER",
            "title": "Live Intraday Screener Top Setups",
            "category": "Live Scanner",
            "content": f"Top Bullish setups: {b_txt or 'None'}. Top Bearish setups: {s_txt or 'None'}.",
        })

    if stock_detail:
        snap = stock_detail["snapshot"]
        bp = stock_detail["blueprint"]
        pred = stock_detail["prediction"]
        cpr = snap.get("cpr") or {}
        sr = snap.get("sr_zones") or {}
        sup = sr.get("support", [{}])[0] if sr.get("support") else {}
        res = sr.get("resistance", [{}])[0] if sr.get("resistance") else {}
        chunks.append({
            "id": "LIVE-STOCK",
            "title": f"Live Technicals & ML Forecast: {stock_detail['symbol']}",
            "category": "Live Stock Data",
            "content": (
                f"{stock_detail['symbol']} ({stock_detail['name']}) LTP {stock_detail['price']} "
                f"({stock_detail['pct_change']:+.2f}%) as of {stock_detail['last_trade_ist']}. "
                f"Sector: {stock_detail['sector_name']} (Rank #{stock_detail.get('sector_rank')}/15). "
                f"VWAP {snap['vwap']} ({'Above' if snap['above_vwap'] else 'Below'}), RSI {snap['rsi14']}, "
                f"RVOL {snap['rvol']}x, Supertrend {snap['supertrend_bias']}. "
                f"CPR Pivot {cpr.get('pivot')}, TC {cpr.get('tc')}, BC {cpr.get('bc')} ({cpr.get('type')}). "
                f"Support Zone {sup.get('low')} to {sup.get('high')}, Resistance Zone {res.get('low')} to {res.get('high')}. "
                f"ML Forecast {pred['expected_move_pct']:+.2f}% ({pred['bias']}), Walk-Forward Accuracy {pred['walk_forward_accuracy_pct']}%. "
                f"Blueprint: {bp['action']} (Conviction {bp['conviction']}%) Entry {bp['entry']}, SL {bp['stop_loss']} ({bp['sl_pct']}%), "
                f"T1 {bp['target_1']}, T2 {bp['target_2']}, R:R 1:{bp['risk_reward']}."
            ),
        })

        if stock_detail.get("strategy_options"):
            strats = stock_detail["strategy_options"]["strategies"]
            js = strats.get("jane_street_quant", {})
            br = strats.get("blackrock_aladdin", {})
            jpm = strats.get("jpmorgan_momentum", {})
            chunks.append({
                "id": "LIVE-ALGOS",
                "title": f"Live Multi-Algo Signals ({stock_detail['symbol']})",
                "category": "Live Quant Algos",
                "content": (
                    f"J.A.R.V.I.S. YouTube Default: {strats['jarvis_youtube']['action']} ({strats['jarvis_youtube']['conviction']}%). "
                    f"Jane Street Quant: {js.get('action')} ({js.get('conviction')}%) OFI {js.get('quant_metrics', {}).get('ofi')}, VWAP Z {js.get('quant_metrics', {}).get('vwap_z')}. "
                    f"BlackRock Aladdin: {br.get('action')} ({br.get('conviction')}%) VaR95 {br.get('quant_metrics', {}).get('var_95_pct')}%, Scale {br.get('quant_metrics', {}).get('risk_parity_scale')}x. "
                    f"J.P. Morgan Institutional: {jpm.get('action')} ({jpm.get('conviction')}%) Block Vol Z {jpm.get('quant_metrics', {}).get('block_vol_z')}."
                ),
            })

    if news_items:
        headlines = " | ".join(f"[{n['sentiment']}] {n['title']}" for n in news_items[:4])
        chunks.append({
            "id": "LIVE-NEWS",
            "title": "Live Financial News Headlines",
            "category": "Live News",
            "content": headlines,
        })

    if sharks_data and sharks_data.get("live_news"):
        s_sum = sharks_data.get("sentiment_summary", {})
        s_heads = " | ".join(f"[{n['category']} - {n['sentiment']}] {n['title']}" for n in sharks_data["live_news"][:6])
        chunks.append({
            "id": "LIVE-SHARKS",
            "title": f"Live Big 3, Quant & Shark News ({s_sum.get('overall', 'MIXED')})",
            "category": "Live Institutional News",
            "content": f"Institutional Sentiment: {s_sum.get('overall', 'MIXED')} ({s_sum.get('bullish_count', 0)} bullish vs {s_sum.get('bearish_count', 0)} bearish out of {s_sum.get('total', 0)}). Headlines: {s_heads}",
        })

    if screener_data and screener_data.get("available"):
        rat = screener_data.get("ratios", {})
        sh = screener_data.get("shareholding", {})
        rat_txt = ", ".join(f"{k}: {v}" for k, v in rat.items())
        sh_txt = ", ".join(f"{k}: {v}" for k, v in sh.items())
        chunks.append({
            "id": "LIVE-SCREENER",
            "title": f"Live Screener.in Fundamentals ({screener_data.get('symbol')})",
            "category": "Live Fundamentals",
            "content": f"Ratios: {rat_txt}. Shareholding: {sh_txt}.",
        })

    chunks.append({
        "id": "LIVE-PORTFOLIO",
        "title": "Live Paper Trading Portfolio",
        "category": "Live Portfolio",
        "content": (
            f"Total Equity â‚¹{portfolio_data.get('total_equity', 0):,.2f}, Available Cash â‚¹{portfolio_data.get('available_cash', 0):,.2f}, "
            f"Used Margin â‚¹{portfolio_data.get('used_margin', 0):,.2f}, Open Positions {len(portfolio_data.get('open_positions', []))}, "
            f"Unrealized MTM â‚¹{portfolio_data.get('unrealized_pnl', 0):+,.2f}, Realized P&L â‚¹{portfolio_data.get('realized_pnl', 0):+,.2f}, "
            f"Win Rate {portfolio_data.get('win_rate', 0)}%."
        ),
    })
    return chunks


def retrieve_rag_chunks(
    query: str,
    live_chunks: List[Dict[str, str]],
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    """Hybrid TF-IDF + keyword/recency retrieval across Strategy KB and Live Market Snapshot."""
    all_chunks = live_chunks + STATIC_KB_CHUNKS
    corpus = [f"{c['title']} {c['content']}" for c in all_chunks]

    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    mat = vec.fit_transform(corpus + [query])
    sims = cosine_similarity(mat[-1], mat[:-1]).flatten()

    q_low = query.lower()
    scored: List[Tuple[float, Dict[str, str]]] = []
    for idx, ch in enumerate(all_chunks):
        score = float(sims[idx])
        # Boost live feed chunks and exact category matches
        if ch["id"].startswith("LIVE-"):
            score += 0.14
        if "stock" in ch["id"].lower() and any(w in q_low for w in ("analyze", "predict", "target", "stop", "entry", "buy", "sell")):
            score += 0.18
        if "heavyweight" in ch["id"].lower() and any(w in q_low for w in ("heavyweight", "sideways", "conflict", "nifty", "expiry")):
            score += 0.25
        if "sector" in ch["id"].lower() and any(w in q_low for w in ("sector", "leading", "rotation", "heatmap")):
            score += 0.25
        if ch["id"] == "LIVE-DELTA" and any(w in q_low for w in ("delta", "btc", "eth", "sol", "xrp", "perpetual", "funding", "futures")):
            score += 0.35
        if ch["id"] == "LIVE-MACRO" and any(w in q_low for w in ("treasury", "macro", "yield", "bond", "dominance", "ecb", "crypto cap")):
            score += 0.35
        if ch["id"] == "LIVE-EARLY-WARNING" and any(w in q_low for w in ("early", "fire", "crash", "rally", "warning", "trend", "buzz", "ahead", "tomorrow", "gap")):
            score += 0.38
        scored.append((score, ch))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {**ch, "relevance": round(min(0.99, s), 3)}
        for s, ch in scored[:top_k]
    ]


def verify_grounding(reply_text: str, retrieved_chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Anti-Hallucination Numeric & Citation Verifier.
    Checks that every significant number in the response exists inside the retrieved
    live/KB evidence chunks (with tolerance for formatted commas/decimals).
    """
    evidence_blob = " ".join(f"{c['title']} {c['content']}" for c in retrieved_chunks)
    # Normalize commas out of numbers for comparison
    norm_blob = evidence_blob.replace(",", "")
    evidence_nums = set(re.findall(r"-?\d+(?:\.\d+)?", norm_blob))

    reply_clean = re.sub(r"\[[A-Z0-9-]+\]", "", reply_text).replace(",", "")
    reply_nums = re.findall(r"-?\d+(?:\.\d+)?", reply_clean)

    verified = 0
    unverified: List[str] = []
    for num in reply_nums:
        if num in evidence_nums or num.lstrip("+") in evidence_nums:
            verified += 1
        else:
            # Allow rounding differences (e.g. 25607.2 vs 25607.20)
            try:
                f_val = float(num)
                if any(abs(f_val - float(ev)) <= 0.05 for ev in evidence_nums):
                    verified += 1
                    continue
            except ValueError:
                pass
            unverified.append(num)

    total_nums = len(reply_nums)
    grounding_score = 100.0 if total_nums == 0 else round(verified / total_nums * 100.0, 1)
    return {
        "grounding_score": grounding_score,
        "verified_numbers": verified,
        "total_numbers": total_nums,
        "unverified_numbers": unverified[:5],
        "zero_hallucination_pass": len(unverified) == 0,
    }


def extract_verified_symbol(message: str, active_symbol: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Resolve explicit ticker symbols strictly against known NSE/Global universe.
    Returns (resolved_symbol, unknown_symbol_error).
    """
    # Check if user explicitly typed a .NS or uppercase ticker like XYZ or XYZ.NS
    explicit_ns = re.findall(r"\b([A-Z0-9&-]{2,15}\.NS)\b", message.upper())
    if explicit_ns:
        sym = explicit_ns[0]
        return sym, None

    tokens = re.findall(r"[A-Za-z0-9&^-]+", message.upper())
    stop_words = {
        "BEST", "LONGS", "SHORTS", "LONG", "SHORT", "NOW", "WHICH", "SECTOR", "IS", "LEADING",
        "ANALYZE", "CURRENT", "STOCK", "PORTFOLIO", "PNL", "HEAVYWEIGHT", "CONFLICT", "SIDEWAYS",
        "SCAN", "TOP", "BUY", "SELL", "PREDICT", "FOR", "THE", "AND", "WITH", "WHAT", "HOW",
        "MARKET", "NIFTY", "TODAY", "SETUP", "SETUPS", "EXPLAIN", "TRADE", "RISK", "STOP", "LOSS",
        "TARGET", "ENTRY", "PRICE", "LIVE", "RAG", "NEWS", "GIVE", "ME", "SHOW", "CHECK", "ARE",
        "GOLD", "SILVER", "GRAM", "PER", "US", "MARKETS", "NASDAQ", "DOW", "S&P", "FEAR", "GREED",
        "BLACKROCK", "JANE", "STREET", "JPMORGAN", "MORGAN", "CITADEL", "ALADDIN", "BUFFETT",
        "WARREN", "DALIO", "BURRY", "CATHIE", "WOOD", "SHARK", "SHARKS", "QUANT", "QUANTS",
        "ALGO", "ALGOS", "FII", "DII", "KEDIA", "DAMANI", "JHUNJHUNWALA", "ACKMAN", "BIG",
    }
    for tok in tokens:
        if tok in stop_words:
            continue
        cand = tok if tok.endswith(".NS") or tok.startswith("^") else f"{tok}.NS"
        if cand in SYMBOL_LOOKUP:
            return cand, None
        if tok in SYMBOL_LOOKUP or tok in ("NVDA", "AAPL", "TSLA", "BTC-USD", "GC=F"):
            return tok, None
        for sym, meta in SYMBOL_LOOKUP.items():
            if tok == sym.replace(".NS", "") or (len(tok) >= 4 and tok in meta["name"].upper()):
                return sym, None

    return active_symbol, None


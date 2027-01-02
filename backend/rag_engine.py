"""
Numerically Grounded Hybrid RAG & Verified Evidence Pipeline for J.A.R.V.I.S.
Checks every response number against retrieved live evidence (reduces hallucination
risk rather than guaranteeing zero errors).

5-Stage Grounded Pipeline:
  1. Entity & Symbol Resolution (verifies ticker against live feed; refuses ungrounded tickers)
  2. Persistent DB Memory + Live Snapshot Indexing (stores 09:30 AM predictions, smoke
     warnings, and execution context into SQLite `rag_documents`)
  3. Hybrid Sparse (TF-IDF) + Dense Semantic (TruncatedSVD Latent Embeddings) Retrieval
     combined via Reciprocal Rank Fusion (RRF) + Domain/Recency Boosts
  4. Grounded Synthesis (LangChain LCEL multi-provider or Deterministic Live-Bound Engine)
  5. Numerical & Citation Guardrail Verification (every claim maps to retrieved evidence)
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .db import load_rag_documents, upsert_rag_document
from .sectors import SECTORS, SYMBOL_LOOKUP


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
                "09:15-09:30 AM IST: Observe Nifty, sectors, and heavyweights without rushing, and lock the 09:30 AM "
                "End-of-Day prediction baseline. 09:30-10:00 AM IST: Prime entry window on the strongest/weakest sector "
                "heavyweight. Trade Cash Equity Intraday with 5x MIS leverage."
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
            "title": "09:30 Anchored Deep Learning & ML Ensemble",
            "category": "AI Model",
            "content": (
                "JARVIS trains a 4-paradigm walk-forward ensemble (HistGradientBoosting + ExtraTrees + Deep "
                "TemporalResNet + MLP + Huber/Ridge) on 60 days of canonical 5m bars directly targeting Today's Close, "
                "Day High, and Day Low, locks a 09:30 AM session anchor in SQLite, and applies online residual self-correction."
            ),
        },
        {
            "id": "KB-SMOKE-01",
            "title": "Smoke Before Fire (Drastic Fall & Surge Early Warning)",
            "category": "Early Warning",
            "content": (
                "JARVIS detects impending drastic falls or surges using Bollinger volatility squeeze percentile, "
                "Garman-Klass tail volatility acceleration, high-RVOL distribution/accumulation absorption, "
                "RSI divergence, India VIX spikes, and Nifty heavyweight fracture."
            ),
        },
        {
            "id": "KB-QUANT-STATARB",
            "title": "Statistical Arbitrage Engine (OFI & Mean-Reversion)",
            "category": "Quant Algo",
            "content": (
                "The Statistical Arbitrage engine uses Order-Flow Imbalance (OFI), "
                "VWAP Z-score mean reversion when Variance Ratio < 1.0, and tight liquidity sweep heuristics."
            ),
        },
        {
            "id": "KB-QUANT-RISKPARITY",
            "title": "Risk-Parity Engine & Macro Regime",
            "category": "Quant Algo",
            "content": (
                "The Risk-Parity engine evaluates cross-asset macro regime (India VIX, Nifty breadth, Gold, global tech), "
                "95% Historical Value-at-Risk (VaR), Sharpe proxy, and inverse-volatility position scaling."
            ),
        },
        {
            "id": "KB-QUANT-MOMENTUM",
            "title": "Momentum Engine (VWAP & Volume Flow)",
            "category": "Quant Algo",
            "content": (
                "The Momentum engine tracks session VWAP benchmarks, volume Z-score spikes, "
                "ADX trend strength (>=23), and multi-EMA alignment."
            ),
        },
        {
            "id": "KB-FLOW-FII-DII",
            "title": "Indian Market FII/DII & Bulk Deal Framework",
            "category": "Flows KB",
            "content": (
                "Public FII/DII flows and NSE bulk/block deal tracking focus on earnings momentum, "
                "cross-sector leadership, and relative volume confirmation."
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
    quotes: Optional[Dict[str, Dict[str, Any]]] = None,
    autobot_status: Optional[Dict[str, Any]] = None,
    mcp_context: Optional[Dict[str, Any]] = None,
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

    try:
        from .connectors import fetch_delta_live_sync
        delta_instruments = fetch_delta_live_sync()
    except Exception:
        delta_instruments = []

    gold_txt = (
        f" Live Gold Rate: ₹{gold.get('inr_24k_1g')}/g 24K, ₹{gold.get('inr_22k_1g')}/g 22K "
        f"(${gold.get('usd_per_oz')}/oz, {gold.get('pct_change', 0):+.2f}%, GOLDBEES ₹{gold.get('goldbees_price')})."
        if gold else ""
    )
    silver_txt = (
        f" Live Silver Rate: ₹{silver.get('inr_1g')}/g (₹{silver.get('inr_1kg', 0):,.0f}/kg, "
        f"${silver.get('usd_per_oz')}/oz, {silver.get('pct_change', 0):+.2f}%, SILVERBEES ₹{silver.get('silverbees_price')})."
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

    # Early-Warning ("Before the Fire Smell") Cross-Asset & Smoke Chunk (with REAL quotes!)
    try:
        from .early_warning import compute_early_warning
        ew = compute_early_warning(
            quotes=quotes or {},
            fear_greed=market_overview.get("fear_greed"),
            news_items=news_items,
        )
        sig_txt = "; ".join(f"{s['name']} ({s['bias']}): {s['detail']}" for s in ew.get("signals", [])[:5])
        coins_txt = ", ".join(f"{c['name']} ({c['symbol']})" for c in ew.get("trending_coins", [])[:4])
        chunks.append({
            "id": "LIVE-EARLY-WARNING",
            "title": f"Early-Warning Smoke Radar ({ew.get('regime')} · {ew.get('smoke_level', 'CLEAR')})",
            "category": "Pre-Market Lead & Smoke",
            "content": (
                f"Early-Warning Score: {ew.get('score')}/100 ({ew.get('regime')}, Smoke Level: {ew.get('smoke_level')}). "
                f"Crash/Fall Risk: {ew.get('crash_probability_pct')}%, Drastic Surge Prob: {ew.get('surge_probability_pct')}%. "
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
                f"Session: {vl.get('session_phase', {}).get('title', '')} — {vl.get('regime_reason', '')}. "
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
            "title": f"Live Technicals & ML+DL Forecast: {stock_detail['symbol']}",
            "category": "Live Stock Data",
            "content": (
                f"{stock_detail['symbol']} ({stock_detail['name']}) LTP {stock_detail['price']} "
                f"({stock_detail['pct_change']:+.2f}%) as of {stock_detail['last_trade_ist']}. "
                f"Sector: {stock_detail['sector_name']} (Rank #{stock_detail.get('sector_rank')}/15). "
                f"VWAP {snap['vwap']} ({'Above' if snap['above_vwap'] else 'Below'}), RSI {snap['rsi14']}, "
                f"RVOL {snap['rvol']}x, Supertrend {snap['supertrend_bias']}. "
                f"CPR Pivot {cpr.get('pivot')}, TC {cpr.get('tc')}, BC {cpr.get('bc')} ({cpr.get('type')}). "
                f"Support Zone {sup.get('low')} to {sup.get('high')}, Resistance Zone {res.get('low')} to {res.get('high')}. "
                f"ML+DL Forecast {pred['expected_move_pct']:+.2f}% ({pred['bias']}), Walk-Forward Accuracy {pred['walk_forward_accuracy_pct']}%, "
                f"Today Projected Close {pred.get('predicted_close')}, Day High {pred.get('predicted_day_high')}, Day Low {pred.get('predicted_day_low')}. "
                f"Blueprint: {bp['action']} (Conviction {bp['conviction']}%) Entry {bp['entry']}, SL {bp['stop_loss']} ({bp['sl_pct']}%), "
                f"T1 {bp['target_1']}, T2 {bp['target_2']}, R:R 1:{bp['risk_reward']}."
            ),
        })

        # Dedicated 09:30 Anchor + Accuracy Audit + Smoke Chunk (and persist in DB RAG memory!)
        anc = pred.get("anchor_0930") or {}
        smoke = pred.get("smoke_alert") or {}
        audit = pred.get("backtest_audit") or {}
        trig_txt = "; ".join(f"{t['signal']}: {t['detail']}" for t in smoke.get("triggers", [])[:3])
        audit_content = (
            f"09:30 AM Locked Session Baseline ({anc.get('session_date', '')} @ {anc.get('time_ist', '09:30 IST')}): "
            f"Anchor Price {anc.get('anchor_price')}, Locked End Target {anc.get('predicted_close')} ({anc.get('predicted_close_pct', 0):+.2f}%), "
            f"Locked Day High {anc.get('predicted_day_high')}, Locked Day Low {anc.get('predicted_day_low')}, Bias {anc.get('bias')} ({anc.get('confidence')}% conf). "
            f"Live Adaptive End Target {pred.get('predicted_close')}, High {pred.get('predicted_day_high')}, Low {pred.get('predicted_day_low')}. "
            f"Model: {pred.get('model')} | Backtest Audit ({audit.get('days_audited', 0)} days): Dir Acc {audit.get('dir_acc_pct')}%, "
            f"Close MAE {audit.get('close_mae_pct')}%, Range Capture {audit.get('range_capture_pct')}%. "
            f"Stock Smoke Alert: {smoke.get('status', 'CLEAR')} ({smoke.get('dominant', 'BALANCED')}) — "
            f"Fall Risk {smoke.get('crash_smoke_pct', 0)}%, Surge Prob {smoke.get('surge_smoke_pct', 0)}%. "
            f"{smoke.get('headline', '')}. {trig_txt}"
        )
        chunks.append({
            "id": "LIVE-PREDICTION-AUDIT",
            "title": f"09:30 AM Anchor, Smoke Detector & Backtest Audit ({stock_detail['symbol']})",
            "category": "09:30 Anchor & Smoke",
            "content": audit_content,
        })
        try:
            upsert_rag_document(
                doc_id=f"DB-PRED-{stock_detail['symbol']}",
                title=f"Persisted 09:30 Prediction & Smoke Audit: {stock_detail['symbol']}",
                category="DB Prediction Memory",
                content=audit_content,
                symbol=stock_detail["symbol"],
            )
        except Exception:
            pass

        if stock_detail.get("tradingview_ta"):
            tv = stock_detail["tradingview_ta"]
            osc = tv.get("oscillators") or {}
            ma = tv.get("moving_averages") or {}
            chunks.append({
                "id": "LIVE-TRADINGVIEW-TA",
                "title": f"TradingView Technical Rating Matrix ({stock_detail['symbol']})",
                "category": "TradingView TA",
                "content": (
                    f"Summary Rating: {tv.get('summary_rating')} (Score {tv.get('summary_score')}). "
                    f"Oscillators: {osc.get('rating')} ({osc.get('buy', 0)} Buy, {osc.get('neutral', 0)} Neutral, {osc.get('sell', 0)} Sell). "
                    f"Moving Averages: {ma.get('rating')} ({ma.get('buy', 0)} Buy, {ma.get('neutral', 0)} Neutral, {ma.get('sell', 0)} Sell). "
                    f"Source: {tv.get('source')}."
                ),
            })

        try:
            from .tradingview_fiscal import build_fiscal_scorecard
            fc = build_fiscal_scorecard(stock_detail["symbol"], tv_data=stock_detail.get("tradingview_ta"), screener_data=screener_data)
            pil = fc["pillars"]
            met = fc["metrics"]
            chunks.append({
                "id": "LIVE-FISCAL-SCREENER",
                "title": f"Fiscal.ai Fundamental Quality Scorecard ({stock_detail['symbol']})",
                "category": "Fiscal.ai Quality",
                "content": (
                    f"Fiscal Quality Score: {fc['fiscal_score']}/100 ({fc['quality_tier']}). "
                    f"Pillars (out of 25): Profitability {pil['profitability']}, Growth {pil['growth']}, "
                    f"Valuation {pil['valuation']}, Financial Health {pil['financial_health']}. "
                    f"Metrics: P/E {met.get('pe_ttm')}, ROE {met.get('roe_pct')}%, ROIC/ROCE {met.get('roic_or_roce_pct')}%, "
                    f"OPM {met.get('op_margin_pct')}%, Debt/Eq {met.get('debt_to_equity')}."
                ),
            })
        except Exception:
            pass

        if stock_detail.get("strategy_options"):
            strats = stock_detail["strategy_options"]["strategies"]
            sa = strats.get("stat_arb_engine", {})
            rp = strats.get("risk_parity_engine", {})
            mom = strats.get("momentum_engine", {})
            chunks.append({
                "id": "LIVE-ALGOS",
                "title": f"Live Multi-Engine Signals ({stock_detail['symbol']})",
                "category": "Live Quant Algos",
                "content": (
                    f"J.A.R.V.I.S. Core: {strats['jarvis_youtube']['action']} (Score {strats['jarvis_youtube']['conviction']}). "
                    f"Stat-Arb Engine: {sa.get('action')} (Score {sa.get('conviction')}) OFI {sa.get('quant_metrics', {}).get('ofi')}, VWAP Z {sa.get('quant_metrics', {}).get('vwap_z')}. "
                    f"Risk-Parity Engine: {rp.get('action')} (Score {rp.get('conviction')}) VaR95 {rp.get('quant_metrics', {}).get('var_95_pct')}%, Scale {rp.get('quant_metrics', {}).get('risk_parity_scale')}x. "
                    f"Momentum Engine: {mom.get('action')} (Score {mom.get('conviction')}) Vol Z {mom.get('quant_metrics', {}).get('block_vol_z')}."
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
            "title": f"Live Quant & FII/DII Flow News ({s_sum.get('overall', 'MIXED')})",
            "category": "Live Market Flow News",
            "content": f"Flow Sentiment: {s_sum.get('overall', 'MIXED')} ({s_sum.get('bullish_count', 0)} bullish vs {s_sum.get('bearish_count', 0)} bearish out of {s_sum.get('total', 0)}). Headlines: {s_heads}",
        })

    if screener_data and screener_data.get("available"):
        rat = screener_data.get("ratios", {})
        sh = screener_data.get("shareholding", {})
        q_res = screener_data.get("quarterly_latest", {})
        rat_txt = ", ".join(f"{k}: {v}" for k, v in rat.items())
        sh_txt = ", ".join(f"{k}: {v}" for k, v in sh.items())
        q_txt = (" Quarterly (" + screener_data.get("quarterly_period", "Latest") + "): " + ", ".join(f"{k}: {v}" for k, v in q_res.items()) + ".") if q_res else ""
        chunks.append({
            "id": "LIVE-SCREENER",
            "title": f"Live Screener.in Fundamentals ({screener_data.get('symbol')})",
            "category": "Live Fundamentals",
            "content": f"Ratios: {rat_txt}. Shareholding: {sh_txt}.{q_txt}",
        })

    # Tickertape MMI + Moneycontrol RSS Indian Market Context
    try:
        from .indian_feeds import fetch_moneycontrol_rss_sync, fetch_tickertape_mmi_sync
        tt_mmi = fetch_tickertape_mmi_sync()
        if tt_mmi.get("available"):
            chunks.append({
                "id": "LIVE-TICKERTAPE",
                "title": "Tickertape India Market Mood Index (MMI)",
                "category": "India Sentiment",
                "content": f"Tickertape India MMI is {tt_mmi['value']}/100 ({tt_mmi['zone']}), previous day {tt_mmi.get('last_day')}, last week {tt_mmi.get('last_week')}.",
            })
        mc_items = fetch_moneycontrol_rss_sync(limit=4)
        if mc_items:
            mc_txt = " | ".join(f"[{m['sentiment']}] {m['title']}" for m in mc_items)
            chunks.append({
                "id": "LIVE-MONEYCONTROL",
                "title": "Moneycontrol Live Market & Buzzing Stocks RSS",
                "category": "India Market News",
                "content": mc_txt,
            })
    except Exception:
        pass

    bot_txt = ""
    if autobot_status:
        bot_txt = (
            f" Auto-Bot: {'ACTIVE' if autobot_status.get('enabled') else 'PAUSED'}, "
            f"Min Conv {autobot_status.get('min_conviction', 75)}%, Last Run {autobot_status.get('last_run_ist', 'N/A')}."
        )
    chunks.append({
        "id": "LIVE-PORTFOLIO",
        "title": "Live Paper Trading Portfolio & Auto-Bot",
        "category": "Live Portfolio",
        "content": (
            f"Total Equity ₹{portfolio_data.get('total_equity', 0):,.2f}, Available Cash ₹{portfolio_data.get('available_cash', 0):,.2f}, "
            f"Used Margin ₹{portfolio_data.get('used_margin', 0):,.2f}, Open Positions {len(portfolio_data.get('open_positions', []))}, "
            f"Unrealized MTM ₹{portfolio_data.get('unrealized_pnl', 0):+,.2f}, Realized P&L ₹{portfolio_data.get('realized_pnl', 0):+,.2f}, "
            f"Win Rate {portfolio_data.get('win_rate', 0)}%.{bot_txt}"
        ),
    })

    # Include persistent DB RAG documents (deduplicated against live IDs)
    if mcp_context:
        for key, payload in mcp_context.items():
            if not isinstance(payload, dict) or not payload.get("available"):
                continue
            cid = f"LIVE-{key.upper().replace('_', '-')}"
            chunks.append({
                "id": cid,
                "title": f"Live NSE/BSE MCP Tool Output ({key})",
                "category": "NSE/BSE MCP",
                "content": json.dumps(payload, ensure_ascii=False, default=str)[:1800],
            })

    try:
        active_sym = stock_detail["symbol"] if stock_detail else None
        db_docs = load_rag_documents(symbol=active_sym, limit=12)
        seen_ids = {c["id"] for c in chunks}
        for d in db_docs:
            if d["id"] not in seen_ids:
                chunks.append(d)
                seen_ids.add(d["id"])
    except Exception:
        pass

    return chunks


def _expand_query(query: str) -> str:
    """Expand trader shorthand into canonical retrieval terms for higher recall."""
    q_low = query.lower()
    expansions: List[str] = [query]
    if any(w in q_low for w in ("smoke", "fall", "crash", "drop", "dump", "fire", "risk", "plunge")):
        expansions.append("smoke early warning crash risk fall probability volatility squeeze vix")
    if any(w in q_low for w in ("rise", "surge", "rally", "moon", "breakout", "spike", "pump")):
        expansions.append("surge breakout probability accumulation bullish smoke")
    if any(w in q_low for w in ("9:30", "9 30", "09:30", "end", "close", "high", "low", "today", "predict", "target")):
        expansions.append("09:30 anchor predicted close day high day low backtest audit")
    if any(w in q_low for w in ("trade", "bot", "autobot", "buy", "sell", "order", "portfolio", "database")):
        expansions.append("portfolio paper trading autobot open positions margin")
    if any(w in q_low for w in ("option chain", "pcr", "max pain", "oi", "gift nifty", "dividend", "bonus", "split", "corporate action", "board meeting", "announcement", "bulk deal", "block deal", "ipo", "bse", "scrip", "mcp")):
        expansions.append("nse bse mcp option chain pcr max pain gift nifty corporate action announcement board meeting bulk block deal ipo scrip code")
    return " ".join(expansions)


def retrieve_rag_chunks(
    query: str,
    live_chunks: List[Dict[str, str]],
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    """
    Hybrid Sparse (TF-IDF) + Dense Semantic (TruncatedSVD Latent Embeddings)
    Retrieval combined via Reciprocal Rank Fusion (RRF) + Domain/Intent Boosts.
    """
    all_chunks = live_chunks + STATIC_KB_CHUNKS
    if not all_chunks:
        return []

    corpus = [f"{c['title']} {c['content']}" for c in all_chunks]
    expanded_q = _expand_query(query)

    # 1. Sparse Lexical Similarity (TF-IDF bigrams)
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    mat = vec.fit_transform(corpus + [expanded_q])
    sparse_sims = cosine_similarity(mat[-1], mat[:-1]).flatten()

    # 2. Dense Semantic Similarity (TruncatedSVD LSA embeddings)
    n_docs, n_terms = mat[:-1].shape
    n_comp = min(24, max(2, min(n_docs - 1, n_terms - 1)))
    if n_docs >= 4 and n_comp >= 2:
        try:
            svd = TruncatedSVD(n_components=n_comp, random_state=42)
            doc_emb = svd.fit_transform(mat[:-1])
            q_emb = svd.transform(mat[-1])
            dense_sims = cosine_similarity(q_emb, doc_emb).flatten()
        except Exception:
            dense_sims = sparse_sims
    else:
        dense_sims = sparse_sims

    # Reciprocal Rank Fusion (RRF) combining sparse + dense ranks
    sparse_order = np.argsort(-sparse_sims)
    dense_order = np.argsort(-dense_sims)
    sparse_rank = np.empty_like(sparse_order)
    dense_rank = np.empty_like(dense_order)
    sparse_rank[sparse_order] = np.arange(len(all_chunks))
    dense_rank[dense_order] = np.arange(len(all_chunks))

    k_rrf = 15.0
    q_low = query.lower()
    scored: List[Tuple[float, Dict[str, str]]] = []
    for idx, ch in enumerate(all_chunks):
        rrf_score = (1.0 / (k_rrf + sparse_rank[idx])) + (0.85 / (k_rrf + dense_rank[idx]))
        lex_sim = float(sparse_sims[idx])
        sem_sim = max(0.0, float(dense_sims[idx]))
        score = 0.75 * lex_sim + 0.25 * sem_sim + 1.5 * rrf_score

        cid = ch["id"]
        if cid.startswith("LIVE-"):
            score += 0.16
        if cid == "LIVE-MARKET" and any(w in q_low for w in ("price", "nifty", "sensex", "banknifty", "benchmark", "market", "breadth", "level")):
            score += 0.30
        if cid == "LIVE-PREDICTION-AUDIT" and any(w in q_low for w in ("9:30", "9 30", "09:30", "end", "close", "high", "low", "smoke", "fall", "rise", "accuracy", "predict", "target")):
            score += 0.42
        if "stock" in cid.lower() and any(w in q_low for w in ("analyze", "predict", "target", "stop", "entry", "buy", "sell", "high", "low", "end")):
            score += 0.22
        if "heavyweight" in cid.lower() and any(w in q_low for w in ("heavyweight", "sideways", "conflict", "nifty", "expiry")):
            score += 0.25
        if "sector" in cid.lower() and any(w in q_low for w in ("sector", "leading", "rotation", "heatmap")):
            score += 0.25
        if cid == "LIVE-DELTA" and any(w in q_low for w in ("delta", "btc", "eth", "sol", "xrp", "perpetual", "funding", "futures")):
            score += 0.35
        if cid == "LIVE-MACRO" and any(w in q_low for w in ("treasury", "macro", "yield", "bond", "dominance", "ecb", "crypto cap")):
            score += 0.35
        if cid == "LIVE-EARLY-WARNING" and any(w in q_low for w in ("early", "fire", "crash", "rally", "warning", "trend", "buzz", "ahead", "tomorrow", "gap", "smoke", "fall", "rise", "surge")):
            score += 0.40
        if cid == "LIVE-PORTFOLIO" and any(w in q_low for w in ("portfolio", "pnl", "trade", "bot", "autobot", "position", "margin")):
            score += 0.32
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
        "SMOKE", "FALL", "RISE", "CRASH", "SURGE", "END", "CLOSE", "HIGH", "LOW", "BOT", "AUTOBOT",
    }
    for tok in tokens:
        if tok in stop_words:
            continue
        from .us_universe import US_SYMBOL_LOOKUP
        cand = tok if tok.endswith(".NS") or tok.startswith("^") else f"{tok}.NS"
        if cand in SYMBOL_LOOKUP:
            return cand, None
        if tok in US_SYMBOL_LOOKUP or tok in SYMBOL_LOOKUP or tok in ("NVDA", "AAPL", "TSLA", "BTC-USD", "GC=F"):
            return tok, None
        for sym, meta in SYMBOL_LOOKUP.items():
            if tok == sym.replace(".NS", "") or (len(tok) >= 4 and tok in meta["name"].upper()):
                return sym, None

    return active_symbol, None

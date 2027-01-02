"""
J.A.R.V.I.S. AI Co-Pilot — Numerically Grounded Hybrid RAG Analyst.
Orchestrates:
  Stage 1: Entity & Symbol Resolution (refuses unknown/ungrounded symbols)
  Stage 2: Hybrid RAG Retrieval over Strategy KB + Live Market Chunks
  Stage 3: Numerically Grounded Synthesis (deterministic or strict-prompt LLM)
  Stage 4: Numeric & Citation Guardrail Verification
"""

from __future__ import annotations

from typing import Any, Dict, List

from .guardrails import run_input_guardrails, run_output_guardrails
from .langchain_pipeline import run_langchain_rag_synthesis
from .market_data import fetch_live_news
from .rag_engine import (
    _build_live_chunks,
    extract_verified_symbol,
    retrieve_rag_chunks,
)
from .screener_tools import fetch_screener


async def answer_jarvis_query(
    message: str,
    active_symbol: str,
    market_overview: Dict[str, Any],
    sectors_data: List[Dict[str, Any]],
    scanner_data: List[Dict[str, Any]],
    stock_detail_fn,
    portfolio_data: Dict[str, Any],
    sharks_data: Dict[str, Any] | None = None,
    quotes: Dict[str, Dict[str, Any]] | None = None,
    autobot_status: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    pipeline_trace: List[Dict[str, str]] = []

    # Stage 0: Input Guardrails (length, injection shield, compliance, PII/secret redaction)
    ig = run_input_guardrails(message)
    if not ig.allowed:
        return {
            "reply": f"**GUARDRAIL BLOCKED:** {ig.blocked_reason}",
            "suggested_symbol": active_symbol,
            "citations": [],
            "grounding": {"grounding_score": 100.0, "verified_numbers": 0, "total_numbers": 0, "unverified_numbers": [], "zero_hallucination_pass": True},
            "guardrails": {"input": ig.to_dict(), "output": {"passed": True, "flags": ["input_blocked"]}},
            "langchain": {"provider": "blocked", "model": "guardrail", "latency_ms": ig.latency_ms, "guardrail_rejected": True},
            "pipeline_trace": [{"stage": "0. Input Guardrail", "status": "BLOCKED", "detail": ", ".join(ig.flags) or ig.blocked_reason}],
            "retrieved_chunks": [],
        }

    message = ig.sanitized_text
    q = message.lower().strip()
    pipeline_trace.append({
        "stage": "0. Input Guardrail",
        "status": "PASS",
        "detail": f"Clean ({ig.latency_ms:.1f}ms" + (f", {ig.redactions_count} redacted)" if ig.redactions_count else ")"),
    })

    # Stage 1: Entity & Symbol Resolution
    resolved_sym, err_msg = extract_verified_symbol(message, active_symbol)
    target_sym: str = resolved_sym or active_symbol
    pipeline_trace.append({
        "stage": "1. Entity Resolution",
        "status": "VERIFIED" if not err_msg else "REFUSED",
        "detail": f"Resolved target symbol: {target_sym}" if not err_msg else err_msg,
    })

    # Fetch live stock + live news + Screener.in fundamentals
    stock_detail = None
    news_items: List[Dict[str, Any]] = []
    macro_news_items: List[Dict[str, Any]] = []
    screener_data: Dict[str, Any] = {}
    try:
        from .market_data import fetch_macro_political_news
        macro_res = await fetch_macro_political_news(symbol="^NSEI", quotes=quotes)
        macro_news_items = macro_res.get("items", [])
    except Exception:
        macro_news_items = []
    try:
        stock_detail = await stock_detail_fn(target_sym, "5m")
        news_items = await fetch_live_news(target_sym)
        screener_data = await fetch_screener(target_sym)
    except Exception as exc:
        # Strict no-hallucination refusal if target symbol cannot be fetched live
        if target_sym != active_symbol:
            return {
                "reply": f"**DATA UNAVAILABLE [GUARDRAIL]:** Could not fetch verified live market data for `{target_sym}` ({exc}). No numbers were generated.",
                "suggested_symbol": active_symbol,
                "citations": [],
                "grounding": {"grounding_score": 100.0, "verified_numbers": 0, "total_numbers": 0, "unverified_numbers": [], "zero_hallucination_pass": True},
                "pipeline_trace": pipeline_trace + [{"stage": "2. Live Fetch Guardrail", "status": "BLOCKED", "detail": str(exc)}],
                "retrieved_chunks": [],
            }

    # Stage 1b: Optional Live NSE & BSE MCP Tool Fetch when query needs exchange filings/OI/GIFT/BSE
    mcp_context: Dict[str, Any] = {}
    mcp_triggers = (
        "option chain", "pcr", "max pain", "gift nifty", "corporate action",
        "dividend", "bonus", "split", "announcement", "filing", "board meeting",
        "bulk deal", "block deal", "large deal", "ipo", "bse", "scrip code", "nse mcp", "mcp",
    )
    if any(k in q for k in mcp_triggers):
        try:
            from .nse_bse_mcp import call_mcp_tool
            base_sym = target_sym.replace(".NS", "").replace(".BO", "").replace("^", "")
            if any(k in q for k in ("option chain", "pcr", "max pain")):
                oc_sym = "BANKNIFTY" if "banknifty" in q or "bank nifty" in q else ("NIFTY" if "nifty" in q or base_sym in ("NSEI", "BSESN") else base_sym)
                mcp_context["nse_mcp_option_chain"] = call_mcp_tool("nse_option_chain_summary", {"symbol": oc_sym})
            if any(k in q for k in ("gift nifty", "nse status", "market status", "mcp")):
                mcp_context["nse_mcp_status"] = call_mcp_tool("nse_market_status", {})
            if any(k in q for k in ("corporate action", "dividend", "bonus", "split")):
                mcp_context["nse_mcp_actions"] = call_mcp_tool("nse_corporate_actions", {"symbol": "" if base_sym in ("NSEI", "BSESN") else base_sym, "limit": 6})
            if any(k in q for k in ("announcement", "filing")):
                mcp_context["nse_mcp_announcements"] = call_mcp_tool("nse_corporate_announcements", {"symbol": "" if base_sym in ("NSEI", "BSESN") else base_sym, "days": 60, "limit": 5})
            if "board meeting" in q:
                mcp_context["nse_mcp_board_meetings"] = call_mcp_tool("nse_board_meetings", {"symbol": "" if base_sym in ("NSEI", "BSESN") else base_sym, "limit": 5})
            if any(k in q for k in ("bulk deal", "block deal", "large deal")):
                mcp_context["nse_mcp_deals"] = call_mcp_tool("nse_bulk_block_deals", {"limit": 6})
            if "ipo" in q:
                mcp_context["nse_mcp_ipos"] = call_mcp_tool("nse_upcoming_ipos", {})
            if any(k in q for k in ("bse", "scrip code")):
                mcp_context["bse_mcp_lookup"] = call_mcp_tool("bse_scrip_lookup", {"query": base_sym if base_sym not in ("NSEI", "BSESN") else "RELIANCE"})
                mcp_context["bse_mcp_quote"] = call_mcp_tool("bse_stock_quote", {"symbol": base_sym if base_sym not in ("NSEI", "BSESN") else "RELIANCE"})
        except Exception:
            pass

    # Stage 2: Build Live Snapshot Chunks + Hybrid Sparse/Dense RAG Retrieval (RRF)
    live_chunks = _build_live_chunks(
        market_overview=market_overview,
        sectors_data=sectors_data,
        scanner_data=scanner_data,
        stock_detail=stock_detail,
        news_items=news_items or macro_news_items,
        portfolio_data=portfolio_data,
        sharks_data=sharks_data,
        screener_data=screener_data,
        quotes=quotes,
        autobot_status=autobot_status,
        mcp_context=mcp_context or None,
    )
    retrieved = retrieve_rag_chunks(message, live_chunks, top_k=6)
    pipeline_trace.append({
        "stage": "2. Hybrid Sparse+Dense RAG (RRF)",
        "status": "PASS",
        "detail": f"Retrieved {len(retrieved)} chunks: {', '.join(c['id'] for c in retrieved)}",
    })

    # Stage 3: LangChain LCEL Multi-Provider RAG Synthesis (with Deterministic Fallback)
    reply_text = ""
    synthesis_mode = "Deterministic Live-Bound Engine"
    suggested_sym = target_sym or active_symbol

    lc_res = run_langchain_rag_synthesis(message, retrieved)
    if lc_res["ok"] and lc_res["text"]:
        reply_text = lc_res["text"]
        synthesis_mode = f"LangChain LCEL ({lc_res['provider']}:{lc_res['model']}, {lc_res['latency_ms']}ms)"
    elif lc_res.get("guardrail_rejected"):
        pipeline_trace.append({
            "stage": "3a. LLM Output Guardrail",
            "status": "REJECTED",
            "detail": f"{lc_res['provider']} output failed numeric grounding; falling back to Deterministic Engine",
        })

    if not reply_text:
        nifty = next((b for b in market_overview.get("benchmarks", []) if b["symbol"] == "^NSEI"), None)
        nifty_pct = nifty["pct_change"] if nifty else 0.0
        nifty_price = nifty["price"] if nifty else 0.0
        vlogic = market_overview.get("video_logic") or {}

        if any(k in q for k in ("stat-arb", "stat arb", "risk-parity", "risk parity", "momentum", "shark", "quant", "fii", "dii", "macro", "algo")):
            s_sum = (sharks_data or {}).get("sentiment_summary", {})
            s_news = (sharks_data or {}).get("live_news", [])[:4]
            lines = [
                "**Multi-Engine Quant & Public Flow Intelligence** `[LIVE-SHARKS]` `[KB-QUANT-STATARB]` `[KB-QUANT-RISKPARITY]` `[KB-QUANT-MOMENTUM]`",
                f"- **Public Flow News Sentiment:** `{s_sum.get('overall', 'MIXED')}` ({s_sum.get('bullish_count', 0)} bullish vs {s_sum.get('bearish_count', 0)} bearish out of {s_sum.get('total', 0)} live headlines).",
            ]
            if stock_detail and stock_detail.get("strategy_options"):
                strats = stock_detail["strategy_options"]["strategies"]
                sa = strats.get("stat_arb_engine", {})
                rp = strats.get("risk_parity_engine", {})
                mom = strats.get("momentum_engine", {})
                lines.extend([
                    "",
                    f"**Multi-Engine Heuristic Comparison for `{target_sym}`:**",
                    f"- **J.A.R.V.I.S. Core (Default):** `{strats['jarvis_youtube']['action']}` (Signal Score {strats['jarvis_youtube']['conviction']})",
                    f"- **Statistical Arbitrage Engine (OFI/Mean-Reversion):** `{sa.get('action')}` (Score {sa.get('conviction')}) | OFI `{sa.get('quant_metrics', {}).get('ofi')}`, VWAP Z `{sa.get('quant_metrics', {}).get('vwap_z')}`",
                    f"- **Risk-Parity Engine (Macro & VaR):** `{rp.get('action')}` (Score {rp.get('conviction')}) | VaR95 `{rp.get('quant_metrics', {}).get('var_95_pct')}%`, Scale `{rp.get('quant_metrics', {}).get('risk_parity_scale')}x`",
                    f"- **Momentum Engine (VWAP & Flow):** `{mom.get('action')}` (Score {mom.get('conviction')}) | Vol Z `{mom.get('quant_metrics', {}).get('block_vol_z')}`",
                ])
            if s_news:
                lines.append("")
                lines.append("**Latest Live Shark / FII-DII Headlines:**")
                for n in s_news:
                    lines.append(f"- `[{n['category']} · {n['sentiment']}]` {n['title']}")
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("gold", "silver", "metal", "gram", "us market", "nasdaq", "s&p", "dow", "fear", "greed")):
            gold = market_overview.get("gold_live") or {}
            silver = market_overview.get("silver_live") or {}
            us_idx = market_overview.get("us_indices") or []
            fg = market_overview.get("fear_greed") or {}
            lines = ["**Live Precious Metals (Per Gram) & US Markets** `[LIVE-MARKET]`"]
            if gold:
                lines.append(
                    f"- **Gold (`GC=F`):** `₹{gold.get('inr_24k_1g')}/g` (24K) · `₹{gold.get('inr_22k_1g')}/g` (22K) | Global `${gold.get('usd_per_oz')}/oz` ({gold.get('pct_change', 0):+.2f}%) | GOLDBEES `₹{gold.get('goldbees_price')}`"
                )
            if silver:
                lines.append(
                    f"- **Silver (`SI=F`):** `₹{silver.get('inr_1g')}/g` (`₹{silver.get('inr_1kg', 0):,.0f}/kg`) | Global `${silver.get('usd_per_oz')}/oz` ({silver.get('pct_change', 0):+.2f}%) | SILVERBEES `₹{silver.get('silverbees_price')}`"
                )
            if us_idx:
                lines.append("")
                lines.append("**US Benchmark Markets:**")
                for u in us_idx:
                    lines.append(f"- **{u['short']} (`{u['symbol']}`):** `{u['price']:,.2f}` ({u['pct_change']:+.2f}%)")
            if fg:
                lines.append(f"- **Global Fear & Greed Index:** `{fg.get('value')}` (**{fg.get('classification')}**)")
            suggested_sym = "GC=F" if "gold" in q else ("SI=F" if "silver" in q else "^GSPC")
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("delta", "btc futures", "eth futures", "perpetual", "funding rate", "crypto futures", "delta exchange")):
            from .connectors import fetch_delta_live_sync
            delta_instruments = fetch_delta_live_sync()
            lines = ["**Delta Exchange India — Live Crypto Futures & Perpetuals** `[LIVE-DELTA]`"]
            if delta_instruments:
                for inst in delta_instruments:
                    sign = "+" if inst["change_pct"] >= 0 else ""
                    funding_str = ""
                    if inst.get("funding_rate") is not None:
                        funding_str = f" | Funding: `{inst['funding_rate'] * 100:+.4f}%`"
                    vol_str = f" | Vol: `${inst['volume_usd'] / 1_000_000:.1f}M`" if inst.get("volume_usd", 0) > 0 else ""
                    lines.append(
                        f"- **{inst['coin']} {inst['kind']}** (`{inst['symbol']}`):"
                        f" `${inst['price_usd']:,.0f}`"
                        f" ({sign}{inst['change_pct']:.2f}%)"
                        f" · Mark `${inst['mark_price']:,.0f}`"
                        f"{funding_str}{vol_str}"
                    )
                lines.append("")
                lines.append("*Source: Delta Exchange India Public REST API (api.india.delta.exchange) — no API key required for market data.*")
                lines.append("*Add Delta API Key & Secret in Connectors → Plugins tab to enable wallet & order features.*")
            else:
                lines.append("- Delta Exchange India feed unavailable. Check internet connectivity to api.india.delta.exchange.")
            suggested_sym = "BTC-USD"
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("treasury", "bond yield", "dominance", "crypto cap", "ecb", "macro")):
            from .connectors import fetch_crypto_global_sync, fetch_us_treasury_rates_sync, fetch_frankfurter_fx_sync
            cg = fetch_crypto_global_sync()
            tr = fetch_us_treasury_rates_sync()
            ecb = fetch_frankfurter_fx_sync()
            lines = ["**Live Global Macro, US Treasury Yields & Crypto Dominance** `[LIVE-MACRO]`"]
            if tr:
                lines.append("")
                lines.append("**Official US Treasury Average Interest Rates:**")
                for r in tr[:3]:
                    lines.append(f"- **{r['security']}:** `{r['rate']}%` (as of `{r['record_date']}`)")
            if cg.get("total_mcap_usd"):
                lines.append("")
                lines.append(
                    f"- **Global Crypto Market Cap:** `${cg['total_mcap_usd'] / 1e12:.2f}T` ({cg.get('mcap_change_24h', 0):+.2f}% 24h)"
                )
                lines.append(f"- **BTC Dominance:** `{cg.get('btc_dominance')}%` · **ETH Dominance:** `{cg.get('eth_dominance')}%`")
            if ecb.get("rates"):
                rts = ecb["rates"]
                lines.append(f"- **ECB Reference FX ({ecb.get('date', '')}):** USD/INR `₹{rts.get('INR')}` · EUR `{rts.get('EUR')}` · GBP `£{rts.get('GBP')}`")
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("early warning", "fire", "crash", "ahead", "tomorrow", "gap up", "gap down", "trending", "smoke", "drastic")):
            from .early_warning import compute_early_warning
            from .market_data import fetch_all_quotes_sync
            ew = compute_early_warning(
                quotes=quotes or fetch_all_quotes_sync(force=False),
                fear_greed=market_overview.get("fear_greed"),
                news_items=news_items,
            )
            lines = [
                f"**Early-Warning & Smoke Radar ('Before the Fire') — `{ew['regime']}` ({ew.get('smoke_level', 'CLEAR')})** `[LIVE-EARLY-WARNING]`",
                f"- **Early-Warning Score:** `{ew['score']}/100` | **Crash/Fall Risk:** `{ew.get('crash_probability_pct')}%` | **Drastic Surge Prob:** `{ew.get('surge_probability_pct')}%`",
                f"- **Summary:** {ew['headline']}",
            ]
            if stock_detail and stock_detail.get("prediction", {}).get("smoke_alert"):
                sm = stock_detail["prediction"]["smoke_alert"]
                lines.append(
                    f"- **`{target_sym}` Microstructure Smoke (`{sm.get('status')}`):** Fall Risk `{sm.get('crash_smoke_pct')}%` · Surge Prob `{sm.get('surge_smoke_pct')}%` — {sm.get('headline')} `[LIVE-PREDICTION-AUDIT]`"
                )
            lines.extend(["", "**Leading Cross-Asset & Trend Signals:**"])
            for s in ew.get("signals", []):
                lines.append(f"- **{s['name']} (`{s['bias']}`):** {s['detail']}")
            if ew.get("trending_coins"):
                tc = ", ".join(f"`{c['symbol']}` ({c['name']})" for c in ew["trending_coins"][:4])
                lines.append(f"- **CoinGecko Live Trending:** {tc}")
            lines.append(f"- **News Catalyst Balance:** `{ew.get('news_bull_hits', 0)}` bullish vs `{ew.get('news_risk_hits', 0)}` risk headlines.")
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("heavyweight", "sideways", "conflict", "regime", "nifty move", "expiry")):
            lines = [
                f"**Nifty 50 Regime (`{vlogic.get('market_regime', 'SELECTIVE')}`)** `[LIVE-HEAVYWEIGHTS]` — Nifty `{nifty_price:,.2f}` ({nifty_pct:+.2f}%, {vlogic.get('nifty_sentiment', {}).get('label', '')})",
                f"- **Session Window:** {vlogic.get('session_phase', {}).get('title', '')} — {vlogic.get('session_phase', {}).get('guidance', '')} `[KB-VIDEO-05]`",
                f"- **Deduction:** {vlogic.get('regime_reason', '')} `[KB-VIDEO-04]`",
                "",
                "**Top Nifty Heavyweight Tug-of-War:** `[LIVE-HEAVYWEIGHTS]`",
            ]
            for hw in vlogic.get("heavyweights", [])[:6]:
                lines.append(f"- `{hw['short']}` ({hw['nifty_weight']}% wt): ₹{hw['price']:,.2f} (**{hw['pct_change']:+.2f}%** · {hw['sentiment']})")
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("sector", "leading", "rotation", "heatmap", "strongest")):
            top3 = sectors_data[:3]
            bot3 = sectors_data[-3:][::-1]
            lines = [
                f"**Nifty 50** is at `{nifty_price:,.2f}` ({nifty_pct:+.2f}%) `[LIVE-MARKET]`.",
                "",
                "**Leading Sectors (Top-Down Longs):** `[LIVE-SECTORS]` `[KB-VIDEO-01]`",
            ]
            for s in top3:
                leader = s["top_mover"]
                lines.append(
                    f"- **{s['name']}** ({s['weighted_pct_change']:+.2f}%, Nifty Wt {s['nifty50_weight']}%) — Leader: `{leader['symbol']}` ({leader['pct_change']:+.2f}%)"
                )
            lines.append("")
            lines.append("**Weakest Sectors (Top-Down Shorts):** `[LIVE-SECTORS]`")
            for s in bot3:
                laggard = s["worst_mover"]
                lines.append(
                    f"- **{s['name']}** ({s['weighted_pct_change']:+.2f}%) — Laggard: `{laggard['symbol']}` ({laggard['pct_change']:+.2f}%)"
                )
            suggested_sym = top3[0]["top_mover"]["symbol"] if top3 else active_symbol
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("scan", "best", "top pick", "long", "short", "buy", "sell", "setup", "opportunity")):
            if "short" in q or "sell" in q or "bear" in q:
                picks = sorted([s for s in scanner_data if s["pct_change"] < 0], key=lambda x: x["score"], reverse=True)[:5]
                heading = "**Top Bearish / Short Intraday Candidates (Live):** `[LIVE-SCANNER]`"
            else:
                picks = sorted([s for s in scanner_data if s["pct_change"] > 0], key=lambda x: x["score"], reverse=True)[:5]
                heading = "**Top Bullish / Long Intraday Candidates (Live):** `[LIVE-SCANNER]`"
            if not picks:
                picks = scanner_data[:5]
            lines = [
                f"Market Bias: **{'BULLISH' if nifty_pct >= 0 else 'BEARISH'}** (Nifty `{nifty_price:,.2f}`, {nifty_pct:+.2f}%) `[LIVE-MARKET]`",
                "",
                heading,
            ]
            for p in picks:
                lines.append(
                    f"- `{p['symbol']}` ({p['sector_name']}) — ₹{p['price']:,.2f} ({p['pct_change']:+.2f}%) | Score `{p['score']}` | {p['tag']}"
                )
            suggested_sym = picks[0]["symbol"] if picks else active_symbol
            reply_text = "\n".join(lines)

        elif mcp_context:
            lines = ["**NSE & BSE MCP Live Exchange Intelligence**"]
            if "nse_mcp_status" in mcp_context and mcp_context["nse_mcp_status"].get("available"):
                st = mcp_context["nse_mcp_status"]
                gn = st.get("gift_nifty") or {}
                mc = st.get("india_market_cap") or {}
                lines.append("`[LIVE-NSE-MCP-STATUS]`")
                if gn.get("price") is not None:
                    lines.append(f"- **GIFT Nifty:** `{gn['price']}` ({gn.get('pct_change', 0):+.2f}%, Expiry `{gn.get('expiry', '—')}`)")
                if mc.get("lakh_cr_inr") is not None:
                    lines.append(f"- **India Total Market Cap:** `₹{mc['lakh_cr_inr']}` Lakh Cr (`${mc.get('trillion_usd', '—')}T`)")
                for ms in (st.get("states") or [])[:3]:
                    lines.append(f"- **{ms.get('market')}:** `{ms.get('status')}` ({ms.get('trade_date', '')})")
            if "nse_mcp_option_chain" in mcp_context and mcp_context["nse_mcp_option_chain"].get("available"):
                oc = mcp_context["nse_mcp_option_chain"]
                lines.append("")
                lines.append(f"**Option Chain — `{oc.get('symbol')}` (Expiry `{oc.get('expiry')}`)** `[LIVE-NSE-MCP-OPTION-CHAIN]`")
                lines.append(f"- **Spot:** `{oc.get('spot_price')}` | **PCR (OI):** `{oc.get('pcr_oi')}` ({oc.get('oi_bias')}) | **Max Pain:** `{oc.get('max_pain_strike')}` | **ATM IV:** `{oc.get('atm_iv_pct')}%`")
                cw = ", ".join(f"`{w['strike']}` ({w['oi']})" for w in (oc.get("resistance_call_walls") or [])[:3])
                pw = ", ".join(f"`{w['strike']}` ({w['oi']})" for w in (oc.get("support_put_walls") or [])[:3])
                if cw:
                    lines.append(f"- **Call OI Walls (Resistance):** {cw}")
                if pw:
                    lines.append(f"- **Put OI Walls (Support):** {pw}")
            if "nse_mcp_actions" in mcp_context and mcp_context["nse_mcp_actions"].get("available"):
                acts = (mcp_context["nse_mcp_actions"].get("actions") or [])[:5]
                lines.append("")
                lines.append(f"**NSE Corporate Actions (`{mcp_context['nse_mcp_actions'].get('symbol')}`)** `[LIVE-NSE-MCP-ACTIONS]`")
                for a in acts:
                    lines.append(f"- `{a.get('ex_date')}` **{a.get('symbol')}** — {a.get('subject')}")
            if "nse_mcp_announcements" in mcp_context and mcp_context["nse_mcp_announcements"].get("available"):
                anns = (mcp_context["nse_mcp_announcements"].get("announcements") or [])[:4]
                lines.append("")
                lines.append(f"**NSE Official Filings (`{mcp_context['nse_mcp_announcements'].get('symbol')}`)** `[LIVE-NSE-MCP-ANNOUNCEMENTS]`")
                for a in anns:
                    lines.append(f"- `{a.get('date')}` **{a.get('category')}** — {a.get('summary', '')[:120]}")
            if "nse_mcp_board_meetings" in mcp_context and mcp_context["nse_mcp_board_meetings"].get("available"):
                bms = (mcp_context["nse_mcp_board_meetings"].get("meetings") or [])[:4]
                lines.append("")
                lines.append("**NSE Board Meetings** `[LIVE-NSE-MCP-BOARD-MEETINGS]`")
                for m in bms:
                    lines.append(f"- `{m.get('date')}` **{m.get('symbol')}** — {m.get('purpose')}")
            if "nse_mcp_deals" in mcp_context and mcp_context["nse_mcp_deals"].get("available"):
                dl = mcp_context["nse_mcp_deals"]
                lines.append("")
                lines.append(f"**NSE Bulk & Block Deals (`{dl.get('as_on_date')}`)** `[LIVE-NSE-MCP-DEALS]`")
                lines.append(f"- Counts: Bulk `{dl.get('bulk_deals_total')}` · Block `{dl.get('block_deals_total')}` · Short `{dl.get('short_deals_total')}`")
                for row in (dl.get("bulk_deals") or [])[:4]:
                    lines.append(f"- **{row.get('side')}** `{row.get('symbol')}` qty `{row.get('qty')}` @ `{row.get('price')}` ({row.get('client')})")
            if "bse_mcp_lookup" in mcp_context or "bse_mcp_quote" in mcp_context:
                lk = mcp_context.get("bse_mcp_lookup") or {}
                bq = mcp_context.get("bse_mcp_quote") or {}
                lines.append("")
                lines.append("**BSE Scrip & Exchange Quote** `[LIVE-BSE-MCP-QUOTE]`")
                if lk.get("scrip_code"):
                    lines.append(f"- **BSE Scrip Code:** `{lk.get('scrip_code')}` (`{lk.get('symbol')}` · `{lk.get('yahoo_bse_symbol')}`)")
                if bq.get("available"):
                    lines.append(f"- **BSE LTP:** `{bq.get('price')}` ({bq.get('pct_change', 0):+.2f}%) via `{bq.get('source')}`")
            if len(lines) == 1:
                lines.append("- Live NSE/BSE MCP endpoints returned no records for this query.")
            reply_text = "\n".join(lines)

        elif any(k in q for k in ("screener", "fundamental", "roe", "roce", "market cap", "promoter", "book value", "p/e", "pe ratio")):
            if screener_data and screener_data.get("available"):
                rat = screener_data.get("ratios", {})
                sh = screener_data.get("shareholding", {})
                lines = [
                    f"**Live Screener.in Fundamentals — `{target_sym}`** `[LIVE-SCREENER]`",
                    f"- **Market Cap:** `{rat.get('Market Cap', '—')}` | **P/E:** `{rat.get('Stock P/E', '—')}` | **Book Value:** `{rat.get('Book Value', '—')}`",
                    f"- **ROCE:** `{rat.get('ROCE', '—')}` | **ROE:** `{rat.get('ROE', '—')}` | **52W H/L:** `{rat.get('High / Low', '—')}`",
                    f"- **Shareholding:** Promoters `{sh.get('Promoters', '—')}` · FIIs `{sh.get('FIIs', '—')}` · DIIs `{sh.get('DIIs', '—')}` · Public `{sh.get('Public', '—')}`",
                ]
                reply_text = "\n".join(lines)
            else:
                reply_text = f"**DATA UNAVAILABLE:** No Screener.in fundamental profile available for `{target_sym}`."

        elif any(k in q for k in ("portfolio", "pnl", "p&l", "position", "margin", "capital")):
            reply_text = "\n".join([
                "**Live Paper Trading Desk Summary:** `[LIVE-PORTFOLIO]`",
                f"- Total Equity: `₹{portfolio_data['total_equity']:,.2f}`",
                f"- Available Margin: `₹{portfolio_data['available_cash']:,.2f}` | Used: `₹{portfolio_data['used_margin']:,.2f}`",
                f"- Open Positions: `{len(portfolio_data['open_positions'])}` | Unrealized MTM: `₹{portfolio_data['unrealized_pnl']:+,.2f}`",
                f"- Realized P&L: `₹{portfolio_data['realized_pnl']:+,.2f}` | Win Rate: `{portfolio_data['win_rate']}%`",
            ])

        elif stock_detail:
            snap = stock_detail["snapshot"]
            bp = stock_detail["blueprint"]
            pred = stock_detail["prediction"]
            anc = pred.get("anchor_0930") or {}
            smoke = pred.get("smoke_alert") or {}
            cpr = snap.get("cpr") or {}
            sr = snap.get("sr_zones") or {}
            sup = sr.get("support", [{}])[0] if sr.get("support") else {}
            res = sr.get("resistance", [{}])[0] if sr.get("resistance") else {}
            lines = [
                f"**J.A.R.V.I.S. Grounded Analysis — `{target_sym}` ({stock_detail['name']})** `[LIVE-STOCK]` `[LIVE-PREDICTION-AUDIT]`",
                f"- **LTP:** `{snap['price']:,.2f}` ({stock_detail['pct_change']:+.2f}%) as of `{stock_detail['last_trade_ist']}`",
                f"- **Verdict:** **{bp['action']}** | Conviction: `{bp['conviction']}%` | Regime: `{bp['regime']}`",
                f"- **09:30 AM Locked Baseline (`{anc.get('time_ist', '09:30 IST')}`):** End Target `{anc.get('predicted_close', pred.get('predicted_close'))}` · High `{anc.get('predicted_day_high', pred.get('predicted_day_high'))}` · Low `{anc.get('predicted_day_low', pred.get('predicted_day_low'))}` `[KB-ML-01]`",
                f"- **Live Adaptive EOD Forecast:** End `{pred.get('predicted_close')}` ({pred['expected_move_pct']:+.2f}%, {pred['bias']}) · High `{pred.get('predicted_day_high')}` · Low `{pred.get('predicted_day_low')}` | OOS Acc: `{pred['walk_forward_accuracy_pct']}%`",
                f"- **Smoke Detector (`{smoke.get('status', 'CLEAR')}`):** Fall Risk `{smoke.get('crash_smoke_pct', 0)}%` · Surge Prob `{smoke.get('surge_smoke_pct', 0)}%` `[KB-SMOKE-01]`",
                f"- **VWAP:** `{snap['vwap']:,.2f}` ({'Above' if snap['above_vwap'] else 'Below'}) | **RVOL:** `{snap['rvol']}x` | **RSI:** `{snap['rsi14']}` `[KB-TECH-01]`",
            ]
            if cpr:
                lines.append(f"- **CPR:** BC `{cpr.get('bc')}` · Pivot `{cpr.get('pivot')}` · TC `{cpr.get('tc')}` ({cpr.get('type')})")
            if sup or res:
                lines.append(f"- **S/R Zones:** Support `{sup.get('low', '—')}–{sup.get('high', '—')}` | Resistance `{res.get('low', '—')}–{res.get('high', '—')}` `[KB-VIDEO-06]`")
            lines.extend([
                "",
                f"**Actionable Intraday Plan ({bp['direction']}):**",
                f"- Entry: `{bp['entry']}` | **Stop Loss:** `{bp['stop_loss']}` ({bp['sl_pct']}%)",
                f"- **Target 1:** `{bp['target_1']}` | **Target 2:** `{bp['target_2']}` (R:R `1:{bp['risk_reward']}`)",
            ])
            reply_text = "\n".join(lines)
        else:
            reply_text = "**DATA UNAVAILABLE:** Unable to retrieve live snapshot for this query."

    pipeline_trace.append({
        "stage": "3. Grounded Synthesis",
        "status": "PASS",
        "detail": synthesis_mode,
    })

    # Stage 4: Output Guardrails (Secret/PII Scan + Anti-Hallucination Numeric Verifier + Risk Disclaimer)
    og = run_output_guardrails(reply_text, live_chunks + retrieved, enforce_disclaimer=True)
    reply_text = og["reply"]
    grounding = og["grounding"]
    pipeline_trace.append({
        "stage": "4. Output & Hallucination Guardrail",
        "status": "VERIFIED" if grounding["zero_hallucination_pass"] else "WARN",
        "detail": f"Grounding Score: {grounding['grounding_score']}% ({grounding['verified_numbers']}/{grounding['total_numbers']} live numbers verified)",
    })

    return {
        "reply": reply_text,
        "suggested_symbol": suggested_sym,
        "citations": [{"id": c["id"], "title": c["title"], "category": c["category"], "relevance": c["relevance"]} for c in retrieved],
        "grounding": grounding,
        "guardrails": {
            "input": ig.to_dict(),
            "output": {
                "passed": og["passed"],
                "redactions_count": og["redactions_count"],
                "flags": og["flags"],
                "latency_ms": og["latency_ms"],
            },
        },
        "langchain": {
            "provider": lc_res["provider"],
            "model": lc_res["model"],
            "latency_ms": lc_res["latency_ms"],
            "guardrail_rejected": lc_res.get("guardrail_rejected", False),
        },
        "pipeline_trace": pipeline_trace,
        "retrieved_chunks": retrieved,
    }

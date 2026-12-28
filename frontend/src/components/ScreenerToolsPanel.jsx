import React, { useState } from "react";
import { Activity, Calculator, ExternalLink, FileSpreadsheet, Layers, ShieldCheck } from "lucide-react";
import { safeExternalUrl } from "../hooks/useApi";

export default function ScreenerToolsPanel({ symbol, screenerData, tickertapeData, usIntel, yahooFundamentals, tradingviewTa, fiscalScorecard, tools, onSelectSymbol }) {
  const [subTab, setSubTab] = useState("screener");
  const isUs = symbol && !symbol.toUpperCase().endsWith(".NS") && !symbol.toUpperCase().endsWith(".BO") && !symbol.startsWith("^") && !symbol.includes("=");

  const sc = screenerData;
  const tt = tickertapeData;
  const us = usIntel;
  const yf = yahooFundamentals;
  const rat = sc?.ratios || {};
  const sh = sc?.shareholding || {};
  const fib = tools?.fibonacci || [];
  const calc = tools?.mis_calculator;
  const tiers = tools?.capital_tiers || [];
  const tv = tradingviewTa;
  const fc = fiscalScorecard;

  const fmtMcap = (v, curr = "USD") => {
    if (!v) return null;
    if (curr === "INR") return `₹${(v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`;
    if (v >= 1e12) return `$${(v / 1e12).toFixed(2)}T`;
    if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
    return `$${(v / 1e6).toFixed(0)}M`;
  };
  const currSym = yf?.currency === "INR" ? "₹" : "$";
  const yfItems = yf?.available
    ? [
        ["Market Cap", fmtMcap(yf.market_cap, yf.currency)],
        ["Trailing P/E", yf.trailing_pe != null ? `${yf.trailing_pe}` : null],
        ["Forward P/E", yf.forward_pe != null ? `${yf.forward_pe}` : null],
        ["P/B Ratio", yf.price_to_book != null ? `${yf.price_to_book}` : null],
        ["PEG Ratio", yf.peg_ratio != null ? `${yf.peg_ratio}` : null],
        ["ROE", yf.roe_pct != null ? `${yf.roe_pct}%` : null],
        ["Rev Growth", yf.revenue_growth_pct != null ? `${yf.revenue_growth_pct}%` : null],
        ["Earnings Growth", yf.earnings_growth_pct != null ? `${yf.earnings_growth_pct}%` : null],
        ["Profit Margin", yf.profit_margin_pct != null ? `${yf.profit_margin_pct}%` : null],
        ["Div Yield", yf.dividend_yield_pct != null ? `${yf.dividend_yield_pct}%` : null],
        ["Beta", yf.beta != null ? `${yf.beta}` : null],
        ["Debt / Equity", yf.debt_to_equity != null ? `${yf.debt_to_equity}` : null],
        ["Current Ratio", yf.current_ratio != null ? `${yf.current_ratio}` : null],
        ["50 / 200 DMA", yf.fifty_day_avg && yf.two_hundred_day_avg ? `${currSym}${yf.fifty_day_avg} / ${currSym}${yf.two_hundred_day_avg}` : null],
        ["Target Mean", yf.target_mean_price != null ? `${currSym}${yf.target_mean_price}${yf.analyst_upside_pct != null ? ` (${yf.analyst_upside_pct >= 0 ? "+" : ""}${yf.analyst_upside_pct}%)` : ""}` : null],
        ["Consensus", yf.recommendation_key ? `${String(yf.recommendation_key).toUpperCase()}${yf.analyst_opinions ? ` (${yf.analyst_opinions})` : ""}` : null],
      ].filter(([, v]) => v != null)
    : [];

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-header" style={{ marginBottom: 0, flexWrap: "wrap", gap: 6 }}>
        <div className="card-title">
          <FileSpreadsheet size={15} className="cyan" />
          Screener.in, TradingView TA &amp; Fiscal.ai Quality — {symbol}
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          <button className={`chip ${subTab === "screener" ? "active" : ""}`} onClick={() => setSubTab("screener")}>
            Fundamentals &amp; P/E
          </button>
          <button className={`chip ${subTab === "tickertape" ? "active" : ""}`} onClick={() => setSubTab("tickertape")}>
            {isUs ? "US Peers & Flow" : "Tickertape"}
          </button>
          <button className={`chip ${subTab === "tv_fiscal" ? "active" : ""}`} onClick={() => setSubTab("tv_fiscal")}>
            TV Matrix &amp; Fiscal.ai
          </button>
          <button className={`chip ${subTab === "tools" ? "active" : ""}`} onClick={() => setSubTab("tools")}>
            {isUs ? "Fib, Sizing & Fees" : "Fib, ₹10K 5x MIS & Fees"}
          </button>
          {safeExternalUrl(sc?.url) && (
            <a href={safeExternalUrl(sc.url)} target="_blank" rel="noopener noreferrer" className="btn btn-sm" style={{ textDecoration: "none" }}>
              <ExternalLink size={11} /> Screener.in
            </a>
          )}
          {safeExternalUrl(tt?.url) && (
            <a href={safeExternalUrl(tt.url)} target="_blank" rel="noopener noreferrer" className="btn btn-sm" style={{ textDecoration: "none" }}>
              <ExternalLink size={11} /> Tickertape
            </a>
          )}
          {safeExternalUrl(yf?.website) && (
            <a href={safeExternalUrl(yf.website)} target="_blank" rel="noopener noreferrer" className="btn btn-sm" style={{ textDecoration: "none" }}>
              <ExternalLink size={11} /> Website
            </a>
          )}
        </div>
      </div>

      {subTab === "tickertape" ? (
        isUs && us?.available ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="tt-ratio-grid">
              {[
                ["TTM P/E vs Sector", us.ratios?.ttm_pe != null ? `${us.ratios.ttm_pe}${us.ratios.industry_pe != null ? ` (Med ${us.ratios.industry_pe})` : ""}` : null],
                ["P/E vs Sector Med", us.ratios?.pe_vs_industry_pct != null ? `${us.ratios.pe_vs_industry_pct > 0 ? "+" : ""}${us.ratios.pe_vs_industry_pct}%` : null],
                ["Fwd P/E vs Sector", us.ratios?.forward_pe != null ? `${us.ratios.forward_pe}${us.ratios.industry_forward_pe != null ? ` (Med ${us.ratios.industry_forward_pe})` : ""}` : null],
                ["P/B vs Sector", us.ratios?.pb != null ? `${us.ratios.pb}${us.ratios.industry_pb != null ? ` (Med ${us.ratios.industry_pb})` : ""}` : null],
                ["PEG / Beta", `${us.ratios?.peg_ratio ?? "—"} / ${us.ratios?.beta ?? "—"}`],
                ["Sector MCap Rank", us.ratios?.sector_rank != null ? `#${us.ratios.sector_rank} of ${us.ratios.sector_total}` : null],
                ["Target Mean (Upside)", us.ratios?.target_mean != null ? `$${us.ratios.target_mean}${us.ratios.analyst_upside_pct != null ? ` (${us.ratios.analyst_upside_pct >= 0 ? "+" : ""}${us.ratios.analyst_upside_pct}%)` : ""}` : null],
                ["Target Range", us.ratios?.target_low != null && us.ratios?.target_high != null ? `$${us.ratios.target_low} – $${us.ratios.target_high}` : null],
                ["ROE / Div Yield", `${us.ratios?.roe_pct != null ? `${us.ratios.roe_pct}%` : "—"} / ${us.ratios?.div_yield_pct != null ? `${us.ratios.div_yield_pct}%` : "—"}`],
              ].filter(([, v]) => v != null).map(([k, v]) => (
                <div key={k} className="metric-box">
                  <div className="metric-label">US · {k}</div>
                  <div className="metric-val mono" style={{ fontSize: 11.5 }}>{v}</div>
                </div>
              ))}
            </div>

            {us.ownership && (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase", marginBottom: 6 }}>
                  US Institutional, Insider &amp; Short Interest ({us.sector})
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {[
                    ["Institutions", us.ownership.institutions_pct != null ? `${us.ownership.institutions_pct}%` : null],
                    ["Insiders", us.ownership.insiders_pct != null ? `${us.ownership.insiders_pct}%` : null],
                    ["Short % Float", us.ownership.short_float_pct != null ? `${us.ownership.short_float_pct}%` : null],
                    ["Short Ratio", us.ownership.short_ratio != null ? `${us.ownership.short_ratio}d` : null],
                    ["Consensus", us.ratios?.recommendation_key ? `${String(us.ratios.recommendation_key).toUpperCase()}${us.ratios?.analyst_opinions ? ` (${us.ratios.analyst_opinions})` : ""}` : null],
                  ].filter(([, v]) => v != null).map(([lbl, val]) => (
                    <span key={lbl} className="badge badge-muted mono" style={{ fontSize: 10.5 }}>
                      {lbl}: <strong style={{ color: "var(--text-primary)", marginLeft: 3 }}>{val}</strong>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {(us.peers || []).length > 0 && (
              <div style={{ overflowX: "auto" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 4 }}>
                  US {us.sector} Peer Valuation Comparison
                </div>
                <table className="data-table compact">
                  <thead>
                    <tr>
                      <th>Peer</th>
                      <th>Price ($)</th>
                      <th>1D %</th>
                      <th>TTM P/E</th>
                      <th>Fwd P/E</th>
                      <th>P/B</th>
                      <th>MCap</th>
                    </tr>
                  </thead>
                  <tbody>
                    {us.peers.map((p) => (
                      <tr key={p.symbol} style={p.is_current ? { background: "rgba(6,182,212,0.08)" } : undefined}>
                        <td>
                          <button
                            type="button"
                            style={{ background: "none", border: "none", padding: 0, color: p.is_current ? "var(--cyan)" : "var(--text-primary)", fontWeight: 700, cursor: "pointer" }}
                            onClick={() => onSelectSymbol?.(p.symbol)}
                          >
                            {p.ticker} {p.is_current ? "(Current)" : ""}
                          </button>
                          <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{p.name}</div>
                        </td>
                        <td className="mono">{p.price != null ? `$${Number(p.price).toFixed(2)}` : "—"}</td>
                        <td className={`mono ${(p.pct_change ?? 0) >= 0 ? "pos" : "neg"}`}>{p.pct_change != null ? `${p.pct_change >= 0 ? "+" : ""}${p.pct_change}%` : "—"}</td>
                        <td className="mono">{p.ttm_pe ?? "—"}</td>
                        <td className="mono cyan">{p.forward_pe ?? "—"}</td>
                        <td className="mono">{p.pb ?? "—"}</td>
                        <td className="mono">{fmtMcap(p.market_cap, "USD") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : tt?.available ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="tt-ratio-grid">
              {[
                ["TTM P/E vs Ind.", tt.ratios?.ttm_pe != null ? `${tt.ratios.ttm_pe}${tt.ratios.industry_pe != null ? ` (Ind ${tt.ratios.industry_pe})` : ""}` : null],
                ["P/E Discount/Prem", tt.ratios?.pe_vs_industry_pct != null ? `${tt.ratios.pe_vs_industry_pct > 0 ? "+" : ""}${tt.ratios.pe_vs_industry_pct}%` : null],
                ["P/B vs Ind.", tt.ratios?.pb != null ? `${tt.ratios.pb}${tt.ratios.industry_pb != null ? ` (Ind ${tt.ratios.industry_pb})` : ""}` : null],
                ["Div Yield", tt.ratios?.div_yield_pct != null ? `${tt.ratios.div_yield_pct}%${tt.ratios.industry_div_yield_pct != null ? ` (Ind ${tt.ratios.industry_div_yield_pct}%)` : ""}` : null],
                ["ROE", tt.ratios?.roe_pct != null ? `${tt.ratios.roe_pct}%` : null],
                ["MCap Rank", tt.ratios?.market_cap_rank != null ? `#${tt.ratios.market_cap_rank} (${tt.market_cap_label || "NSE"})` : null],
                ["Shareholders", tt.ratios?.shareholders != null ? Number(tt.ratios.shareholders).toLocaleString("en-IN") : null],
                ["4W / 52W Return", tt.ratios?.ret_4w_pct != null ? `${tt.ratios.ret_4w_pct}% / ${tt.ratios.ret_52w_pct ?? "—"}%` : null],
                ["Beta / 12M Vol", tt.ratios?.beta != null ? `${tt.ratios.beta} / ${tt.ratios.vol_12m_pct ?? "—"}%` : null],
              ].filter(([, v]) => v != null).map(([k, v]) => (
                <div key={k} className="metric-box">
                  <div className="metric-label">Tickertape · {k}</div>
                  <div className="metric-val mono" style={{ fontSize: 11.5 }}>{v}</div>
                </div>
              ))}
            </div>

            {tt.holdings_qoq && Object.keys(tt.holdings_qoq).length > 0 && (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase", marginBottom: 6 }}>
                  6-Quarter Institutional Holding Flow ({tt.holdings_qoq.quarter || "Latest"})
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {[
                    ["Promoter", tt.holdings_qoq.promoter_pct, tt.holdings_qoq.promoter_delta],
                    ["FII", tt.holdings_qoq.fii_pct, tt.holdings_qoq.fii_delta],
                    ["DII", tt.holdings_qoq.dii_pct, tt.holdings_qoq.dii_delta],
                    ["Mutual Funds", tt.holdings_qoq.mf_pct, tt.holdings_qoq.mf_delta],
                    ["Retail", tt.holdings_qoq.retail_pct, tt.holdings_qoq.retail_delta],
                    ["Pledged", tt.holdings_qoq.pledged_pct, null],
                  ].filter(([, v]) => v != null).map(([lbl, val, delta]) => (
                    <span key={lbl} className="badge badge-muted mono" style={{ fontSize: 10.5 }}>
                      {lbl}: <strong style={{ color: "var(--text-primary)", marginLeft: 3 }}>{val}%</strong>
                      {delta != null && (
                        <span className={delta > 0 ? "pos" : delta < 0 ? "neg" : ""} style={{ marginLeft: 4 }}>
                          ({delta > 0 ? "+" : ""}{delta}%)
                        </span>
                      )}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {(tt.peers || []).length > 0 && (
              <div style={{ overflowX: "auto" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 4 }}>
                  Tickertape Peer Valuation Comparison
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Peer</th>
                      <th>TTM P/E</th>
                      <th>P/B</th>
                      <th>Div Yield</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tt.peers.map((p) => (
                      <tr key={p.ticker} style={p.is_current ? { background: "rgba(6,182,212,0.08)" } : undefined}>
                        <td>
                          {onSelectSymbol && p.symbol ? (
                            <button
                              type="button"
                              style={{ background: "none", border: "none", padding: 0, color: p.is_current ? "var(--cyan)" : "var(--text-primary)", fontWeight: 700, cursor: "pointer" }}
                              onClick={() => onSelectSymbol(p.symbol)}
                            >
                              {p.ticker} {p.is_current ? "(Current)" : ""}
                            </button>
                          ) : (
                            <strong>{p.ticker}</strong>
                          )}
                          <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{p.name}</div>
                        </td>
                        <td className="mono">{p.ttm_pe ?? "—"}</td>
                        <td className="mono">{p.pb ?? "—"}</td>
                        <td className="mono">{p.div_yield_pct != null ? `${p.div_yield_pct}%` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : sc?.available && (sc?.peers?.length > 0 || Object.keys(sh).length > 0) ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ fontSize: 11, color: "var(--amber)", background: "rgba(245,158,11,0.08)", border: "1px solid rgba(245,158,11,0.28)", borderRadius: 6, padding: "6px 10px" }}>
              Tickertape API is unreachable from this cloud egress — showing live Screener.in &amp; Yahoo Finance NSE valuation, shareholding, and peer table.
            </div>
            <div className="metrics-grid">
              {[
                ["TTM P/E", yf?.trailing_pe ?? rat["Stock P/E"]],
                ["Forward P/E", yf?.forward_pe],
                ["P/B Ratio", yf?.price_to_book],
                ["ROE", yf?.roe_pct != null ? `${yf.roe_pct}%` : rat["ROE"]],
                ["ROCE", rat["ROCE"]],
                ["Div Yield", yf?.dividend_yield_pct != null ? `${yf.dividend_yield_pct}%` : rat["Dividend Yield"]],
                ["Market Cap", rat["Market Cap"]],
                ["Shareholders", sh["No. of Shareholders"]],
              ].filter(([, v]) => v != null && v !== "").map(([k, v]) => (
                <div key={k} className="metric-box">
                  <div className="metric-label">NSE Live · {k}</div>
                  <div className="metric-val mono" style={{ fontSize: 11.5 }}>{v}</div>
                </div>
              ))}
            </div>
            {Object.keys(sh).length > 0 && (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase", marginBottom: 6 }}>
                  Shareholding Pattern (Screener.in Live)
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {Object.entries(sh).map(([k, v]) => (
                    <span key={k} className="badge badge-muted mono" style={{ fontSize: 10.5 }}>
                      {k}: <strong style={{ color: "var(--text-primary)", marginLeft: 3 }}>{v}</strong>
                    </span>
                  ))}
                </div>
              </div>
            )}
            {(sc.peers || []).length > 0 && (
              <div style={{ overflowX: "auto" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 4 }}>
                  Peer Valuation Comparison (Screener.in Live)
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Company</th>
                      <th>CMP (₹)</th>
                      <th>P/E</th>
                      <th>MCap (Cr)</th>
                      <th>Div %</th>
                      <th>ROCE</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sc.peers.map((p, idx) => (
                      <tr key={`${p.name}-${idx}`}>
                        <td><strong>{p.name}</strong></td>
                        <td className="mono">{p.cmp || "—"}</td>
                        <td className="mono">{p.pe || "—"}</td>
                        <td className="mono">{p.mcap_cr || "—"}</td>
                        <td className="mono">{p.div_yield || "—"}</td>
                        <td className="mono">{p.roce || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : isUs ? (
          <div style={{ color: "var(--text-muted)", fontSize: 12, padding: 10 }}>
            Loading live US sector-median valuation, institutional ownership &amp; peer table for {symbol}...
          </div>
        ) : (
          <div style={{ color: "var(--text-muted)", fontSize: 12, padding: 10 }}>
            {tt?.reason || "Tickertape live intelligence applies to Indian NSE/BSE stocks. Use US Peers & Flow for US equities."}
          </div>
        )
      ) : subTab === "tv_fiscal" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {tv && (
            <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, flexWrap: "wrap", gap: 6 }}>
                <span style={{ fontSize: 11, fontWeight: 700, color: "var(--cyan)", display: "flex", alignItems: "center", gap: 5 }}>
                  <Activity size={13} /> TradingView Matrix (1D Rating) vs Live Snapshot Chips
                </span>
                <span className={`badge ${tv.summary_rating?.includes("BUY") ? "badge-green" : tv.summary_rating?.includes("SELL") ? "badge-red" : "badge-amber"}`}>
                  {tv.summary_rating} ({tv.summary_score})
                </span>
              </div>
              <div className="metrics-grid" style={{ marginBottom: 8 }}>
                <div className="metric-box">
                  <div className="metric-label">Oscillators</div>
                  <div className="metric-val mono" style={{ fontSize: 12 }}>
                    {tv.oscillators?.rating} (B:{tv.oscillators?.buy} · N:{tv.oscillators?.neutral} · S:{tv.oscillators?.sell})
                  </div>
                </div>
                <div className="metric-box">
                  <div className="metric-label">Moving Averages</div>
                  <div className="metric-val mono" style={{ fontSize: 12 }}>
                    {tv.moving_averages?.rating} (B:{tv.moving_averages?.buy} · N:{tv.moving_averages?.neutral} · S:{tv.moving_averages?.sell})
                  </div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {(tv.oscillators?.signals || []).concat(tv.moving_averages?.signals || []).map((sig) => (
                  <span key={sig.name} className="badge badge-muted" style={{ fontSize: 10 }}>
                    {sig.name}: <strong className={sig.action === "BUY" ? "pos" : sig.action === "SELL" ? "neg" : "amber"} style={{ marginLeft: 4 }}>{sig.action}</strong>
                  </span>
                ))}
              </div>
            </div>
          )}

          {fc && (
            <div style={{ background: "var(--bg-root)", border: "1px solid rgba(34,211,238,0.28)", borderRadius: 8, padding: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, flexWrap: "wrap", gap: 6 }}>
                <span style={{ fontSize: 11, fontWeight: 700, color: "var(--cyan)", display: "flex", alignItems: "center", gap: 5 }}>
                  <ShieldCheck size={13} /> Fiscal.ai Fundamental Quality Scorecard
                </span>
                <span className={`badge ${fc.fiscal_score >= 62 ? "badge-green" : fc.fiscal_score >= 46 ? "badge-amber" : "badge-red"}`}>
                  {fc.fiscal_score}/100 · {fc.quality_tier}
                </span>
              </div>
              <div className="metrics-grid">
                {Object.entries(fc.pillars || {}).map(([k, v]) => (
                  <div key={k} className="metric-box">
                    <div className="metric-label">{k.replaceAll("_", " ")}</div>
                    <div className="metric-val mono cyan" style={{ fontSize: 12 }}>{v} / 25</div>
                  </div>
                ))}
              </div>
              {fc.quarterly_latest && Object.keys(fc.quarterly_latest).length > 0 && (
                <div style={{ marginTop: 8, fontSize: 11, color: "var(--text-secondary)" }}>
                  <strong>Latest Quarter ({fc.quarterly_period || "Quarterly"}):</strong>{" "}
                  {Object.entries(fc.quarterly_latest).map(([k, v]) => `${k}: ${v}`).join(" · ")}
                </div>
              )}
            </div>
          )}
        </div>
      ) : subTab === "screener" ? (
        sc?.available || yfItems.length > 0 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {yfItems.length > 0 && (
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6, flexWrap: "wrap", gap: 6 }}>
                  <span style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase" }}>
                    Institutional Valuation &amp; Analyst Targets ({yf.sector || "Equity"}{yf.industry ? ` · ${yf.industry}` : ""})
                  </span>
                  {yf.analyst_upside_pct != null && (
                    <span className={`badge ${yf.analyst_upside_pct >= 10 ? "badge-green" : yf.analyst_upside_pct < 0 ? "badge-red" : "badge-amber"}`} style={{ fontSize: 9.5 }}>
                      Analyst Target Upside: {yf.analyst_upside_pct >= 0 ? "+" : ""}{yf.analyst_upside_pct}%
                    </span>
                  )}
                </div>
                <div className="metrics-grid">
                  {yfItems.map(([k, v]) => (
                    <div key={k} className="metric-box">
                      <div className="metric-label">{k}</div>
                      <div className="metric-val mono" style={{ fontSize: 11.5 }}>{v}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {sc?.available && (
              <div className="metrics-grid">
                {["Market Cap", "Stock P/E", "ROCE", "ROE", "Book Value", "High / Low", "Dividend Yield", "Face Value"].map((k) =>
                  rat[k] ? (
                    <div key={k} className="metric-box">
                      <div className="metric-label">Screener · {k}</div>
                      <div className="metric-val mono" style={{ fontSize: 12 }}>{rat[k]}</div>
                    </div>
                  ) : null
                )}
              </div>
            )}

            {Object.keys(sh).length > 0 && (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 6 }}>
                  Live Shareholding Pattern (Promoters · FII · DII · Public)
                </div>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  {Object.entries(sh).map(([k, v]) => (
                    <span key={k} className="badge badge-muted" style={{ fontSize: 11 }}>
                      {k}: <strong style={{ color: "var(--cyan)", marginLeft: 4 }}>{v}</strong>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {(sc?.pros?.length > 0 || sc?.cons?.length > 0) && (
              <div className="two-col-equal">
                <div style={{ background: "var(--green-soft)", border: "1px solid rgba(16,185,129,0.3)", borderRadius: 8, padding: 8 }}>
                  <div style={{ fontSize: 10, fontWeight: 800, color: "var(--green)", marginBottom: 4 }}>SCREENER PROS</div>
                  {sc.pros?.length ? (
                    sc.pros.map((p, i) => <div key={i} style={{ fontSize: 11, marginBottom: 2 }}>• {p}</div>)
                  ) : (
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>No automated pros flagged</div>
                  )}
                </div>
                <div style={{ background: "var(--red-soft)", border: "1px solid rgba(239,68,68,0.3)", borderRadius: 8, padding: 8 }}>
                  <div style={{ fontSize: 10, fontWeight: 800, color: "var(--red)", marginBottom: 4 }}>SCREENER CONS</div>
                  {sc.cons?.length ? (
                    sc.cons.map((c, i) => <div key={i} style={{ fontSize: 11, marginBottom: 2 }}>• {c}</div>)
                  ) : (
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>No automated cons flagged</div>
                  )}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div style={{ color: "var(--text-muted)", fontSize: 12, padding: 10 }}>
            {sc?.reason || yf?.reason || "Loading live fundamentals..."}
          </div>
        )
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {/* Fibonacci Retracements */}
          {fib.length > 0 && (
            <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
              <div style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase", marginBottom: 6, display: "flex", alignItems: "center", gap: 5 }}>
                <Layers size={12} /> Auto Fibonacci Retracement Levels
              </div>
              <div style={{ display: "flex", gap: 6, overflowX: "auto" }}>
                {fib.map((f) => (
                  <div key={f.ratio} className="metric-box" style={{ minWidth: 95 }}>
                    <div className="metric-label">{f.ratio}</div>
                    <div className="metric-val mono">{f.price}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Position Sizing & Brokerage Breakdown (USD Reg-T for US / INR 5x MIS for NSE) */}
          {isUs && calc?.reference_price ? (
            <div className="two-col-responsive">
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase", marginBottom: 6, display: "flex", alignItems: "center", gap: 5 }}>
                  <Calculator size={12} /> US Equity Sizing &amp; Est. Fee Breakdown ($1,000 Base)
                </div>
                {(() => {
                  const px = Math.max(Number(yf?.price || calc.reference_price || 1), 0.01);
                  const cashShares = Math.floor(1000 / px);
                  const marginShares = Math.floor(2000 / px);
                  const estFee = Number((0.00015 * 1000).toFixed(2));
                  return (
                    <div style={{ fontSize: 11, display: "flex", flexDirection: "column", gap: 3 }}>
                      <div>Reference Price: <strong className="mono">${px.toFixed(2)}</strong> · 2x Reg-T Buying Power: <strong className="mono cyan">$2,000</strong></div>
                      <div>Max Shares (1x Cash / 2x Reg-T): <strong className="mono">{cashShares} / {marginShares}</strong></div>
                      <div>Est. Regulatory &amp; Spread (~1.5 bps): <strong className="mono neg">${estFee.toFixed(2)}</strong> · Zero-commission broker</div>
                    </div>
                  );
                })()}
              </div>
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 6 }}>
                  US Position Sizing Tiers (Cash vs 2x Reg-T)
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Account</th>
                      <th>2x Power</th>
                      <th>Shares (1x)</th>
                      <th>1% Move P&amp;L</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[1000, 5000, 10000, 25000].map((cap) => {
                      const px = Math.max(Number(yf?.price || calc.reference_price || 1), 0.01);
                      const sh = Math.floor(cap / px);
                      const pnl = sh * px * 0.01;
                      return (
                        <tr key={cap}>
                          <td className="mono" style={{ fontWeight: 700 }}>${cap.toLocaleString("en-US")}</td>
                          <td className="mono">${(cap * 2).toLocaleString("en-US")}</td>
                          <td className="mono">{sh}</td>
                          <td className="mono pos">+${pnl.toFixed(2)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : calc && (
            <div className="two-col-responsive">
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--cyan)", textTransform: "uppercase", marginBottom: 6, display: "flex", alignItems: "center", gap: 5 }}>
                  <Calculator size={12} /> NSE Intraday MIS Fee & Breakeven (₹10K Min)
                </div>
                <div style={{ fontSize: 11, display: "flex", flexDirection: "column", gap: 3 }}>
                  <div>Capital: <strong className="mono">₹{calc.capital.toLocaleString("en-IN")}</strong> → 5x Buying Power: <strong className="mono cyan">₹{calc.mis_exposure_5x.toLocaleString("en-IN")}</strong></div>
                  <div>Max Shares (5x MIS): <strong className="mono">{calc.max_mis_qty}</strong> · Sample ({calc.sample_qty} qty) Total Fees: <strong className="mono neg">₹{calc.total_charges_inr}</strong></div>
                  <div>Breakeven Move Needed: <strong className="mono amber">+{calc.breakeven_points} pts</strong></div>
                  <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 3 }}>
                    Brok ₹{calc.breakdown.brokerage} · STT ₹{calc.breakdown.stt} · Exch/SEBI ₹{calc.breakdown.exchange_sebi} · Stamp ₹{calc.breakdown.stamp} · GST ₹{calc.breakdown.gst}
                  </div>
                </div>
              </div>

              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 6 }}>
                  5x Cash MIS Capital Tiers (₹10,000 Minimum)
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Capital</th>
                      <th>5x Value</th>
                      <th>Max Qty</th>
                      <th>1% Move P&L</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tiers.map((t) => (
                      <tr key={t.capital}>
                        <td className="mono" style={{ fontWeight: 700 }}>₹{t.capital.toLocaleString("en-IN")}</td>
                        <td className="mono">₹{t.mis_exposure_5x.toLocaleString("en-IN")}</td>
                        <td className="mono">{t.max_shares}</td>
                        <td className="mono pos">+₹{t.pnl_at_1pct_move.toLocaleString("en-IN")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

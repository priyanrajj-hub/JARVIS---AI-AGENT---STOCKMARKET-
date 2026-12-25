import React, { useState } from "react";
import { Activity, Calculator, ExternalLink, FileSpreadsheet, Layers, ShieldCheck } from "lucide-react";
import { safeExternalUrl } from "../hooks/useApi";

export default function ScreenerToolsPanel({ symbol, screenerData, yahooFundamentals, tradingviewTa, fiscalScorecard, tools }) {
  const [subTab, setSubTab] = useState("screener");

  const sc = screenerData;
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
          <button className={`chip ${subTab === "tv_fiscal" ? "active" : ""}`} onClick={() => setSubTab("tv_fiscal")}>
            TV Matrix &amp; Fiscal.ai
          </button>
          <button className={`chip ${subTab === "tools" ? "active" : ""}`} onClick={() => setSubTab("tools")}>
            Fib, ₹10K 5x MIS &amp; Fees
          </button>
          {safeExternalUrl(sc?.url) && (
            <a href={safeExternalUrl(sc.url)} target="_blank" rel="noopener noreferrer" className="btn btn-sm" style={{ textDecoration: "none" }}>
              <ExternalLink size={11} /> Screener.in
            </a>
          )}
          {safeExternalUrl(yf?.website) && (
            <a href={safeExternalUrl(yf.website)} target="_blank" rel="noopener noreferrer" className="btn btn-sm" style={{ textDecoration: "none" }}>
              <ExternalLink size={11} /> Website
            </a>
          )}
        </div>
      </div>

      {subTab === "tv_fiscal" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {tv && (
            <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, flexWrap: "wrap", gap: 6 }}>
                <span style={{ fontSize: 11, fontWeight: 700, color: "var(--cyan)", display: "flex", alignItems: "center", gap: 5 }}>
                  <Activity size={13} /> TradingView Technical Rating Matrix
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

          {/* ₹10,000 Min 5x MIS & Brokerage Breakdown */}
          {calc && (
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

import React, { useState } from "react";
import { Calculator, ExternalLink, FileSpreadsheet, Layers } from "lucide-react";

export default function ScreenerToolsPanel({ symbol, screenerData, tools }) {
  const [subTab, setSubTab] = useState("screener");

  const sc = screenerData;
  const rat = sc?.ratios || {};
  const sh = sc?.shareholding || {};
  const fib = tools?.fibonacci || [];
  const calc = tools?.mis_calculator;
  const tiers = tools?.capital_tiers || [];

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-header" style={{ marginBottom: 0, flexWrap: "wrap" }}>
        <div className="card-title">
          <FileSpreadsheet size={15} className="cyan" />
          Live Screener.in Fundamentals & Pro Intraday Tools — {symbol}
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <button className={`chip ${subTab === "screener" ? "active" : ""}`} onClick={() => setSubTab("screener")}>
            Screener.in Fundamentals
          </button>
          <button className={`chip ${subTab === "tools" ? "active" : ""}`} onClick={() => setSubTab("tools")}>
            Fib, ₹10K 5x MIS & Fee Calc
          </button>
          {sc?.url && (
            <a href={sc.url} target="_blank" rel="noreferrer" className="btn btn-sm" style={{ textDecoration: "none" }}>
              <ExternalLink size={11} /> Screener.in
            </a>
          )}
        </div>
      </div>

      {subTab === "screener" ? (
        sc?.available ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="metrics-grid">
              {["Market Cap", "Stock P/E", "ROCE", "ROE", "Book Value", "High / Low", "Dividend Yield", "Face Value"].map((k) =>
                rat[k] ? (
                  <div key={k} className="metric-box">
                    <div className="metric-label">{k}</div>
                    <div className="metric-val mono" style={{ fontSize: 12 }}>{rat[k]}</div>
                  </div>
                ) : null
              )}
            </div>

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

            {(sc.pros?.length > 0 || sc.cons?.length > 0) && (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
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
            {sc?.reason || "Loading Screener.in live fundamentals..."}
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
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1.2fr", gap: 10 }}>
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

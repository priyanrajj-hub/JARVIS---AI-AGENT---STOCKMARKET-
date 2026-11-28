import React, { useState } from "react";
import { Building2, Newspaper, RefreshCw, Sparkles } from "lucide-react";
import SymbolLogo from "./SymbolLogo";

function getSharkDomain(name = "") {
  const n = name.toLowerCase();
  if (n.includes("blackrock")) return "blackrock.com";
  if (n.includes("jane street")) return "janestreet.com";
  if (n.includes("j.p. morgan") || n.includes("jpmorgan")) return "jpmorganchase.com";
  if (n.includes("dalio") || n.includes("bridgewater")) return "bridgewater.com";
  if (n.includes("simons") || n.includes("renaissance")) return "rentec.com";
  if (n.includes("damani") || n.includes("dmart")) return "dmartindia.com";
  if (n.includes("citadel")) return "citadel.com";
  return "";
}

export default function SharksHub({ sharksData, stockData, onSelectStock, onSelectStrategy, onRefresh }) {
  const [newsFilter, setNewsFilter] = useState("ALL");

  const profiles = sharksData?.profiles || [];
  const allNews = sharksData?.live_news || [];
  const sentSum = sharksData?.sentiment_summary || {};
  const filteredNews = newsFilter === "ALL" ? allNews : allNews.filter((n) => n.category === newsFilter);

  const stratBundle = stockData?.strategy_options;
  const catalog = stratBundle?.catalog || [];
  const strategies = stratBundle?.strategies || {};

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* 1. Multi-Algo Consensus Matrix for Active Stock */}
      {stockData && catalog.length > 0 && (
        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">
                <Sparkles size={15} className="cyan" />
                Multi-Algo Strategy Matrix — {stockData.symbol} (Default: J.A.R.V.I.S. YouTube Logic)
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                Compare J.A.R.V.I.S. YouTube Top-Down Logic side-by-side against Jane Street, BlackRock Aladdin, J.P. Morgan & AI ML models.
              </div>
            </div>
          </div>

          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Strategy Engine</th>
                  <th>Verdict</th>
                  <th>Conviction</th>
                  <th>Regime</th>
                  <th>Stop Loss → Target 2</th>
                  <th>Key Quant Metrics</th>
                  <th>Use in Terminal</th>
                </tr>
              </thead>
              <tbody>
                {catalog.map((cat) => {
                  const st = strategies[cat.id];
                  if (!st) return null;
                  const isBuy = st.action.includes("BUY");
                  const isSell = st.action.includes("SELL");
                  const qm = st.quant_metrics || {};
                  const qmText = Object.entries(qm)
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(" · ");

                  return (
                    <tr key={cat.id}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <strong>{cat.name}</strong>
                          <span className={`badge ${cat.id === "jarvis_youtube" ? "badge-cyan" : "badge-muted"}`} style={{ fontSize: 9 }}>
                            {cat.badge}
                          </span>
                        </div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{cat.description}</div>
                      </td>
                      <td>
                        <span className={`badge ${isBuy ? "badge-green" : isSell ? "badge-red" : "badge-amber"}`}>
                          {st.action}
                        </span>
                      </td>
                      <td className="mono" style={{ fontWeight: 800 }}>{st.conviction}%</td>
                      <td style={{ fontSize: 11 }}>{st.regime}</td>
                      <td className="mono" style={{ fontSize: 11 }}>
                        <span className="neg">{st.stop_loss}</span> → <span className="pos">{st.target_2}</span> (1:{st.risk_reward})
                      </td>
                      <td className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                        {qmText || "Top-Down Heavyweights"}
                      </td>
                      <td>
                        <button
                          className="btn btn-primary btn-sm"
                          onClick={() => onSelectStrategy?.(cat.id)}
                        >
                          Activate
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 2. Big 3, Quant Sharks & Famous Investors Profiles */}
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Building2 size={15} className="cyan" />
            Big 3, Quant Sharks & Legendary Investors Intelligence
          </div>
          <button className="btn btn-sm" onClick={onRefresh}>
            <RefreshCw size={12} /> Sync Live Intel
          </button>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))", gap: 10 }}>
          {profiles.map((p) => (
            <div
              key={p.id}
              style={{
                background: "var(--bg-root)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: 11,
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <SymbolLogo domain={getSharkDomain(p.name)} name={p.name} size={28} radius={7} />
                  <strong style={{ fontSize: 13 }}>{p.name}</strong>
                </div>
                <span className="badge badge-cyan" style={{ fontSize: 9 }}>{p.tier}</span>
              </div>
              <div style={{ fontSize: 11, color: "var(--amber)", fontWeight: 600 }}>{p.key_figures}</div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                <strong>Focus:</strong> {p.aum_focus}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                <strong>Algo / Edge:</strong> {p.core_algo}
              </div>
              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 2 }}>
                {p.watch_tickers.map((tk) => (
                  <button
                    key={tk}
                    className="chip"
                    style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
                    onClick={() => onSelectStock(tk)}
                  >
                    <SymbolLogo symbol={tk} size={13} radius={3} />
                    {tk.replace(".NS", "")}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 3. Live Online Institutional, FII/DII & Famous Investor News */}
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div className="card-title">
            <Newspaper size={15} className="cyan" />
            Live Online Institutional, FII/DII & Big Sharks News ({sentSum.overall || "LIVE"})
          </div>
          <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
            {["ALL", "Big 3 & Quants", "FII / DII & NSE", "Famous Investors", "Indian Sharks"].map((cat) => (
              <button
                key={cat}
                className={`chip ${newsFilter === cat ? "active" : ""}`}
                onClick={() => setNewsFilter(cat)}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))", gap: 8 }}>
          {filteredNews.map((n, idx) => (
            <a
              key={idx}
              href={n.link}
              target="_blank"
              rel="noreferrer"
              style={{
                textDecoration: "none",
                color: "inherit",
                background: "var(--bg-root)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: "9px 11px",
                display: "flex",
                justifyContent: "space-between",
                gap: 8,
              }}
            >
              <div>
                <div style={{ fontSize: 10, color: "var(--cyan)", fontWeight: 700 }}>{n.category} · {n.source}</div>
                <div style={{ fontWeight: 600, fontSize: 12, marginTop: 2 }}>{n.title}</div>
                <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 3 }}>{n.published}</div>
              </div>
              <span
                className={`badge ${
                  n.sentiment === "BULLISH" ? "badge-green" : n.sentiment === "BEARISH" ? "badge-red" : "badge-muted"
                }`}
                style={{ height: "fit-content", fontSize: 9 }}
              >
                {n.sentiment}
              </span>
            </a>
          ))}
        </div>
      </div>
    </div>
  );
}

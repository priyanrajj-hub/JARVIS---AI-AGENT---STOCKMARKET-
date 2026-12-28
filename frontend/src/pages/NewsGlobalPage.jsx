import React, { useState } from "react";
import { Globe, Newspaper, Zap } from "lucide-react";
import SymbolLogo, { getNewsDomain } from "../components/SymbolLogo";
import { safeExternalUrl } from "../hooks/useApi";

export default function NewsGlobalPage({ activeSymbol, macroPolicy, newsItems = [], overview, onSelectSymbol }) {
  const [newsCatFilter, setNewsCatFilter] = useState("ALL");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {macroPolicy && (
        <div className="card">
          <div className="card-header" style={{ marginBottom: 8 }}>
            <div className="card-title">
              <Zap size={15} className="cyan" /> Central Bank Policy Watch — RBI Repo Rate, Fed Rate &amp; Macro
            </div>
          </div>
          <div className="metrics-grid">
            <div className="metric-box">
              <div className="metric-label">RBI Repo Rate</div>
              <div className="metric-val mono cyan">{macroPolicy.rbi_repo_rate}</div>
              <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{macroPolicy.rbi_stance}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">US Fed Funds Rate</div>
              <div className="metric-val mono">{macroPolicy.us_fed_funds}</div>
              <div style={{ fontSize: 10, color: "var(--text-muted)" }}>FOMC Target Band</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">US 10Y Bond Yield</div>
              <div className="metric-val mono">{macroPolicy.us_10y_yield}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">USD / INR Spot</div>
              <div className="metric-val mono">{macroPolicy.usdinr}</div>
            </div>
          </div>
        </div>
      )}

      <div className="news-global-grid">
        <div className="card">
          <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
            <div className="card-title">
              <Newspaper size={15} className="cyan" /> Live Market, Political &amp; RBI/Fed News ({activeSymbol})
            </div>
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              {["ALL", "Market & Stock", "RBI & Fed Rates", "Political & Policy"].map((cat) => (
                <button
                  key={cat}
                  type="button"
                  className={`chip ${newsCatFilter === cat ? "active" : ""}`}
                  onClick={() => setNewsCatFilter(cat)}
                  style={{ fontSize: 10 }}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>
          {newsItems.length === 0 ? (
            <div style={{ color: "var(--text-muted)", padding: 14 }}>No recent headlines returned for {activeSymbol}.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {newsItems
                .filter((n) => newsCatFilter === "ALL" || n.category === newsCatFilter)
                .map((n, i) => {
                  const safeHref = safeExternalUrl(n.link);
                  return (
                  <a
                    key={i}
                    href={safeHref || undefined}
                    target={safeHref ? "_blank" : undefined}
                    rel={safeHref ? "noopener noreferrer" : undefined}
                    style={{
                      textDecoration: "none",
                      color: "inherit",
                      background: "var(--bg-root)",
                      border: "1px solid var(--border)",
                      borderRadius: 8,
                      padding: "10px 12px",
                      display: "flex",
                      justifyContent: "space-between",
                      gap: 10,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
                      <SymbolLogo domain={getNewsDomain(n.source)} name={n.source || "News"} size={26} radius={6} />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>{n.title}</div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 3 }}>
                          {n.category ? `[${n.category}] · ` : ""}{n.source} · {n.published}
                        </div>
                      </div>
                    </div>
                    <span
                      className={`badge ${
                        n.sentiment === "BULLISH" ? "badge-green" : n.sentiment === "BEARISH" ? "badge-red" : "badge-muted"
                      }`}
                      style={{ height: "fit-content" }}
                    >
                      {n.sentiment}
                    </span>
                  </a>
                  );
                })}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Globe size={15} className="cyan" /> Global Equities, Crypto &amp; Commodities
            </div>
          </div>
          {(overview?.global || []).length === 0 ? (
            <div style={{ color: "var(--text-muted)", padding: 14 }}>Global quote stream unavailable right now.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Asset</th>
                    <th>Price</th>
                    <th>Chg %</th>
                    <th>Analyze</th>
                  </tr>
                </thead>
                <tbody>
                  {(overview?.global || []).map((g) => {
                    const isPos = g.pct_change >= 0;
                    const sym = String(g.symbol || "").toUpperCase();
                    let fmtPrice;
                    if (sym === "^TNX") {
                      fmtPrice = `${Number(g.price).toFixed(2)}%`;
                    } else if (sym === "USDINR=X" || sym.endsWith(".NS") || sym.endsWith(".BO") || g.currency === "INR") {
                      fmtPrice = `₹${Number(g.price).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
                    } else if (sym.startsWith("^")) {
                      fmtPrice = Number(g.price).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                    } else {
                      fmtPrice = `$${Number(g.price).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
                    }
                    return (
                      <tr key={g.symbol}>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <SymbolLogo symbol={g.symbol} name={g.display_name} size={22} />
                            <div>
                              <div style={{ fontWeight: 700 }}>{g.symbol}</div>
                              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{g.display_name}</div>
                            </div>
                          </div>
                        </td>
                        <td className="mono">{fmtPrice}</td>
                        <td className={`mono ${isPos ? "pos" : "neg"}`}>
                          {isPos ? "▲ +" : "▼ "}{g.pct_change.toFixed(2)}%
                        </td>
                        <td>
                          <button type="button" className="btn btn-primary btn-sm" onClick={() => onSelectSymbol(g.symbol)}>
                            Chart &amp; AI
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

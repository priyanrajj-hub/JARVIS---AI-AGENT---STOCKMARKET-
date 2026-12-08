import React, { useState } from "react";
import { Layers, ArrowUpRight, ArrowDownRight, RefreshCw } from "lucide-react";
import Sparkline from "./Sparkline";
import SectorImage from "./SectorImage";
import SymbolLogo from "./SymbolLogo";

export default function SectorHeatmap({ sectors = [], onSelectStock, onRefresh, loading }) {
  const [sortBy, setSortBy] = useState("weight");
  const [selectedSectorId, setSelectedSectorId] = useState("financial_services");

  const sortedSectors = [...sectors].sort((a, b) =>
    sortBy === "weight"
      ? b.nifty50_weight - a.nifty50_weight
      : b.weighted_pct_change - a.weighted_pct_change
  );
  const activeSector = sortedSectors.find((s) => s.id === selectedSectorId) || sortedSectors[0];
  const activeStocksByWeight = activeSector
    ? [...activeSector.stocks].sort((a, b) => (b.sector_share || 0) - (a.sector_share || 0))
    : [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div>
            <div className="card-title">
              <Layers size={15} className="cyan" />
              Index → Nifty → 15 Sectors → Stock (Weightage-Wise Heatmap)
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              Ordered by Nifty 50 Weightage (Financial Services 37.13% → IT 8.80% → Oil & Gas 8.20%) per video 25YYLfgI0Kk. Focus on Top-3 heavyweights in each sector.
            </div>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className={`chip ${sortBy === "weight" ? "active" : ""}`} onClick={() => setSortBy("weight")}>
              Sort: Video Weightage %
            </button>
            <button className={`chip ${sortBy === "move" ? "active" : ""}`} onClick={() => setSortBy("move")}>
              Sort: Live % Move
            </button>
            <button className="btn btn-sm" onClick={onRefresh} disabled={loading}>
              <RefreshCw size={13} /> Refresh Sectors
            </button>
          </div>
        </div>

        {/* Easy Visual Graph: 15-Sector Live Rotation Bar Chart */}
        {sortedSectors.length > 0 && (
          <div
            style={{
              background: "var(--bg-root)",
              border: "1px solid var(--border)",
              borderRadius: 10,
              padding: "10px 12px",
              marginBottom: 12,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: "var(--cyan)" }}>
                15-Sector Rotation Graph (Click any bar to inspect)
              </span>
              <span style={{ fontSize: 10, color: "var(--text-muted)" }}>
                Green = Inflow · Red = Outflow
              </span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: "6px 14px" }}>
              {(() => {
                const maxAbs = Math.max(1.5, ...sortedSectors.map((s) => Math.abs(s.weighted_pct_change || 0)));
                return sortedSectors.map((sec) => {
                  const pct = sec.weighted_pct_change || 0;
                  const isPos = pct >= 0;
                  const barW = Math.min(100, Math.round((Math.abs(pct) / maxAbs) * 100));
                  const isSel = activeSector?.id === sec.id;
                  return (
                    <div
                      key={`bar-${sec.id}`}
                      onClick={() => setSelectedSectorId(sec.id)}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: 7,
                        cursor: "pointer",
                        padding: "3px 6px",
                        borderRadius: 6,
                        background: isSel ? "rgba(34,211,238,0.1)" : "transparent",
                        border: isSel ? "1px solid rgba(34,211,238,0.35)" : "1px solid transparent",
                      }}
                    >
                      <SectorImage sectorId={sec.id} sectorName={sec.name} size={18} radius={4} />
                      <span style={{ fontSize: 11, fontWeight: 600, width: 92, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                        {sec.name}
                      </span>
                      <div style={{ flex: 1, height: 8, background: "rgba(148,163,184,0.12)", borderRadius: 99, overflow: "hidden" }}>
                        <div
                          style={{
                            width: `${Math.max(6, barW)}%`,
                            height: "100%",
                            borderRadius: 99,
                            background: isPos
                              ? "linear-gradient(90deg, #059669, #34d399)"
                              : "linear-gradient(90deg, #dc2626, #f87171)",
                            transition: "width 0.3s ease",
                          }}
                        />
                      </div>
                      <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700, width: 60, textAlign: "right" }}>
                        {isPos ? "▲ +" : "▼ "}{pct.toFixed(2)}%
                      </span>
                    </div>
                  );
                });
              })()}
            </div>
          </div>
        )}

        <div className="sector-grid">
          {sortedSectors.map((sec) => {
            const pct = sec.weighted_pct_change;
            const isPos = pct >= 0;
            const intensity = Math.min(0.28, 0.06 + Math.abs(pct) * 0.07);
            const bg = isPos
              ? `rgba(16, 185, 129, ${intensity})`
              : `rgba(239, 68, 68, ${intensity})`;
            const isSelected = activeSector?.id === sec.id;

            return (
              <div
                key={sec.id}
                className={`sector-card ${isSelected ? "selected" : ""}`}
                style={{ background: bg }}
                onClick={() => setSelectedSectorId(sec.id)}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
                    <SectorImage sectorId={sec.id} sectorName={sec.name} size={36} radius={8} />
                    <div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)", fontWeight: 700 }}>
                        RANK #{sec.rank} · N50 WT {sec.nifty50_weight}% · EW {sec.equal_weight}%
                      </div>
                      <div style={{ fontWeight: 700, fontSize: 13, marginTop: 2 }}>{sec.name}</div>
                    </div>
                  </div>
                  <div className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 800, fontSize: 14 }}>
                    {pct >= 0 ? "▲ +" : "▼ "}{pct.toFixed(2)}%
                  </div>
                </div>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 8, fontSize: 11 }}>
                  <span style={{ color: "var(--text-secondary)" }}>
                    <span className="pos">{sec.advances}↑</span> / <span className="neg">{sec.declines}↓</span>
                  </span>
                  <span className="mono" style={{ color: "var(--text-muted)" }}>
                    Nifty Impact: {sec.nifty_contribution_pct >= 0 ? "+" : ""}{sec.nifty_contribution_pct.toFixed(3)}%
                  </span>
                </div>

                {sec.top_mover && (
                  <div style={{ marginTop: 6, fontSize: 11, color: "var(--text-secondary)", display: "flex", justifyContent: "space-between" }}>
                    <span>Top: <strong style={{ color: "var(--text-primary)" }}>{sec.top_mover.symbol.replace(".NS", "")}</strong></span>
                    <span className={`mono ${sec.top_mover.pct_change >= 0 ? "pos" : "neg"}`}>
                      {sec.top_mover.pct_change >= 0 ? "+" : ""}{sec.top_mover.pct_change.toFixed(2)}%
                    </span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {activeSector && (
        <div className="card">
          <div className="card-header">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <SectorImage sectorId={activeSector.id} sectorName={activeSector.name} size={40} radius={9} />
              <div>
                <div className="card-title">
                  {activeSector.name} — Ranked Constituents ({activeSector.tagline})
                </div>
                <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                  Nifty 50 Weight: {activeSector.nifty50_weight}% · Equal Weight: {activeSector.equal_weight}% · Weighted Move: {activeSector.weighted_pct_change >= 0 ? "+" : ""}{activeSector.weighted_pct_change}%
                </div>
              </div>
            </div>
          </div>

          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th>Sector Share</th>
                  <th>LTP (₹)</th>
                  <th>Chg %</th>
                  <th>Day Range</th>
                  <th>Volatility %</th>
                  <th>Intraday Trend</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {activeStocksByWeight.map((st, idx) => {
                  const isPos = st.pct_change >= 0;
                  const isTop3 = idx < 3;
                  return (
                    <tr key={st.symbol}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <SymbolLogo symbol={st.symbol} name={st.name} size={22} />
                          <div>
                            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                              <span className={`badge ${isTop3 ? "badge-amber" : "badge-muted"}`} style={{ fontSize: 9 }}>
                                #{idx + 1}
                              </span>
                              <span style={{ fontWeight: 700 }}>{st.symbol.replace(".NS", "")}</span>
                              {st.nifty50 && <span className="badge badge-cyan" style={{ fontSize: 9 }}>N50</span>}
                              {isTop3 && <span style={{ fontSize: 9, color: "var(--amber)", fontWeight: 700 }}>HEAVYWEIGHT</span>}
                            </div>
                            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{st.name}</div>
                          </div>
                        </div>
                      </td>
                      <td className="mono">{st.sector_share}%</td>
                      <td className="mono" style={{ fontWeight: 700 }}>₹{st.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</td>
                      <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 2 }}>
                          {isPos ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
                          {isPos ? "+" : ""}{st.pct_change.toFixed(2)}%
                        </span>
                      </td>
                      <td className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                        {st.day_low} – {st.day_high}
                      </td>
                      <td className="mono">{st.intraday_range_pct.toFixed(2)}%</td>
                      <td>
                        <Sparkline data={st.sparkline} positive={isPos} />
                      </td>
                      <td>
                        <button className="btn btn-primary btn-sm" onClick={() => onSelectStock(st.symbol)}>
                          Analyze & Predict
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
    </div>
  );
}

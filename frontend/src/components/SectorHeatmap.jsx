import React, { useCallback, useEffect, useState } from "react";
import { Layers, ArrowUpRight, ArrowDownRight, RefreshCw } from "lucide-react";
import { apiJson } from "../hooks/useApi";
import Sparkline from "./Sparkline";
import SectorImage from "./SectorImage";
import SymbolLogo from "./SymbolLogo";
import WorldIndicesPanel from "./WorldIndicesPanel";

function fmtMcapB(b) {
  if (b == null) return "—";
  if (b >= 1000) return `$${(b / 1000).toFixed(2)}T`;
  return `$${Number(b).toFixed(1)}B`;
}

export default function SectorHeatmap({ sectors = [], onSelectStock, onRefresh, loading, initialRegion = "IN", lockedRegion = null }) {
  const [region, setRegion] = useState(lockedRegion || initialRegion);
  const [sortBy, setSortBy] = useState("weight");
  const [selectedSectorId, setSelectedSectorId] = useState((lockedRegion || initialRegion) === "US" ? "technology" : "financial_services");
  const [usData, setUsData] = useState(null);
  const [usLoading, setUsLoading] = useState(false);

  useEffect(() => {
    if (lockedRegion) {
      setRegion(lockedRegion);
      setSelectedSectorId(lockedRegion === "US" ? "technology" : "financial_services");
    }
  }, [lockedRegion]);

  const loadUsSectors = useCallback(async (force = false) => {
    setUsLoading(true);
    try {
      const res = await apiJson(`/api/us/sectors?force=${force}`);
      if (res?.sectors) setUsData(res);
    } catch {
      // ignore transient error
    } finally {
      setUsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (region === "US" && !usData) {
      loadUsSectors(false);
    }
  }, [region, usData, loadUsSectors]);

  const activeList = region === "US" ? (usData?.sectors || []) : sectors;
  const sortedSectors = [...activeList].sort((a, b) =>
    sortBy === "weight"
      ? ((region === "US" ? b.weight_pct : b.nifty50_weight) || 0) - ((region === "US" ? a.weight_pct : a.nifty50_weight) || 0)
      : (b.weighted_pct_change || 0) - (a.weighted_pct_change || 0)
  );
  const activeSector = sortedSectors.find((s) => s.id === selectedSectorId) || sortedSectors[0];
  const activeStocksByWeight = activeSector
    ? [...(activeSector.stocks || [])].sort((a, b) => (b.sector_share || 0) - (a.sector_share || 0))
    : [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
          <div>
            <div className="card-title">
              <Layers size={15} className="cyan" />
              {region === "US"
                ? `US Market → ${usData?.count || 11} GICS Sectors (${usData?.total_stocks || 258} Stocks & ETFs)`
                : "India NSE → 15 Sectors (Weightage-Wise Heatmap)"}
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              {region === "US"
                ? `Market-cap weighted rotation across $${usData?.total_mcap_t ?? "—"}T total catalog. Click any sector to inspect top US leaders.`
                : "Ordered by Nifty 50 weightage (Financial Services 37.13% → IT 8.80% → Oil & Gas 8.20%). Focus on Top-3 heavyweights."}
            </div>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            {!lockedRegion && (
              <>
                <button
                  type="button"
                  className={`chip ${region === "IN" ? "active" : ""}`}
                  onClick={() => { setRegion("IN"); setSelectedSectorId("financial_services"); }}
                >
                  India (15 NSE)
                </button>
                <button
                  type="button"
                  className={`chip ${region === "US" ? "active" : ""}`}
                  onClick={() => { setRegion("US"); setSelectedSectorId("technology"); }}
                >
                  US (GICS Sectors)
                </button>
                <span style={{ width: 1, height: 14, background: "var(--border-accent)", margin: "0 2px" }} />
              </>
            )}
            <button type="button" className={`chip ${sortBy === "weight" ? "active" : ""}`} onClick={() => setSortBy("weight")}>
              Sort: Weight %
            </button>
            <button type="button" className={`chip ${sortBy === "move" ? "active" : ""}`} onClick={() => setSortBy("move")}>
              Sort: Live % Move
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => (region === "US" ? loadUsSectors(true) : onRefresh?.())}
              disabled={loading || usLoading}
            >
              <RefreshCw size={13} /> {usLoading ? "Loading..." : "Refresh"}
            </button>
          </div>
        </div>

        {region === "US" && usLoading && !usData ? (
          <div className="skeleton-box" style={{ height: 180, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
            Aggregating 258 US stocks &amp; ETFs across GICS sectors…
          </div>
        ) : sortedSectors.length > 0 && (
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
                {region === "US" ? "US GICS Sector Rotation (Click bar to inspect)" : "15-Sector Rotation Graph (Click bar to inspect)"}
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
                      {region === "IN" && <SectorImage sectorId={sec.id} sectorName={sec.name} size={18} radius={4} />}
                      <span style={{ fontSize: 11, fontWeight: 600, width: region === "US" ? 112 : 92, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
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
            const pct = sec.weighted_pct_change || 0;
            const isPos = pct >= 0;
            const intensity = Math.min(0.26, 0.05 + Math.abs(pct) * 0.07);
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
                    {region === "IN" && <SectorImage sectorId={sec.id} sectorName={sec.name} size={32} radius={7} />}
                    <div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)", fontWeight: 700 }}>
                        {region === "US"
                          ? sec.is_etf_bucket
                            ? `RANK #${sec.rank} · ${sec.stock_count} ETFs`
                            : `RANK #${sec.rank} · ${sec.weight_pct}% · ${fmtMcapB(sec.market_cap_b)}`
                          : `RANK #${sec.rank} · N50 WT ${sec.nifty50_weight}%`}
                      </div>
                      <div style={{ fontWeight: 700, fontSize: 13, marginTop: 2 }}>{sec.name}</div>
                    </div>
                  </div>
                  <div className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 800, fontSize: 13.5, whiteSpace: "nowrap" }}>
                    {pct >= 0 ? "+" : ""}{pct.toFixed(2)}%
                  </div>
                </div>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 8, fontSize: 11 }}>
                  <span style={{ color: "var(--text-secondary)" }}>
                    <span className="pos">{sec.advances}↑</span> / <span className="neg">{sec.declines}↓</span>
                  </span>
                  <span className="mono" style={{ color: "var(--text-muted)" }}>
                    {region === "US"
                      ? `Med P/E: ${sec.median_pe ?? "—"}`
                      : `Impact: ${sec.nifty_contribution_pct >= 0 ? "+" : ""}${sec.nifty_contribution_pct.toFixed(3)}%`}
                  </span>
                </div>

                {sec.top_mover && (
                  <div style={{ marginTop: 6, fontSize: 11, color: "var(--text-secondary)", display: "flex", justifyContent: "space-between" }}>
                    <span>Top: <strong style={{ color: "var(--text-primary)" }}>{String(sec.top_mover.symbol).replace(".NS", "")}</strong></span>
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
              {region === "IN" && <SectorImage sectorId={activeSector.id} sectorName={activeSector.name} size={36} radius={8} />}
              <div>
                <div className="card-title">
                  {activeSector.name} — Ranked Constituents
                </div>
                <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                  {activeSector.tagline}
                </div>
              </div>
            </div>
          </div>

          <div style={{ overflowX: "auto" }}>
            <table className="data-table compact">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th>Sector Share</th>
                  <th>LTP ({region === "US" ? "$" : "₹"})</th>
                  <th>Chg %</th>
                  {region === "US" ? (
                    <>
                      <th>P/E · Fwd P/E</th>
                      <th>52W Range</th>
                      <th>Signal</th>
                    </>
                  ) : (
                    <>
                      <th>Day Range</th>
                      <th>Volatility %</th>
                      <th>Trend</th>
                    </>
                  )}
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {activeStocksByWeight.map((st, idx) => {
                  const isPos = (st.pct_change || 0) >= 0;
                  const isTop3 = idx < 3;
                  return (
                    <tr key={st.symbol}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <SymbolLogo symbol={st.symbol} name={st.name} size={22} />
                          <div>
                            <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                              <span className={`badge ${isTop3 ? "badge-amber" : "badge-muted"}`} style={{ fontSize: 9 }}>
                                #{idx + 1}
                              </span>
                              <span style={{ fontWeight: 700 }}>{String(st.symbol).replace(".NS", "")}</span>
                              {st.nifty50 && <span className="badge badge-cyan" style={{ fontSize: 9 }}>N50</span>}
                              {isTop3 && <span style={{ fontSize: 8.5, color: "var(--amber)", fontWeight: 700 }}>LEADER</span>}
                            </div>
                            <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>{st.name}</div>
                          </div>
                        </div>
                      </td>
                      <td className="mono">{st.sector_share}%</td>
                      <td className="mono" style={{ fontWeight: 700 }}>
                        {region === "US"
                          ? `$${Number(st.price).toLocaleString("en-US", { minimumFractionDigits: 2 })}`
                          : `₹${Number(st.price).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`}
                      </td>
                      <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 2 }}>
                          {isPos ? <ArrowUpRight size={12} /> : <ArrowDownRight size={12} />}
                          {isPos ? "+" : ""}{Number(st.pct_change).toFixed(2)}%
                        </span>
                      </td>
                      {region === "US" ? (
                        <>
                          <td className="mono">
                            {st.trailing_pe != null ? st.trailing_pe.toFixed(1) : "—"} / <strong className="cyan">{st.forward_pe != null ? st.forward_pe.toFixed(1) : "—"}</strong>
                          </td>
                          <td className="mono" style={{ fontSize: 10.5, color: "var(--text-secondary)" }}>
                            ${st.day_low} – ${st.day_high}
                          </td>
                          <td>
                            <span className={`badge ${String(st.recommendation || "").includes("BUY") || String(st.recommendation || "").includes("STRONG") ? "badge-green" : "badge-muted"}`} style={{ fontSize: 9 }}>
                              {st.recommendation || "WATCH"} ({st.score ?? "—"})
                            </span>
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="mono" style={{ fontSize: 10.5, color: "var(--text-secondary)" }}>
                            {st.day_low} – {st.day_high}
                          </td>
                          <td className="mono">{Number(st.intraday_range_pct || 0).toFixed(2)}%</td>
                          <td>
                            <Sparkline data={st.sparkline} positive={isPos} />
                          </td>
                        </>
                      )}
                      <td>
                        <button type="button" className="btn btn-primary btn-sm" onClick={() => onSelectStock(st.symbol)}>
                          Analyze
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

      <WorldIndicesPanel onSelectSymbol={onSelectStock} initialRegion="All" />
    </div>
  );
}

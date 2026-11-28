import React, { useState } from "react";
import { Flame, RefreshCw, TrendingUp } from "lucide-react";

function heatColor(pct) {
  if (pct >= 2.0) return "#059669";
  if (pct >= 1.0) return "#10b981";
  if (pct >= 0.25) return "rgba(16, 185, 129, 0.45)";
  if (pct > -0.25) return "#1e293b";
  if (pct > -1.0) return "rgba(239, 68, 68, 0.45)";
  if (pct > -2.0) return "#dc2626";
  return "#991b1b";
}

export default function HeatmapsHub({ heatmapData, onSelectStock, onRefresh }) {
  const [hovered, setHovered] = useState(null);
  const treemap = heatmapData?.treemap || [];
  const scatter = heatmapData?.scatter_points || [];

  const maxImpact = Math.max(0.05, ...treemap.map((s) => Math.abs(s.nifty_contribution_pct || 0)));

  // Scatter bounds
  const minX = Math.min(-3.5, ...scatter.map((p) => p.pct_change));
  const maxX = Math.max(3.5, ...scatter.map((p) => p.pct_change));
  const maxY = Math.max(4.0, ...scatter.map((p) => p.volatility));
  const svgW = 520;
  const svgH = 260;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* 1. Proportional Market Treemap Heatmap */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <Flame size={15} className="cyan" />
              Live Nifty 15-Sector & 131-Stock Proportional Treemap Heatmap
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              Tile sizes reflect Nifty 50 sector weight & free-float share. Click any stock tile to open in AI Terminal.
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 10 }}>
              <span style={{ background: "#991b1b", padding: "2px 6px", borderRadius: 3 }}>≤-2%</span>
              <span style={{ background: "#1e293b", padding: "2px 6px", borderRadius: 3 }}>0%</span>
              <span style={{ background: "#059669", padding: "2px 6px", borderRadius: 3 }}>≥+2%</span>
            </div>
            <button className="btn btn-sm" onClick={onRefresh}>
              <RefreshCw size={12} /> Sync Heatmap
            </button>
          </div>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {treemap.map((sec) => (
            <div
              key={sec.id}
              style={{
                flex: `1 1 ${Math.max(210, Math.round(sec.nifty50_weight * 14))}px`,
                background: "var(--bg-root)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: 8,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 700, marginBottom: 6 }}>
                <span>{sec.name} ({sec.nifty50_weight}%)</span>
                <span className={`mono ${sec.weighted_pct_change >= 0 ? "pos" : "neg"}`}>
                  {sec.weighted_pct_change >= 0 ? "+" : ""}{sec.weighted_pct_change.toFixed(2)}%
                </span>
              </div>

              <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                {sec.stocks.map((st) => (
                  <button
                    key={st.symbol}
                    onClick={() => onSelectStock(st.symbol)}
                    onMouseEnter={() => setHovered(st)}
                    onMouseLeave={() => setHovered(null)}
                    style={{
                      flex: `1 1 ${Math.max(58, Math.min(130, Math.round(st.sector_share * 2.6 + 44)))}px`,
                      background: heatColor(st.pct_change),
                      border: "1px solid rgba(255,255,255,0.08)",
                      borderRadius: 5,
                      padding: "6px 5px",
                      color: "#f8fafc",
                      cursor: "pointer",
                      textAlign: "left",
                      minHeight: 44,
                    }}
                    title={`${st.name}: ₹${st.price} (${st.pct_change >= 0 ? "+" : ""}${st.pct_change}%) | Range ${st.intraday_range_pct}%`}
                  >
                    <div style={{ fontSize: 10, fontWeight: 800, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                      {st.short}
                    </div>
                    <div className="mono" style={{ fontSize: 10, opacity: 0.92 }}>
                      {st.pct_change >= 0 ? "+" : ""}{st.pct_change.toFixed(2)}%
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>

        {hovered && (
          <div style={{ marginTop: 8, fontSize: 11, color: "var(--cyan)" }}>
            Inspecting: <strong>{hovered.name} ({hovered.symbol})</strong> — LTP ₹{hovered.price} ({hovered.pct_change >= 0 ? "+" : ""}{hovered.pct_change}%) · Sector Share {hovered.sector_share}% · Day Volatility {hovered.intraday_range_pct}%
          </div>
        )}
      </div>

      {/* 2. Index Impact Waterfall + Momentum vs Volatility Bubble Matrix */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1.15fr", gap: 12 }}>
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <TrendingUp size={14} className="cyan" /> Nifty 50 Index Impact Attribution
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {treemap.map((sec) => {
              const imp = sec.nifty_contribution_pct || 0;
              const widthPct = Math.min(100, (Math.abs(imp) / maxImpact) * 100);
              const isPos = imp >= 0;
              return (
                <div key={sec.id} style={{ display: "grid", gridTemplateColumns: "135px 1fr 64px", alignItems: "center", gap: 8, fontSize: 11 }}>
                  <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{sec.name}</span>
                  <div style={{ background: "var(--bg-root)", height: 10, borderRadius: 4, overflow: "hidden" }}>
                    <div
                      style={{
                        width: `${widthPct}%`,
                        height: "100%",
                        background: isPos ? "var(--green)" : "var(--red)",
                        borderRadius: 4,
                      }}
                    />
                  </div>
                  <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ textAlign: "right", fontWeight: 700 }}>
                    {isPos ? "+" : ""}{imp.toFixed(3)}%
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">Momentum (%) vs Intraday Volatility (%) Scatter Matrix</div>
          </div>
          <svg viewBox={`0 0 ${svgW} ${svgH}`} style={{ width: "100%", height: 270, background: "var(--bg-root)", borderRadius: 8, border: "1px solid var(--border)" }}>
            {/* Zero X axis */}
            {(() => {
              const zeroX = ((0 - minX) / (maxX - minX)) * (svgW - 50) + 30;
              return <line x1={zeroX} y1={14} x2={zeroX} y2={svgH - 24} stroke="#334155" strokeDasharray="3 3" />;
            })()}
            {/* 2% Volatility Threshold Line */}
            {(() => {
              const y2 = svgH - 24 - (2.0 / maxY) * (svgH - 42);
              return (
                <>
                  <line x1={30} y1={y2} x2={svgW - 14} y2={y2} stroke="rgba(6,182,212,0.4)" strokeDasharray="4 3" />
                  <text x={34} y={y2 - 4} fill="#06b6d4" fontSize="9">2% Volatility Sweet Spot</text>
                </>
              );
            })()}
            {scatter.map((pt) => {
              const x = ((pt.pct_change - minX) / (maxX - minX)) * (svgW - 50) + 30;
              const y = svgH - 24 - (pt.volatility / maxY) * (svgH - 42);
              const r = Math.max(3.5, Math.min(9, pt.score / 12));
              const col = pt.pct_change >= 0 ? "#10b981" : "#ef4444";
              return (
                <g key={pt.symbol} style={{ cursor: "pointer" }} onClick={() => onSelectStock(pt.symbol)}>
                  <circle cx={x} cy={y} r={r} fill={col} fillOpacity="0.65" stroke={col} strokeWidth="1" />
                  {pt.score >= 76 && (
                    <text x={x + r + 2} y={y + 3} fill="#cbd5e1" fontSize="8.5">
                      {pt.short}
                    </text>
                  )}
                </g>
              );
            })}
            <text x={svgW / 2 - 45} y={svgH - 6} fill="#64748b" fontSize="10">Intraday % Change</text>
          </svg>
        </div>
      </div>
    </div>
  );
}

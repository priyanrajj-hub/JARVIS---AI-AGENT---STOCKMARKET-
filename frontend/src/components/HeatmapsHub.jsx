import React, { Suspense, lazy, useMemo, useState } from "react";
import { Flame, RefreshCw, TrendingUp } from "lucide-react";
import SectorImage from "./SectorImage";

const Market3DUniverse = lazy(() => import("./Market3DUniverse"));

function heatColor(pct) {
  if (pct >= 1.5) return "#047857";
  if (pct >= 0.4) return "#059669";
  if (pct >= 0.1) return "rgba(16, 185, 129, 0.48)";
  if (pct > -0.1) return "#1e293b";
  if (pct > -0.4) return "rgba(239, 68, 68, 0.48)";
  if (pct > -1.5) return "#dc2626";
  return "#991b1b";
}

/**
 * Squarified Treemap layout returning [{ ...item, x, y, w, h }] in pixel space.
 */
function squarify(items, x, y, w, h) {
  const valid = items.filter((d) => d._weight > 0);
  if (!valid.length || w <= 0 || h <= 0) return [];
  const total = valid.reduce((acc, d) => acc + d._weight, 0);
  if (total <= 0) return [];

  const totalArea = w * h;
  const scaled = [...valid]
    .sort((a, b) => b._weight - a._weight)
    .map((d) => ({ ...d, _area: (d._weight / total) * totalArea }));

  const out = [];

  function worstAspect(row, shortSide) {
    if (!row.length || shortSide <= 0) return Infinity;
    const sum = row.reduce((a, b) => a + b._area, 0);
    const maxA = Math.max(...row.map((r) => r._area));
    const minA = Math.min(...row.map((r) => r._area));
    const s2 = sum * sum;
    const l2 = shortSide * shortSide;
    return Math.max((l2 * maxA) / s2, s2 / (l2 * minA));
  }

  function layoutRow(row, rx, ry, rw, rh) {
    const rowArea = row.reduce((a, b) => a + b._area, 0);
    const horizontal = rw >= rh;
    if (horizontal) {
      const colW = rh > 0 ? rowArea / rh : 0;
      let cy = ry;
      for (const item of row) {
        const ih = colW > 0 ? item._area / colW : 0;
        out.push({ ...item, x: rx, y: cy, w: colW, h: ih });
        cy += ih;
      }
      return [rx + colW, ry, rw - colW, rh];
    } else {
      const rowH = rw > 0 ? rowArea / rw : 0;
      let cx = rx;
      for (const item of row) {
        const iw = rowH > 0 ? item._area / rowH : 0;
        out.push({ ...item, x: cx, y: ry, w: iw, h: rowH });
        cx += iw;
      }
      return [rx, ry + rowH, rw, rh - rowH];
    }
  }

  let rx = x;
  let ry = y;
  let rw = w;
  let rh = h;
  let row = [];

  for (const item of scaled) {
    const shortSide = Math.min(rw, rh);
    if (!row.length || worstAspect([...row, item], shortSide) <= worstAspect(row, shortSide)) {
      row.push(item);
    } else {
      [rx, ry, rw, rh] = layoutRow(row, rx, ry, rw, rh);
      row = [item];
    }
  }
  if (row.length) {
    layoutRow(row, rx, ry, rw, rh);
  }
  return out;
}

const HEATMAP_MODES = [
  { id: "nifty50", label: "Nifty 50 Weightage (Video Map)" },
  { id: "heavyweights", label: "Video Top-3 Core Heavyweights" },
  { id: "equal", label: "Equal Weight (2% / Stock)" },
  { id: "3d", label: "3D Market Galaxy" },
];

export default function HeatmapsHub({ heatmapData, niftyBenchmark, onSelectStock, onRefresh, region = "IN" }) {
  const isUs = region === "US";
  const currSym = isUs ? "$" : "₹";
  const idxLabel = isUs ? "US Market" : "Nifty 50";
  const modeOptions = isUs
    ? [
        { id: "nifty50", label: "US Market-Cap Weightage" },
        { id: "heavyweights", label: "Top-3 Core GICS Leaders" },
        { id: "equal", label: "Equal Weight (GICS)" },
        { id: "3d", label: "3D US Market Galaxy" },
      ]
    : HEATMAP_MODES;
  const [mode, setMode] = useState("nifty50");
  const [sectorFilter, setSectorFilter] = useState("all");
  const [hovered, setHovered] = useState(null);

  const treemap = heatmapData?.treemap || [];
  const videoHeavyweights = heatmapData?.video_heavyweights || [];
  const scatter = heatmapData?.scatter_points || [];

  const MAP_W = 1000;
  const MAP_H = 540;

  // Compute squarified rectangles in 1000x540 normalized coordinates (rendered via % CSS)
  const sectorLayout = useMemo(() => {
    if (mode === "heavyweights") return [];
    const weightedSectors = treemap.map((s) => ({
      ...s,
      _weight: mode === "equal" ? s.equal_weight : s.nifty50_weight,
    }));
    const boxes = squarify(weightedSectors, 0, 0, MAP_W, MAP_H);
    return boxes.map((sb) => {
      const headerH = sb.h >= 75 ? 20 : 14;
      const innerH = Math.max(10, sb.h - headerH);
      const innerStocks = squarify(
        (sb.stocks || []).map((st) => ({ ...st, _weight: Math.max(st.sector_share || 1, 0.8) })),
        0,
        0,
        sb.w,
        innerH
      );
      return { ...sb, headerH, innerH, innerStocks };
    });
  }, [treemap, mode]);

  const heavyweightLayout = useMemo(() => {
    if (mode !== "heavyweights") return [];
    return squarify(
      videoHeavyweights.map((h) => ({ ...h, _weight: Math.max(h.nifty_effective_weight || 0.4, 0.25) })),
      0,
      0,
      MAP_W,
      MAP_H
    );
  }, [videoHeavyweights, mode]);

  const SEC_W = 400;
  const SEC_H = 210;
  const perSectorLayouts = useMemo(() => {
    const filtered = treemap.filter((s) => {
      if (sectorFilter === "core") return s.is_core_sector;
      if (sectorFilter === "bullish") return s.weighted_pct_change >= 0;
      if (sectorFilter === "bearish") return s.weighted_pct_change < 0;
      return true;
    });
    return filtered.map((sec) => ({
      ...sec,
      tiles: squarify(
        (sec.stocks || []).map((st) => ({ ...st, _weight: Math.max(st.sector_share || 1, 0.8) })),
        0,
        0,
        SEC_W,
        SEC_H
      ),
    }));
  }, [treemap, sectorFilter]);

  const maxImpact = Math.max(0.05, ...treemap.map((s) => Math.abs(s.nifty_contribution_pct || 0)));

  const minX = Math.min(-3.5, ...scatter.map((p) => p.pct_change));
  const maxX = Math.max(3.5, ...scatter.map((p) => p.pct_change));
  const maxY = Math.max(4.0, ...scatter.map((p) => p.volatility));
  const svgW = 520;
  const svgH = 260;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* 1. True Proportional Weightage Treemap (YouTube Video Logic) */}
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div>
            <div className="card-title">
              <Flame size={15} className="cyan" />
              {isUs
                ? `US Market Heatmap — 11 GICS Sectors ($${heatmapData?.total_mcap_t ?? "—"}T Market Cap)`
                : "India NSE Weightage-Wise Market Heatmap (Nifty 50 → 15 Sectors)"}
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              {isUs
                ? "Tile areas are proportional to live US market capitalization across all 11 GICS equity sectors. Click any stock to open Chart & AI."
                : "Box areas are strictly proportional to Nifty 50 sector weight (Financial Services 37.13%, IT 8.80%, Oil & Gas 8.20%) and stock share inside each sector."}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 10 }}>
              <span style={{ background: "#991b1b", padding: "2px 6px", borderRadius: 3 }}>≤-1.5%</span>
              <span style={{ background: "#1e293b", padding: "2px 6px", borderRadius: 3 }}>0%</span>
              <span style={{ background: "#047857", padding: "2px 6px", borderRadius: 3 }}>≥+1.5%</span>
            </div>
            <button className="btn btn-sm" onClick={onRefresh}>
              <RefreshCw size={12} /> Sync Heatmap
            </button>
          </div>
        </div>

        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
          {modeOptions.map((m) => (
            <button
              key={m.id}
              className={`chip ${mode === m.id ? "active" : ""}`}
              onClick={() => setMode(m.id)}
            >
              {m.label}
            </button>
          ))}
        </div>

        {/* Squarified Treemap Canvas or 3D Market Galaxy */}
        {mode === "3d" ? (
          <Suspense fallback={<div className="skeleton-box" style={{ height: 420, display: "flex", alignItems: "center", justifyContent: "center" }}>Loading 3D Market Universe…</div>}>
            <Market3DUniverse
              sectors={treemap}
              heavyweights={videoHeavyweights}
              niftyPrice={niftyBenchmark?.price || 0}
              niftyPct={niftyBenchmark?.pct_change || 0}
              onSelectStock={onSelectStock}
            />
          </Suspense>
        ) : (
        <div
          style={{
            position: "relative",
            width: "100%",
            height: 540,
            background: "#05080f",
            borderRadius: 8,
            overflow: "hidden",
            border: "1px solid var(--border-accent)",
          }}
        >
          {mode !== "heavyweights"
            ? sectorLayout.map((sec) => {
                const isPos = sec.weighted_pct_change >= 0;
                const wLabel = mode === "equal" ? `${sec.equal_weight}% EW` : `${sec.nifty50_weight}%`;
                return (
                  <div
                    key={sec.id}
                    style={{
                      position: "absolute",
                      left: `${(sec.x / MAP_W) * 100}%`,
                      top: `${(sec.y / MAP_H) * 100}%`,
                      width: `${(sec.w / MAP_W) * 100}%`,
                      height: `${(sec.h / MAP_H) * 100}%`,
                      border: "1.5px solid #070b12",
                      background: "#0b111e",
                      overflow: "hidden",
                    }}
                  >
                    {/* Sector Header Bar */}
                    <div
                      style={{
                        height: `${(sec.headerH / sec.h) * 100}%`,
                        padding: "0 5px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        background: "#0f172a",
                        borderBottom: "1px solid #1e293b",
                        fontSize: sec.w > 130 ? 10 : 8.5,
                        fontWeight: 700,
                        whiteSpace: "nowrap",
                        overflow: "hidden",
                      }}
                      title={`${sec.name} | ${isUs ? "US Wt" : "Nifty Wt"}: ${sec.nifty50_weight}% | EW: ${sec.equal_weight}% | ${sec.weighted_pct_change >= 0 ? "+" : ""}${sec.weighted_pct_change}%`}
                    >
                      <span style={{ overflow: "hidden", textOverflow: "ellipsis", color: "#e2e8f0" }}>
                        {sec.name} ({wLabel})
                      </span>
                      {sec.w > 110 && (
                        <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ marginLeft: 4 }}>
                          {isPos ? "+" : ""}{sec.weighted_pct_change.toFixed(2)}%
                        </span>
                      )}
                    </div>

                    {/* Inner Proportional Stock Tiles */}
                    <div
                      style={{
                        position: "relative",
                        width: "100%",
                        height: `${(sec.innerH / sec.h) * 100}%`,
                      }}
                    >
                      {sec.innerStocks.map((st) => {
                        const showTicker = st.w >= 34 && st.h >= 22;
                        const showPct = st.w >= 46 && st.h >= 34;
                        const showShare = st.w >= 72 && st.h >= 48;
                        return (
                          <button
                            key={st.symbol}
                            onClick={() => onSelectStock(st.symbol)}
                            onMouseEnter={() => setHovered({ ...st, sector_name: sec.name, sector_weight: sec.nifty50_weight })}
                            onMouseLeave={() => setHovered(null)}
                            style={{
                              position: "absolute",
                              left: `${(st.x / sec.w) * 100}%`,
                              top: `${(st.y / sec.innerH) * 100}%`,
                              width: `${(st.w / sec.w) * 100}%`,
                              height: `${(st.h / sec.innerH) * 100}%`,
                              background: heatColor(st.pct_change),
                              border: st.is_top3 ? "1px solid rgba(255,255,255,0.22)" : "1px solid rgba(7,11,18,0.8)",
                              color: "#f8fafc",
                              cursor: "pointer",
                              display: "flex",
                              flexDirection: "column",
                              alignItems: "center",
                              justifyContent: "center",
                              padding: 2,
                              overflow: "hidden",
                            }}
                            title={`${st.name} (${st.symbol}) | Sector Share: ${st.sector_share}% | ${idxLabel} Wt: ${st.nifty_effective_weight}% | LTP: ${currSym}${st.price} (${st.pct_change >= 0 ? "+" : ""}${st.pct_change}%)`}
                          >
                            {showTicker && (
                              <span style={{ fontSize: st.w > 95 ? 11 : 9, fontWeight: 800, lineHeight: 1.1 }}>
                                {st.short}
                              </span>
                            )}
                            {showPct && (
                              <span className="mono" style={{ fontSize: st.w > 95 ? 10 : 8.5, opacity: 0.95 }}>
                                {st.pct_change >= 0 ? "+" : ""}{st.pct_change.toFixed(2)}%
                              </span>
                            )}
                            {showShare && (
                              <span style={{ fontSize: 8, opacity: 0.78 }}>
                                #{st.heavyweight_rank} · {st.sector_share}%
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })
            : heavyweightLayout.map((hw) => {
                const showTicker = hw.w >= 40 && hw.h >= 28;
                const showDetails = hw.w >= 85 && hw.h >= 52;
                return (
                  <button
                    key={hw.symbol}
                    onClick={() => onSelectStock(hw.symbol)}
                    onMouseEnter={() => setHovered(hw)}
                    onMouseLeave={() => setHovered(null)}
                    style={{
                      position: "absolute",
                      left: `${(hw.x / MAP_W) * 100}%`,
                      top: `${(hw.y / MAP_H) * 100}%`,
                      width: `${(hw.w / MAP_W) * 100}%`,
                      height: `${(hw.h / MAP_H) * 100}%`,
                      background: heatColor(hw.pct_change),
                      border: "1.5px solid #070b12",
                      color: "#f8fafc",
                      cursor: "pointer",
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      justifyContent: "center",
                      padding: 4,
                      overflow: "hidden",
                    }}
                    title={`${hw.name} (${hw.sector_name}) | ${idxLabel} Wt: ${hw.nifty_effective_weight}% | LTP: ${currSym}${hw.price} (${hw.pct_change >= 0 ? "+" : ""}${hw.pct_change}%)`}
                  >
                    {showTicker && (
                      <>
                        <span style={{ fontSize: hw.w > 110 ? 13 : 10, fontWeight: 800 }}>
                          {hw.short}
                        </span>
                        <span className="mono" style={{ fontSize: hw.w > 110 ? 12 : 9.5, fontWeight: 700 }}>
                          {hw.pct_change >= 0 ? "+" : ""}{hw.pct_change.toFixed(2)}%
                        </span>
                      </>
                    )}
                    {showDetails && (
                      <span style={{ fontSize: 9, opacity: 0.82, marginTop: 2 }}>
                        {hw.sector_name} · Eff Wt {hw.nifty_effective_weight}%
                      </span>
                    )}
                  </button>
                );
              })}
        </div>
        )}

        <div style={{ marginTop: 8, minHeight: 18, fontSize: 11, color: hovered ? "var(--cyan)" : "var(--text-muted)" }}>
          {hovered ? (
            <>
              <strong>{hovered.name} ({hovered.symbol})</strong> — {hovered.sector_name} ({hovered.sector_weight}%) · Sector Share <strong>{hovered.sector_share}%</strong> · {idxLabel} Wt <strong>{hovered.nifty_effective_weight}%</strong> · LTP {currSym}{hovered.price} (<strong>{hovered.pct_change >= 0 ? "+" : ""}{hovered.pct_change}%</strong>)
            </>
          ) : (
            `Hover any block to inspect exact Sector Share %, ${idxLabel} Weight %, and Live LTP; click to open in AI Terminal.`
          )}
        </div>
      </div>

      {/* 1B. Separate Per-Sector Weightage Heatmaps (All 15 Sectors Individually) */}
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div>
            <div className="card-title">
              <Flame size={15} className="cyan" />
              Separate Sector-by-Sector Weightage Heatmaps ({perSectorLayouts.length} Sectors)
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              Dedicated proportional treemap for each sector individually — tile size shows exact constituent share % inside that sector.
            </div>
          </div>
          <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
            {[
              ["all", isUs ? "All 11 Sectors" : "All 15 Sectors"],
              ["core", isUs ? "Core 6 GICS Sectors" : "Core 8 Video Sectors"],
              ["bullish", "Bullish Sectors"],
              ["bearish", "Bearish Sectors"],
            ].map(([id, label]) => (
              <button
                key={id}
                className={`chip ${sectorFilter === id ? "active" : ""}`}
                onClick={() => setSectorFilter(id)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))", gap: 10 }}>
          {perSectorLayouts.map((sec, sIdx) => {
            const isPos = sec.weighted_pct_change >= 0;
            return (
              <div
                key={sec.id}
                style={{
                  background: "var(--bg-root)",
                  border: "1px solid var(--border-accent)",
                  borderRadius: 8,
                  padding: 8,
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {!isUs && <SectorImage sectorId={sec.id} sectorName={sec.name} size={28} radius={7} />}
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                        <strong style={{ fontSize: 12.5 }}>{sIdx + 1}. {sec.name}</strong>
                        {sec.is_core_sector && (
                          <span className="badge badge-cyan" style={{ fontSize: 9 }}>CORE</span>
                      )}
                    </div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                        {isUs ? "US Wt" : "Nifty Wt"}: <strong>{sec.nifty50_weight}%</strong> · Equal Wt: {sec.equal_weight}%
                      </div>
                    </div>
                  </div>
                  <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 14, fontWeight: 800 }}>
                    {isPos ? "+" : ""}{sec.weighted_pct_change.toFixed(2)}%
                  </span>
                </div>

                <div
                  style={{
                    position: "relative",
                    width: "100%",
                    height: 210,
                    background: "#05080f",
                    borderRadius: 6,
                    overflow: "hidden",
                    border: "1px solid var(--border)",
                  }}
                >
                  {sec.tiles.map((st) => {
                    const showTicker = st.w >= 38 && st.h >= 24;
                    const showPct = st.w >= 48 && st.h >= 34;
                    const showShare = st.w >= 72 && st.h >= 50;
                    return (
                      <button
                        key={st.symbol}
                        onClick={() => onSelectStock(st.symbol)}
                        onMouseEnter={() => setHovered({ ...st, sector_name: sec.name, sector_weight: sec.nifty50_weight })}
                        onMouseLeave={() => setHovered(null)}
                        style={{
                          position: "absolute",
                          left: `${(st.x / SEC_W) * 100}%`,
                          top: `${(st.y / SEC_H) * 100}%`,
                          width: `${(st.w / SEC_W) * 100}%`,
                          height: `${(st.h / SEC_H) * 100}%`,
                          background: heatColor(st.pct_change),
                          border: st.is_top3 ? "1px solid rgba(255,255,255,0.24)" : "1px solid rgba(7,11,18,0.85)",
                          color: "#f8fafc",
                          cursor: "pointer",
                          display: "flex",
                          flexDirection: "column",
                          alignItems: "center",
                          justifyContent: "center",
                          padding: 2,
                          overflow: "hidden",
                        }}
                        title={`${st.name} (${st.symbol}) | #${st.heavyweight_rank} in ${sec.name} (${st.sector_share}%) | LTP ${currSym}${st.price} (${st.pct_change >= 0 ? "+" : ""}${st.pct_change}%)`}
                      >
                        {showTicker && (
                          <span style={{ fontSize: st.w > 95 ? 11 : 9.5, fontWeight: 800, lineHeight: 1.1 }}>
                            {st.short}
                          </span>
                        )}
                        {showPct && (
                          <span className="mono" style={{ fontSize: st.w > 95 ? 10 : 8.5, opacity: 0.95 }}>
                            {st.pct_change >= 0 ? "+" : ""}{st.pct_change.toFixed(2)}%
                          </span>
                        )}
                        {showShare && (
                          <span style={{ fontSize: 8.5, opacity: 0.82 }}>
                            #{st.heavyweight_rank} · {st.sector_share}%
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2. Index Impact Waterfall + Momentum vs Volatility Bubble Matrix */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1.15fr", gap: 12 }}>
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <TrendingUp size={14} className="cyan" /> {idxLabel} Index Impact Attribution (Weight × Move)
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {treemap.map((sec) => {
              const imp = sec.nifty_contribution_pct || 0;
              const widthPct = Math.min(100, (Math.abs(imp) / maxImpact) * 100);
              const isPos = imp >= 0;
              return (
                <div key={sec.id} style={{ display: "grid", gridTemplateColumns: "155px 1fr 64px", alignItems: "center", gap: 8, fontSize: 11 }}>
                  <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                    {sec.name} <span style={{ color: "var(--text-muted)", fontSize: 10 }}>({sec.nifty50_weight}%)</span>
                  </span>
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
            <div className="card-title">{isUs ? "1D Move (%) vs % Off 52W High Scatter Matrix" : "Momentum (%) vs Intraday Volatility (%) Scatter Matrix"}</div>
          </div>
          <svg viewBox={`0 0 ${svgW} ${svgH}`} style={{ width: "100%", height: 270, background: "var(--bg-root)", borderRadius: 8, border: "1px solid var(--border)" }}>
            {(() => {
              const zeroX = ((0 - minX) / (maxX - minX)) * (svgW - 64) + 32;
              return <line x1={zeroX} y1={14} x2={zeroX} y2={svgH - 24} stroke="#334155" strokeDasharray="3 3" />;
            })()}
            {(() => {
              const y2 = svgH - 24 - (2.0 / maxY) * (svgH - 42);
              return (
                <>
                  <line x1={32} y1={y2} x2={svgW - 18} y2={y2} stroke="rgba(6,182,212,0.4)" strokeDasharray="4 3" />
                  <text x={36} y={y2 - 4} fill="#06b6d4" fontSize="9">{isUs ? "2% Near 52W High" : "2% Volatility Sweet Spot"}</text>
                </>
              );
            })()}
            {(() => {
              const placed = [];
              const sortedPts = [...scatter].sort((a, b) => (b.score || 0) - (a.score || 0));
              return sortedPts.map((pt) => {
                const x = ((pt.pct_change - minX) / (maxX - minX)) * (svgW - 64) + 32;
                const y = svgH - 24 - (pt.volatility / maxY) * (svgH - 42);
                const r = Math.max(3.5, Math.min(9, pt.score / 12));
                const col = pt.pct_change >= 0 ? "#10b981" : "#ef4444";
                const lbl = String(pt.short || "");
                const lblW = Math.max(24, lbl.length * 5.2 + 4);
                const labelX = x > svgW - 70 ? x - r - lblW : x + r + 3;
                const labelY = y + 3;
                const box = { x1: labelX - 1, y1: labelY - 9, x2: labelX + lblW, y2: labelY + 2 };
                const collides = placed.some((b) => box.x1 < b.x2 && box.x2 > b.x1 && box.y1 < b.y2 && box.y2 > b.y1);
                const showLbl = pt.score >= 78 && !collides && box.y1 > 6 && box.y2 < svgH - 16;
                if (showLbl) placed.push(box);
                return (
                  <g key={pt.symbol} style={{ cursor: "pointer" }} onClick={() => onSelectStock(pt.symbol)}>
                    <circle cx={x} cy={y} r={r} fill={col} fillOpacity="0.65" stroke={col} strokeWidth="1" />
                    {showLbl && (
                      <text x={labelX} y={labelY} fill="#cbd5e1" fontSize="8.5">
                        {lbl}
                      </text>
                    )}
                  </g>
                );
              });
            })()}
            <text x={svgW / 2 - 42} y={svgH - 6} fill="#64748b" fontSize="10">{isUs ? "1D % Change" : "Intraday % Change"}</text>
          </svg>
        </div>
      </div>
    </div>
  );
}

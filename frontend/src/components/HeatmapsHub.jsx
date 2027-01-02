import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ChevronRight, Flame, Maximize2, Minimize2, RefreshCw, Search, TrendingUp } from "lucide-react";
import LOGO_MANIFEST from "../data/logoManifest.json";
import SectorImage from "./SectorImage";

const Market3DUniverse = lazy(() => import("./Market3DUniverse"));

/**
 * Rich, desaturated TradingView-grade matte heatmap color ramp.
 */
function heatColor(pct) {
  if (pct >= 3.0) return "#087f47";
  if (pct >= 1.75) return "#0e6d41";
  if (pct >= 0.75) return "#16573b";
  if (pct >= 0.12) return "#1e4234";
  if (pct > -0.12) return "#2b313a";
  if (pct > -0.75) return "#532229";
  if (pct > -1.75) return "#791f28";
  if (pct > -3.0) return "#991d26";
  return "#b41f2a";
}

function getLogoSrc(symbol = "") {
  const up = String(symbol || "").toUpperCase();
  return LOGO_MANIFEST[up] || LOGO_MANIFEST[symbol] || "";
}

/**
 * Ultra-light circular brand logo badge for dense treemap tiles (131 IN / 205 US).
 * Zero external requests — reads directly from local bundled logoManifest.json.
 */
function TileLogo({ symbol, size, borderColor = "rgba(255,255,255,0.22)" }) {
  const src = getLogoSrc(symbol);
  if (!src) {
    const clean = String(symbol || "").replace(/^\^/, "").replace(/\.(NS|BO)$/i, "").slice(0, 2);
    return (
      <span
        style={{
          width: size,
          height: size,
          minWidth: size,
          borderRadius: "50%",
          background: "rgba(15,23,42,0.72)",
          border: `1px solid ${borderColor}`,
          color: "#f8fafc",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: Math.max(7, Math.round(size * 0.42)),
          fontWeight: 800,
          lineHeight: 1,
          flexShrink: 0,
        }}
      >
        {clean}
      </span>
    );
  }
  return (
    <img
      src={src}
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      draggable={false}
      style={{
        width: size,
        height: size,
        minWidth: size,
        borderRadius: "50%",
        objectFit: "cover",
        border: `1px solid ${borderColor}`,
        boxShadow: size >= 24 ? "0 3px 10px rgba(0,0,0,0.42)" : "0 1px 3px rgba(0,0,0,0.4)",
        background: "#f8fafc",
        display: "block",
        flexShrink: 0,
        pointerEvents: "none",
      }}
    />
  );
}

/**
 * Squarified Treemap layout returning [{ ...item, x, y, w, h }] in pixel coordinates.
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
    }
    const rowH = rw > 0 ? rowArea / rw : 0;
    let cx = rx;
    for (const item of row) {
      const iw = rowH > 0 ? item._area / rowH : 0;
      out.push({ ...item, x: cx, y: ry, w: iw, h: rowH });
      cx += iw;
    }
    return [rx, ry + rowH, rw, rh - rowH];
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

const SCALE_STOPS = [
  { label: "≤-3%", bg: "#b41f2a" },
  { label: "-2%", bg: "#991d26" },
  { label: "-1%", bg: "#791f28" },
  { label: "0%", bg: "#2b313a" },
  { label: "+1%", bg: "#16573b" },
  { label: "+2%", bg: "#0e6d41" },
  { label: "≥+3%", bg: "#087f47" },
];

export default function HeatmapsHub({ heatmapData, niftyBenchmark, onSelectStock, onRefresh, region = "IN" }) {
  const isUs = region === "US";
  const currSym = isUs ? "$" : "₹";
  const idxLabel = isUs ? "US Market" : "Nifty 50";

  const modeOptions = isUs
    ? [
        { id: "nifty50", label: "Market Cap" },
        { id: "heavyweights", label: "Top-3 Leaders" },
        { id: "equal", label: "Equal Weight" },
        { id: "3d", label: "3D Galaxy" },
      ]
    : [
        { id: "nifty50", label: "Nifty Weight" },
        { id: "heavyweights", label: "Top-3 Heavyweights" },
        { id: "equal", label: "Equal Weight" },
        { id: "3d", label: "3D Galaxy" },
      ];

  const [mode, setMode] = useState("nifty50");
  const [sectorFilter, setSectorFilter] = useState("all");
  const [zoomSectorId, setZoomSectorId] = useState(null);
  const [showLogos, setShowLogos] = useState(true);
  const [highlightQ, setHighlightQ] = useState("");
  const [tallMap, setTallMap] = useState(false);
  const [hovered, setHovered] = useState(null);
  const [tooltipPos, setTooltipPos] = useState({ x: 0, y: 0 });

  const containerRef = useRef(null);
  const [mapDims, setMapDims] = useState({ w: 1080, h: 600 });

  const targetH = tallMap ? 720 : 600;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 100) {
        setMapDims({ w: Math.round(rect.width), h: targetH });
      }
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [targetH, mode]);

  const treemap = heatmapData?.treemap || [];
  const videoHeavyweights = heatmapData?.video_heavyweights || [];
  const scatter = heatmapData?.scatter_points || [];
  const totalStocks = useMemo(
    () => treemap.reduce((acc, s) => acc + (s.stocks?.length || 0), 0),
    [treemap]
  );

  const zoomedSector = useMemo(
    () => (zoomSectorId ? treemap.find((s) => s.id === zoomSectorId) || null : null),
    [treemap, zoomSectorId]
  );

  const qNorm = highlightQ.trim().toLowerCase();
  const isMatch = useCallback(
    (st) => {
      if (!qNorm) return true;
      return (
        String(st.short || "").toLowerCase().includes(qNorm) ||
        String(st.name || "").toLowerCase().includes(qNorm) ||
        String(st.symbol || "").toLowerCase().includes(qNorm)
      );
    },
    [qNorm]
  );

  const MAP_W = Math.max(320, mapDims.w);
  const MAP_H = targetH;

  // Main proportional treemap layout in ACTUAL pixel dimensions so logo sizes are razor-accurate!
  const sectorLayout = useMemo(() => {
    if (mode === "heavyweights" || mode === "3d") return [];
    const sourceSectors = zoomedSector ? [zoomedSector] : treemap;
    const weightedSectors = sourceSectors.map((s) => ({
      ...s,
      _weight: mode === "equal" ? s.equal_weight : s.nifty50_weight,
    }));
    const boxes = squarify(weightedSectors, 0, 0, MAP_W, MAP_H);
    return boxes.map((sb) => {
      const headerH = sb.h >= 64 ? 20 : sb.h >= 40 ? 15 : 0;
      const innerH = Math.max(8, sb.h - headerH);
      const innerStocks = squarify(
        (sb.stocks || []).map((st) => ({ ...st, _weight: Math.max(st.sector_share || 1, 0.7) })),
        0,
        0,
        sb.w,
        innerH
      );
      return { ...sb, headerH, innerH, innerStocks };
    });
  }, [treemap, zoomedSector, mode, MAP_W, MAP_H]);

  const heavyweightLayout = useMemo(() => {
    if (mode !== "heavyweights") return [];
    return squarify(
      videoHeavyweights.map((h) => ({ ...h, _weight: Math.max(h.nifty_effective_weight || 0.4, 0.25) })),
      0,
      0,
      MAP_W,
      MAP_H
    );
  }, [videoHeavyweights, mode, MAP_W, MAP_H]);

  const SEC_W = 360;
  const SEC_H = 220;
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
        (sec.stocks || []).map((st) => ({ ...st, _weight: Math.max(st.sector_share || 1, 0.7) })),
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

  const handleTileHover = (e, item) => {
    setHovered(item);
    setTooltipPos({ x: e.clientX, y: e.clientY });
  };

  const renderTileContent = (st, wPx, hPx, isBigMode = false) => {
    const minSide = Math.min(wPx, hPx);
    const pctStr = `${st.pct_change >= 0 ? "+" : ""}${Number(st.pct_change).toFixed(2)}%`;
    const tickerLen = String(st.short || "").length;
    const fitTickerSz = (cap, floor) => {
      const byWidth = (wPx - 8) / Math.max(tickerLen * 0.68, 2.5);
      return Math.round(Math.max(floor, Math.min(cap, byWidth)));
    };
    const canFitTicker = (minPx = 7.5) => (wPx - 8) / Math.max(tickerLen * 0.66, 2.5) >= minPx;

    if (showLogos) {
      // Hero / Large tiles: centered logo + crisp fitted ticker + %
      if (wPx >= 90 && hPx >= 86) {
        const logoSz = Math.round(Math.min(isBigMode ? 58 : 48, minSide * 0.36));
        const tickerSz = fitTickerSz(Math.min(18, minSide * 0.115), 9);
        const pctSz = Math.round(Math.max(10, Math.min(13.5, minSide * 0.088)));
        return (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 4, maxWidth: "100%" }}>
            <TileLogo symbol={st.symbol} size={logoSz} />
            <span style={{ fontSize: tickerSz, fontWeight: 800, letterSpacing: "0.01em", lineHeight: 1.05, whiteSpace: "nowrap", maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis", textShadow: "0 1px 2px rgba(0,0,0,0.45)" }}>
              {st.short}
            </span>
            <span className="mono" style={{ fontSize: pctSz, fontWeight: 600, opacity: 0.94, lineHeight: 1 }}>
              {pctStr}
            </span>
          </div>
        );
      }
      // Medium tiles: compact logo + ticker (only if it cleanly fits!) + %
      if (wPx >= 58 && hPx >= 56) {
        const showTicker = canFitTicker(7.6);
        const logoSz = Math.round(Math.min(showTicker ? 30 : 34, minSide * (showTicker ? 0.42 : 0.48)));
        const tickerSz = fitTickerSz(wPx >= 76 ? 10.5 : 9, 7.6);
        return (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 2, maxWidth: "100%" }}>
            <TileLogo symbol={st.symbol} size={logoSz} />
            {showTicker && (
              <span style={{ fontSize: tickerSz, fontWeight: 800, lineHeight: 1.05, whiteSpace: "nowrap", maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis" }}>
                {st.short}
              </span>
            )}
            <span className="mono" style={{ fontSize: 8.5, opacity: 0.92, lineHeight: 1 }}>
              {pctStr}
            </span>
          </div>
        );
      }
      // Small square tiles: clean circular logo (+ % if tall enough)
      if (wPx >= 28 && hPx >= 28) {
        const showTinyPct = hPx >= 44 && wPx >= 42;
        const logoSz = Math.round(Math.max(16, Math.min(26, showTinyPct ? minSide * 0.46 : minSide * 0.62)));
        return (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 2 }}>
            <TileLogo symbol={st.symbol} size={logoSz} />
            {showTinyPct && (
              <span className="mono" style={{ fontSize: 8, opacity: 0.9, lineHeight: 1 }}>
                {pctStr}
              </span>
            )}
          </div>
        );
      }
      // Tiny icon-only tiles (TradingView mosaic density)
      if (wPx >= 17 && hPx >= 17) {
        const logoSz = Math.round(Math.max(12, Math.min(18, minSide - 5)));
        return <TileLogo symbol={st.symbol} size={logoSz} borderColor="rgba(255,255,255,0.16)" />;
      }
      return null;
    }

    // Text-only mode
    if (wPx >= 42 && hPx >= 24 && canFitTicker(7.5)) {
      return (
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", maxWidth: "100%" }}>
          <span style={{ fontSize: fitTickerSz(wPx > 95 ? 13 : 9.5, 7.5), fontWeight: 800, lineHeight: 1.1, whiteSpace: "nowrap" }}>{st.short}</span>
          {hPx >= 36 && wPx >= 50 && (
            <span className="mono" style={{ fontSize: wPx > 95 ? 11 : 8.5, opacity: 0.9 }}>{pctStr}</span>
          )}
        </div>
      );
    }
    return null;
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Primary TradingView-Style Heatmap Shell */}
      <div
        className="card"
        style={{
          padding: "10px 12px",
          background: "#0b0f14",
          borderColor: "rgba(255,255,255,0.09)",
        }}
      >
        {/* Crisp Minimal Controls Toolbar */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 8,
            marginBottom: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginRight: 4 }}>
              <Flame size={15} className="cyan" />
              <span style={{ fontSize: 13, fontWeight: 800, letterSpacing: "0.01em", color: "#f8fafc" }}>
                {isUs ? "US Market Heatmap" : "India NSE Heatmap"}
              </span>
              <span className="mono" style={{ fontSize: 10.5, color: "#94a3b8" }}>
                {isUs ? `$${heatmapData?.total_mcap_t ?? "—"}T · ${totalStocks} cos` : `15 Sectors · ${totalStocks} cos`}
              </span>
            </div>

            {zoomedSector && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setZoomSectorId(null)}
                style={{ padding: "3px 8px", fontSize: 11 }}
              >
                <ArrowLeft size={12} /> All Sectors
              </button>
            )}

            <div className="hm-seg-group">
              {modeOptions.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`hm-seg-btn ${mode === m.id ? "active" : ""}`}
                  onClick={() => {
                    setMode(m.id);
                    if (m.id === "heavyweights" || m.id === "3d") setZoomSectorId(null);
                  }}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <div style={{ position: "relative" }}>
              <Search size={12} style={{ position: "absolute", left: 8, top: 7, color: "#64748b" }} />
              <input
                className="input-field"
                style={{
                  width: 145,
                  paddingLeft: 25,
                  paddingTop: 4,
                  paddingBottom: 4,
                  fontSize: 11,
                  borderRadius: 999,
                  background: "#06090d",
                  borderColor: "rgba(255,255,255,0.12)",
                }}
                placeholder="Find ticker..."
                aria-label="Highlight ticker on heatmap"
                value={highlightQ}
                onChange={(e) => setHighlightQ(e.target.value)}
              />
            </div>

            <button
              type="button"
              className={`chip ${showLogos ? "active" : ""}`}
              style={{ borderRadius: 999, padding: "4px 10px", fontSize: 10.5 }}
              onClick={() => setShowLogos((v) => !v)}
            >
              Logos {showLogos ? "ON" : "OFF"}
            </button>

            <button
              type="button"
              className="btn btn-sm"
              style={{ borderRadius: 999, padding: "4px 8px" }}
              onClick={() => setTallMap((v) => !v)}
              title={tallMap ? "Standard height" : "Expand map height"}
              aria-label={tallMap ? "Shrink heatmap height" : "Expand heatmap height"}
            >
              {tallMap ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
            </button>

            <button
              type="button"
              className="btn btn-sm"
              style={{ borderRadius: 999, padding: "4px 9px" }}
              onClick={onRefresh}
              title="Sync live quotes"
            >
              <RefreshCw size={12} /> Sync
            </button>
          </div>
        </div>

        {/* Treemap Canvas or 3D Galaxy */}
        {mode === "3d" ? (
          <Suspense
            fallback={
              <div className="skeleton-box" style={{ height: 480, display: "flex", alignItems: "center", justifyContent: "center" }}>
                Loading 3D Market Universe…
              </div>
            }
          >
            <Market3DUniverse
              sectors={treemap}
              heavyweights={videoHeavyweights}
              region={region}
              coreSymbol={niftyBenchmark?.symbol || (isUs ? "^GSPC" : "^NSEI")}
              coreLabel={
                isUs
                  ? (niftyBenchmark?.name && !niftyBenchmark.name.startsWith("^") ? niftyBenchmark.name : "S&P 500")
                  : "NIFTY 50"
              }
              niftyPrice={niftyBenchmark?.price || 0}
              niftyPct={niftyBenchmark?.pct_change || 0}
              onSelectStock={onSelectStock}
            />
          </Suspense>
        ) : (
          <div
            ref={containerRef}
            className="hm-canvas"
            style={{ height: MAP_H }}
            onMouseLeave={() => setHovered(null)}
          >
            {mode !== "heavyweights"
              ? sectorLayout.map((sec) => {
                  const isPos = sec.weighted_pct_change >= 0;
                  const wLabel = mode === "equal" ? `${sec.equal_weight}%` : `${sec.nifty50_weight}%`;
                  return (
                    <div
                      key={sec.id}
                      className="hm-sector-box"
                      style={{
                        left: `${(sec.x / MAP_W) * 100}%`,
                        top: `${(sec.y / MAP_H) * 100}%`,
                        width: `${(sec.w / MAP_W) * 100}%`,
                        height: `${(sec.h / MAP_H) * 100}%`,
                      }}
                    >
                      {sec.headerH > 0 && (
                        <button
                          type="button"
                          className="hm-sector-hdr"
                          style={{ height: sec.headerH, gap: 6 }}
                          onClick={() => setZoomSectorId((cur) => (cur === sec.id ? null : sec.id))}
                          title={`Click to ${zoomedSector ? "zoom out to all sectors" : `zoom into ${sec.name}`} · ${wLabel} weight`}
                        >
                          <span style={{ flex: 1, minWidth: 0, display: "inline-flex", alignItems: "center", gap: 2, overflow: "hidden" }}>
                            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{sec.name}</span>
                            {sec.w > 96 && <ChevronRight size={10} style={{ opacity: 0.55, flexShrink: 0 }} />}
                          </span>
                          {sec.w > 132 && (
                            <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 9.5, fontWeight: 700, flexShrink: 0 }}>
                              {isPos ? "+" : ""}{sec.weighted_pct_change.toFixed(2)}%
                            </span>
                          )}
                        </button>
                      )}

                      <div
                        style={{
                          position: "relative",
                          width: "100%",
                          height: `calc(100% - ${sec.headerH}px)`,
                        }}
                      >
                        {sec.innerStocks.map((st) => {
                          const matched = isMatch(st);
                          const isHov = hovered?.symbol === st.symbol;
                          return (
                            <button
                              key={st.symbol}
                              type="button"
                              className="hm-tile"
                              onClick={() => onSelectStock(st.symbol)}
                              onMouseMove={(e) =>
                                handleTileHover(e, {
                                  ...st,
                                  sector_name: sec.name,
                                  sector_weight: sec.nifty50_weight,
                                })
                              }
                              onMouseLeave={() => setHovered(null)}
                              aria-label={`${st.name} ${st.pct_change >= 0 ? "+" : ""}${st.pct_change}%`}
                              style={{
                                left: `${(st.x / sec.w) * 100}%`,
                                top: `${(st.y / sec.innerH) * 100}%`,
                                width: `${(st.w / sec.w) * 100}%`,
                                height: `${(st.h / sec.innerH) * 100}%`,
                                background: heatColor(st.pct_change),
                                opacity: matched ? 1 : 0.18,
                                zIndex: isHov ? 5 : 1,
                                boxShadow: isHov ? "inset 0 0 0 2px #f8fafc" : undefined,
                              }}
                            >
                              {renderTileContent(st, st.w, st.h, Boolean(zoomedSector))}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })
              : heavyweightLayout.map((hw) => {
                  const matched = isMatch(hw);
                  const isHov = hovered?.symbol === hw.symbol;
                  return (
                    <button
                      key={hw.symbol}
                      type="button"
                      className="hm-tile"
                      onClick={() => onSelectStock(hw.symbol)}
                      onMouseMove={(e) => handleTileHover(e, hw)}
                      onMouseLeave={() => setHovered(null)}
                      aria-label={`${hw.name} ${hw.pct_change >= 0 ? "+" : ""}${hw.pct_change}%`}
                      style={{
                        left: `${(hw.x / MAP_W) * 100}%`,
                        top: `${(hw.y / MAP_H) * 100}%`,
                        width: `${(hw.w / MAP_W) * 100}%`,
                        height: `${(hw.h / MAP_H) * 100}%`,
                        background: heatColor(hw.pct_change),
                        opacity: matched ? 1 : 0.18,
                        zIndex: isHov ? 5 : 1,
                        boxShadow: isHov ? "inset 0 0 0 2px #f8fafc" : undefined,
                      }}
                    >
                      {renderTileContent(hw, hw.w, hw.h, true)}
                    </button>
                  );
                })}
          </div>
        )}

        {/* Bottom Scale Legend Bar (TradingView style) */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 10,
            marginTop: 9,
          }}
        >
          <div style={{ display: "inline-flex", borderRadius: 4, overflow: "hidden", border: "1px solid rgba(255,255,255,0.08)" }}>
            {SCALE_STOPS.map((st) => (
              <span
                key={st.label}
                className="mono"
                style={{
                  background: st.bg,
                  color: "#f8fafc",
                  fontSize: 9.5,
                  fontWeight: 700,
                  padding: "3px 10px",
                  minWidth: 44,
                  textAlign: "center",
                }}
              >
                {st.label}
              </span>
            ))}
          </div>

          <span style={{ fontSize: 10.5, color: "#94a3b8" }}>
            Click sector header to zoom in · Hover any tile for live details · Click tile to open AI Chart
          </span>
        </div>
      </div>

      {/* Floating Edge-Clamped Hover Card */}
      {hovered && (
        <div
          role="tooltip"
          style={{
            position: "fixed",
            left: Math.min(window.innerWidth - 260, Math.max(12, tooltipPos.x + 16)),
            top: Math.min(window.innerHeight - 148, Math.max(12, tooltipPos.y + 14)),
            width: 244,
            background: "rgba(10, 14, 20, 0.96)",
            backdropFilter: "blur(12px)",
            border: "1px solid rgba(255,255,255,0.16)",
            borderRadius: 10,
            padding: "10px 12px",
            boxShadow: "0 14px 36px rgba(0,0,0,0.65)",
            pointerEvents: "none",
            zIndex: 1300,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 9, marginBottom: 7 }}>
            <TileLogo symbol={hovered.symbol} size={32} />
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 4 }}>
                <strong style={{ fontSize: 13.5, color: "#f8fafc" }}>{hovered.short}</strong>
                <span
                  className="mono"
                  style={{
                    fontSize: 11,
                    fontWeight: 800,
                    padding: "1px 6px",
                    borderRadius: 4,
                    background: heatColor(hovered.pct_change),
                    color: "#fff",
                  }}
                >
                  {hovered.pct_change >= 0 ? "+" : ""}{Number(hovered.pct_change).toFixed(2)}%
                </span>
              </div>
              <div style={{ fontSize: 10, color: "#94a3b8", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                {hovered.name}
              </div>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "4px 10px", fontSize: 10.5, borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: 6 }}>
            <span style={{ color: "#64748b" }}>Live LTP</span>
            <span className="mono" style={{ textAlign: "right", color: "#f8fafc", fontWeight: 700 }}>
              {currSym}{Number(hovered.price).toLocaleString(isUs ? "en-US" : "en-IN", { minimumFractionDigits: 2 })}
            </span>
            <span style={{ color: "#64748b" }}>Sector</span>
            <span style={{ textAlign: "right", color: "#cbd5e1", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              {hovered.sector_name}
            </span>
            <span style={{ color: "#64748b" }}>Sector Share</span>
            <span className="mono" style={{ textAlign: "right", color: "#cbd5e1" }}>
              #{hovered.heavyweight_rank} · {hovered.sector_share}%
            </span>
            <span style={{ color: "#64748b" }}>{isUs ? "US Cap Wt" : "Nifty 50 Wt"}</span>
            <span className="mono" style={{ textAlign: "right", color: "#22d3ee", fontWeight: 700 }}>
              {hovered.nifty_effective_weight}%
            </span>
          </div>
        </div>
      )}

      {/* Separate Sector-by-Sector Mini-Heatmaps (with logos) */}
      <div className="card" style={{ background: "#0b0f14", borderColor: "rgba(255,255,255,0.09)" }}>
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div>
            <div className="card-title" style={{ color: "#f1f5f9", textTransform: "none", fontSize: 13 }}>
              <Flame size={14} className="cyan" />
              Sector-by-Sector Heatmaps ({perSectorLayouts.length} Sectors)
            </div>
            <div style={{ fontSize: 10.5, color: "#94a3b8", marginTop: 2 }}>
              Individual proportional treemaps per sector with constituent brand icons.
            </div>
          </div>
          <div className="hm-seg-group">
            {[
              ["all", isUs ? "All 11" : "All 15"],
              ["core", isUs ? "Core 6" : "Core 8"],
              ["bullish", "Green"],
              ["bearish", "Red"],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`hm-seg-btn ${sectorFilter === id ? "active" : ""}`}
                onClick={() => setSectorFilter(id)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(310px, 1fr))", gap: 10 }}>
          {perSectorLayouts.map((sec, sIdx) => {
            const isPos = sec.weighted_pct_change >= 0;
            return (
              <div
                key={sec.id}
                style={{
                  background: "#06090d",
                  border: "1px solid rgba(255,255,255,0.09)",
                  borderRadius: 8,
                  padding: 8,
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                    {!isUs && <SectorImage sectorId={sec.id} sectorName={sec.name} size={24} radius={6} />}
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                        <strong style={{ fontSize: 12, color: "#f1f5f9", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                          {sIdx + 1}. {sec.name}
                        </strong>
                        {sec.is_core_sector && (
                          <span className="badge badge-muted" style={{ fontSize: 8, padding: "1px 4px" }}>CORE</span>
                        )}
                      </div>
                      <div style={{ fontSize: 9.5, color: "#94a3b8" }}>
                        Wt <strong>{sec.nifty50_weight}%</strong> · EW {sec.equal_weight}%
                      </div>
                    </div>
                  </div>
                  <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 12.5, fontWeight: 800, flexShrink: 0 }}>
                    {isPos ? "+" : ""}{sec.weighted_pct_change.toFixed(2)}%
                  </span>
                </div>

                <div
                  style={{
                    position: "relative",
                    width: "100%",
                    height: SEC_H,
                    background: "#000",
                    borderRadius: 6,
                    overflow: "hidden",
                    border: "1px solid rgba(255,255,255,0.06)",
                  }}
                >
                  {sec.tiles.map((st) => {
                    const matched = isMatch(st);
                    return (
                      <button
                        key={st.symbol}
                        type="button"
                        className="hm-tile"
                        onClick={() => onSelectStock(st.symbol)}
                        onMouseMove={(e) =>
                          handleTileHover(e, {
                            ...st,
                            sector_name: sec.name,
                            sector_weight: sec.nifty50_weight,
                          })
                        }
                        onMouseLeave={() => setHovered(null)}
                        style={{
                          left: `${(st.x / SEC_W) * 100}%`,
                          top: `${(st.y / SEC_H) * 100}%`,
                          width: `${(st.w / SEC_W) * 100}%`,
                          height: `${(st.h / SEC_H) * 100}%`,
                          background: heatColor(st.pct_change),
                          opacity: matched ? 1 : 0.18,
                        }}
                      >
                        {renderTileContent(st, st.w, st.h, false)}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Index Impact Attribution & Scatter Matrix */}
      <div className="two-col-responsive">
        <div className="card" style={{ background: "#0b0f14", borderColor: "rgba(255,255,255,0.09)" }}>
          <div className="card-header">
            <div className="card-title">
              <TrendingUp size={14} className="cyan" /> {idxLabel} Impact Attribution (Weight × Move)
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
                  <div style={{ background: "#141a22", height: 9, borderRadius: 4, overflow: "hidden" }}>
                    <div
                      style={{
                        width: `${widthPct}%`,
                        height: "100%",
                        background: isPos ? "#12854d" : "#b41f2a",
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

        <div className="card" style={{ background: "#0b0f14", borderColor: "rgba(255,255,255,0.09)" }}>
          <div className="card-header">
            <div className="card-title">{isUs ? "1D Move (%) vs % Off 52W High Scatter" : "Momentum (%) vs Intraday Volatility (%) Scatter"}</div>
          </div>
          <svg viewBox={`0 0 ${svgW} ${svgH}`} style={{ width: "100%", height: 270, background: "#06090d", borderRadius: 8, border: "1px solid rgba(255,255,255,0.08)" }}>
            {(() => {
              const zeroX = ((0 - minX) / (maxX - minX)) * (svgW - 64) + 32;
              return <line x1={zeroX} y1={14} x2={zeroX} y2={svgH - 24} stroke="#2a3441" strokeDasharray="3 3" />;
            })()}
            {(() => {
              const y2 = svgH - 24 - (2.0 / maxY) * (svgH - 42);
              return (
                <>
                  <line x1={32} y1={y2} x2={svgW - 18} y2={y2} stroke="rgba(34,211,238,0.35)" strokeDasharray="4 3" />
                  <text x={36} y={y2 - 4} fill="#22d3ee" fontSize="9">{isUs ? "2% Near 52W High" : "2% Volatility Sweet Spot"}</text>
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

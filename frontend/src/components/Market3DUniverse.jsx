import React, { useEffect, useMemo, useRef, useState } from "react";
import { Box, Maximize2, Pause, Play, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";

function project3D(x, y, z, yaw, pitch, zoom, cx, cy) {
  const cosY = Math.cos(yaw);
  const sinY = Math.sin(yaw);
  const cosP = Math.cos(pitch);
  const sinP = Math.sin(pitch);

  // Rotate around Y
  const x1 = x * cosY - z * sinY;
  const z1 = x * sinY + z * cosY;
  // Rotate around X
  const y2 = y * cosP - z1 * sinP;
  const z2 = y * sinP + z1 * cosP;

  const fov = 560 * zoom;
  const dist = 480 + z2;
  const scale = dist > 40 ? fov / dist : 0.05;
  return {
    sx: cx + x1 * scale,
    sy: cy + y2 * scale,
    scale,
    depth: z2,
  };
}

const SECTOR_SHORT_MAP = {
  "consumer discretionary": "CONS DISC",
  "consumer disc.": "CONS DISC",
  "consumer disc": "CONS DISC",
  "consumer staples": "CONS STPL",
  "consumer goods": "FMCG",
  "real estate": "REAL EST",
  "communication services": "COMM",
  "communication": "COMM",
  "information technology": "IT",
  "technology": "TECH",
  "financial services": "FIN",
  "financials": "FIN",
  "healthcare": "HEALTH",
  "health care": "HEALTH",
  "industrials": "IND",
  "materials": "MATL",
  "utilities": "UTIL",
  "energy": "ENERGY",
  "oil & gas": "OIL & GAS",
  "metals & mining": "METALS",
  "automobile": "AUTO",
  "telecom": "TELECOM",
  "capital goods": "CAP GDS",
  "construction": "CONSTR",
  "power": "POWER",
};

function shortSectorLabel(name = "") {
  const key = String(name || "").trim().toLowerCase();
  if (SECTOR_SHORT_MAP[key]) return SECTOR_SHORT_MAP[key];
  const words = key.replace(/[^a-z0-9& ]/g, "").split(/\s+/).filter(Boolean);
  if (words.length >= 2) {
    return `${words[0].slice(0, 4)} ${words[1].slice(0, 4)}`.toUpperCase();
  }
  return (words[0] || "SEC").slice(0, 9).toUpperCase();
}

export default function Market3DUniverse({
  sectors = [],
  heavyweights = [],
  region = "IN",
  coreSymbol,
  coreLabel,
  niftyPrice = 0,
  niftyPct = 0,
  onSelectStock,
  onSelectSector,
}) {
  const isUs = region === "US";
  const resolvedCoreSym = coreSymbol || (isUs ? "^GSPC" : "^NSEI");
  const resolvedCoreLabel = coreLabel || (isUs ? "S&P 500" : "NIFTY 50");
  const canvasRef = useRef(null);
  const [mode, setMode] = useState("galaxy"); // "galaxy" | "cube"
  const [reducedMotion, setReducedMotion] = useState(() => {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    }
    return false;
  });
  const [autoRotate, setAutoRotate] = useState(() => !reducedMotion);
  const [zoom, setZoom] = useState(1.0);
  const [hovered, setHovered] = useState(null);
  const rotRef = useRef({ yaw: 0.45, pitch: 0.28 });
  const dragRef = useRef({ active: false, x: 0, y: 0 });
  const projectedRef = useRef([]);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (ev) => {
      setReducedMotion(ev.matches);
      if (ev.matches) setAutoRotate(false);
    };
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);

  const galaxyNodes = useMemo(() => {
    const n = Math.max(sectors.length, 1);
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));
    return sectors.map((sec, idx) => {
      const y = 1 - (idx / Math.max(n - 1, 1)) * 2;
      const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = goldenAngle * idx;
      const r = 175;
      return {
        id: sec.id,
        label: sec.name,
        short: shortSectorLabel(sec.name),
        pct: Number(sec.weighted_pct_change ?? sec.avg_pct_change ?? 0),
        weight: Number(sec.nifty50_weight ?? sec.weight_pct ?? 3),
        topMover: sec.top_mover,
        x: Math.cos(theta) * radiusAtY * r,
        y: y * r * 0.78,
        z: Math.sin(theta) * radiusAtY * r,
        kind: "sector",
        raw: sec,
      };
    });
  }, [sectors]);

  const cubeNodes = useMemo(() => {
    return (heavyweights || []).slice(0, 24).map((hw, idx) => {
      const pct = Number(hw.pct_change || 0);
      const wt = Number(hw.nifty_effective_weight ?? hw.nifty_weight ?? 1.5);
      const share = Number(hw.sector_share || 15);
      // Map onto [-140, +140] 3D space
      const x = Math.max(-140, Math.min(140, pct * 42));
      const y = Math.max(-130, Math.min(130, 110 - wt * 28));
      const z = Math.max(-130, Math.min(130, (share - 30) * 2.5 + ((idx % 5) - 2) * 14));
      return {
        id: hw.symbol,
        label: hw.short || hw.symbol,
        short: (hw.short || hw.symbol).replace(".NS", ""),
        pct,
        weight: wt,
        price: hw.price,
        x,
        y,
        z,
        kind: "stock",
        raw: hw,
      };
    });
  }, [heavyweights]);

  useEffect(() => {
    let rafId;
    const render = () => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        if (canvas.width !== Math.round(rect.width * dpr) || canvas.height !== Math.round(rect.height * dpr)) {
          canvas.width = Math.round(rect.width * dpr);
          canvas.height = Math.round(rect.height * dpr);
        }
      }
      const ctx = canvas.getContext("2d");
      const w = canvas.width / dpr;
      const h = canvas.height / dpr;
      ctx.save();
      ctx.scale(dpr, dpr);

      if (!reducedMotion && autoRotate && !dragRef.current.active) {
        rotRef.current.yaw += 0.0045;
      }

      const { yaw, pitch } = rotRef.current;
      const cx = w / 2;
      const cy = h / 2;

      // Deep space gradient background
      const bg = ctx.createRadialGradient(cx, cy, 10, cx, cy, Math.max(w, h) * 0.7);
      bg.addColorStop(0, "#0b192f");
      bg.addColorStop(0.55, "#060d18");
      bg.addColorStop(1, "#030712");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);

      // Subtle 3D grid / orbital rings
      ctx.strokeStyle = "rgba(34, 211, 238, 0.08)";
      ctx.lineWidth = 1;
      if (mode === "galaxy") {
        for (const ringR of [110, 175]) {
          ctx.beginPath();
          for (let a = 0; a <= Math.PI * 2 + 0.05; a += 0.12) {
            const p = project3D(Math.cos(a) * ringR, 0, Math.sin(a) * ringR, yaw, pitch, zoom, cx, cy);
            if (a === 0) ctx.moveTo(p.sx, p.sy);
            else ctx.lineTo(p.sx, p.sy);
          }
          ctx.stroke();
        }
      } else {
        // 3D bounding cube wireframe
        const s = 145;
        const corners = [
          [-s, -s, -s], [s, -s, -s], [s, s, -s], [-s, s, -s],
          [-s, -s, s], [s, -s, s], [s, s, s], [-s, s, s],
        ].map(([x, y, z]) => project3D(x, y, z, yaw, pitch, zoom, cx, cy));
        const edges = [
          [0, 1], [1, 2], [2, 3], [3, 0],
          [4, 5], [5, 6], [6, 7], [7, 4],
          [0, 4], [1, 5], [2, 6], [3, 7],
        ];
        ctx.strokeStyle = "rgba(56, 189, 248, 0.18)";
        edges.forEach(([a, b]) => {
          ctx.beginPath();
          ctx.moveTo(corners[a].sx, corners[a].sy);
          ctx.lineTo(corners[b].sx, corners[b].sy);
          ctx.stroke();
        });
      }

      const nodes = mode === "galaxy" ? galaxyNodes : cubeNodes;
      const coreProj = project3D(0, 0, 0, yaw, pitch, zoom, cx, cy);

      const projected = nodes.map((nd) => {
        const p = project3D(nd.x, nd.y, nd.z, yaw, pitch, zoom, cx, cy);
        const baseR = mode === "galaxy" ? 9 + Math.sqrt(nd.weight) * 3.1 : 7 + Math.sqrt(nd.weight) * 3.2;
        return { ...nd, ...p, r: baseR * p.scale };
      });

      if (mode === "galaxy") {
        projected.push({
          id: resolvedCoreSym,
          label: `${resolvedCoreLabel} CORE`,
          short: resolvedCoreLabel,
          pct: niftyPct,
          weight: 100,
          price: niftyPrice,
          ...coreProj,
          r: 24 * coreProj.scale,
          kind: "core",
        });
      }

      // Painter's algorithm sort (far to near)
      projected.sort((a, b) => b.depth - a.depth);
      projectedRef.current = projected;

      // Draw beams from core in galaxy mode
      if (mode === "galaxy") {
        projected.forEach((nd) => {
          if (nd.kind === "core") return;
          ctx.beginPath();
          ctx.moveTo(coreProj.sx, coreProj.sy);
          ctx.lineTo(nd.sx, nd.sy);
          ctx.strokeStyle = nd.pct >= 0 ? "rgba(16, 185, 129, 0.16)" : "rgba(239, 68, 68, 0.16)";
          ctx.lineWidth = Math.max(0.7, nd.scale * 1.1);
          ctx.stroke();
        });
      }

      // Draw 3D spheres
      projected.forEach((nd) => {
        const isPos = nd.pct >= 0;
        const isCore = nd.kind === "core";
        const isHov = hovered?.id === nd.id;

        const cMain = isCore ? "#22d3ee" : isPos ? "#10b981" : "#ef4444";
        const cDark = isCore ? "#0369a1" : isPos ? "#064e3b" : "#7f1d1d";

        // Glow halo
        const glow = ctx.createRadialGradient(nd.sx, nd.sy, nd.r * 0.2, nd.sx, nd.sy, nd.r * (isHov ? 2.6 : 1.9));
        glow.addColorStop(0, isCore ? "rgba(34,211,238,0.45)" : isPos ? "rgba(16,185,129,0.32)" : "rgba(239,68,68,0.32)");
        glow.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(nd.sx, nd.sy, nd.r * (isHov ? 2.6 : 1.9), 0, Math.PI * 2);
        ctx.fill();

        // 3D shaded sphere
        const grad = ctx.createRadialGradient(
          nd.sx - nd.r * 0.35,
          nd.sy - nd.r * 0.35,
          nd.r * 0.1,
          nd.sx,
          nd.sy,
          nd.r
        );
        grad.addColorStop(0, "#ffffff");
        grad.addColorStop(0.28, cMain);
        grad.addColorStop(1, cDark);
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(nd.sx, nd.sy, Math.max(3, nd.r), 0, Math.PI * 2);
        ctx.fill();

        if (isHov) {
          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 1.8;
          ctx.stroke();
        }

        // Crisp label with dark translucent backing pill (drawn in depth order so foreground beats background)
        const alpha = Math.max(0.45, Math.min(1, 0.96 - nd.depth / 460));
        const fontPx = Math.max(9, Math.round(9.5 * nd.scale + 1));
        const labelTxt = `${nd.short} ${isPos ? "+" : ""}${nd.pct.toFixed(2)}%`;
        ctx.font = `${isCore || isHov ? "700" : "600"} ${fontPx}px Inter, sans-serif`;
        ctx.textAlign = "center";
        const tw = ctx.measureText(labelTxt).width;
        const padX = 5;
        const pillH = fontPx + 5;
        const pillY = nd.sy + nd.r + 3;
        ctx.fillStyle = `rgba(6, 13, 24, ${Math.min(0.88, alpha * 0.9)})`;
        ctx.beginPath();
        ctx.roundRect(nd.sx - tw / 2 - padX, pillY, tw + padX * 2, pillH, 4);
        ctx.fill();
        ctx.fillStyle = `rgba(241, 245, 249, ${alpha})`;
        ctx.fillText(labelTxt, nd.sx, pillY + fontPx + 0.5);
      });

      ctx.restore();
      if (!reducedMotion && autoRotate) {
        rafId = requestAnimationFrame(render);
      }
    };
    rafId = requestAnimationFrame(render);
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, [mode, autoRotate, reducedMotion, zoom, galaxyNodes, cubeNodes, niftyPrice, niftyPct, hovered, resolvedCoreSym, resolvedCoreLabel]);

  const pickNode = (clientX, clientY) => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    // Pick nearest from front-to-back
    const list = [...projectedRef.current].reverse();
    for (const nd of list) {
      const dx = x - nd.sx;
      const dy = y - nd.sy;
      if (dx * dx + dy * dy <= Math.max(14, nd.r + 6) ** 2) {
        return nd;
      }
    }
    return null;
  };

  return (
    <div className="card" style={{ padding: 12 }}>
      <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
        <div className="card-title">
          <Box size={15} className="cyan" />
          {isUs
            ? "3D US Market Universe — S&P 500 Sector Galaxy & Alpha Cube"
            : "3D Market Universe — Interactive Sector Galaxy & Heavyweight Alpha Cube"}
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <button
            className={`btn btn-sm ${mode === "galaxy" ? "btn-primary" : ""}`}
            onClick={() => setMode("galaxy")}
            aria-pressed={mode === "galaxy"}
          >
            3D Sector Galaxy
          </button>
          <button
            className={`btn btn-sm ${mode === "cube" ? "btn-primary" : ""}`}
            onClick={() => setMode("cube")}
            aria-pressed={mode === "cube"}
          >
            3D Alpha Cube
          </button>
          <button
            className={`btn btn-sm ${reducedMotion ? "btn-primary" : ""}`}
            onClick={() => {
              const next = !reducedMotion;
              setReducedMotion(next);
              if (next) setAutoRotate(false);
            }}
            aria-pressed={reducedMotion}
            aria-label="Toggle reduced motion for 3D scene"
            title="Toggle Reduced Motion"
          >
            {reducedMotion ? "Motion Off" : "Reduce Motion"}
          </button>
          <button
            className="btn btn-sm"
            onClick={() => {
              if (reducedMotion) setReducedMotion(false);
              setAutoRotate((v) => !v);
            }}
            aria-pressed={autoRotate && !reducedMotion}
            aria-label={autoRotate && !reducedMotion ? "Pause 3D orbit" : "Start 3D orbit"}
            title="Toggle Auto-Orbit"
          >
            {autoRotate && !reducedMotion ? <Pause size={12} /> : <Play size={12} />} {autoRotate && !reducedMotion ? "Pause" : "Orbit"}
          </button>
          <button className="btn btn-sm" onClick={() => setZoom((z) => Math.min(1.8, +(z + 0.15).toFixed(2)))} aria-label="Zoom in 3D view" title="Zoom In">
            <ZoomIn size={12} />
          </button>
          <button className="btn btn-sm" onClick={() => setZoom((z) => Math.max(0.55, +(z - 0.15).toFixed(2)))} aria-label="Zoom out 3D view" title="Zoom Out">
            <ZoomOut size={12} />
          </button>
          <button
            className="btn btn-sm"
            onClick={() => {
              rotRef.current = { yaw: 0.45, pitch: 0.28 };
              setZoom(1.0);
            }}
            aria-label="Reset 3D camera"
            title="Reset 3D Camera"
          >
            <RotateCcw size={12} />
          </button>
        </div>
      </div>

      <div style={{ position: "relative", borderRadius: 10, overflow: "hidden", border: "1px solid var(--border)" }}>
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={mode === "galaxy" ? `Interactive 3D Sector Galaxy across ${sectors.length} ${isUs ? "US GICS" : "NSE"} sectors` : `Interactive 3D Heavyweight Alpha Cube across ${cubeNodes.length} ${isUs ? "US" : "NSE"} stocks`}
          style={{ width: "100%", height: 420, display: "block", cursor: dragRef.current.active ? "grabbing" : "grab", touchAction: "none" }}
          onPointerDown={(e) => {
            dragRef.current = { active: true, x: e.clientX, y: e.clientY };
          }}
          onPointerMove={(e) => {
            if (dragRef.current.active) {
              const dx = e.clientX - dragRef.current.x;
              const dy = e.clientY - dragRef.current.y;
              dragRef.current.x = e.clientX;
              dragRef.current.y = e.clientY;
              rotRef.current.yaw += dx * 0.008;
              rotRef.current.pitch = Math.max(-1.2, Math.min(1.2, rotRef.current.pitch + dy * 0.008));
            } else {
              const hit = pickNode(e.clientX, e.clientY);
              setHovered(hit);
            }
          }}
          onPointerUp={(e) => {
            const wasClick = dragRef.current.active;
            dragRef.current.active = false;
            if (wasClick) {
              const hit = pickNode(e.clientX, e.clientY);
              if (hit) {
                if (hit.kind === "stock" && onSelectStock) onSelectStock(hit.id);
                else if (hit.kind === "core" && onSelectStock) onSelectStock(resolvedCoreSym);
                else if (hit.kind === "sector" && hit.topMover?.symbol && onSelectStock) {
                  onSelectStock(hit.topMover.symbol);
                }
              }
            }
          }}
          onPointerLeave={() => {
            dragRef.current.active = false;
          }}
          onWheel={(e) => {
            e.preventDefault();
            setZoom((z) => Math.max(0.55, Math.min(1.8, +(z - e.deltaY * 0.0008).toFixed(2))));
          }}
        />

        {/* 3D HUD Overlay */}
        <div
          style={{
            position: "absolute",
            bottom: 10,
            left: 12,
            right: 12,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            pointerEvents: "none",
            gap: 8,
            flexWrap: "wrap",
          }}
        >
          <div
            style={{
              background: "rgba(6, 13, 24, 0.85)",
              border: "1px solid rgba(34, 211, 238, 0.25)",
              borderRadius: 8,
              padding: "6px 10px",
              fontSize: 11,
              color: "var(--text-secondary)",
            }}
          >
            {hovered ? (
              <span>
                <strong style={{ color: "var(--cyan)" }}>{hovered.label}</strong> ·{" "}
                <span className={hovered.pct >= 0 ? "pos" : "neg"}>
                  {hovered.pct >= 0 ? "+" : ""}{hovered.pct.toFixed(2)}%
                </span>{" "}
                · Weight {hovered.weight}% {hovered.topMover ? `· Leader: ${hovered.topMover.symbol}` : ""} ·{" "}
                <span style={{ color: "var(--text-muted)" }}>Click to open Chart</span>
              </span>
            ) : (
              <span>
                <Maximize2 size={10} style={{ display: "inline", marginRight: 5 }} />
                Drag to rotate 3D · Scroll to zoom · Click any sphere to jump to live chart
              </span>
            )}
          </div>
          <div
            style={{
              background: "rgba(6, 13, 24, 0.85)",
              border: "1px solid var(--border)",
              borderRadius: 8,
              padding: "5px 9px",
              fontSize: 10,
              color: "var(--text-muted)",
            }}
          >
            Zoom {Math.round(zoom * 100)}% · {mode === "galaxy" ? `${sectors.length} Sectors` : `${cubeNodes.length} Heavyweights`}
          </div>
        </div>
      </div>
    </div>
  );
}

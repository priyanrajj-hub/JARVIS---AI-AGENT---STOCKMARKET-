import React from "react";
import { Globe, Radio, RefreshCw } from "lucide-react";
import Sparkline from "./Sparkline";
import SymbolLogo from "./SymbolLogo";

const US_MEGA_CAPS = ["NVDA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "AMD"];

export default function LiveHomePulse({
  benchmarks = [],
  usIndices = [],
  usMarket,
  goldLive,
  silverLive,
  fearGreed,
  breadth,
  activeSymbol,
  onSelectSymbol,
  onRefresh,
  onOpenUsScreener,
}) {
  const nifty = benchmarks.find((b) => b.symbol === "^NSEI");
  const sensex = benchmarks.find((b) => b.symbol === "^BSESN");
  const banknifty = benchmarks.find((b) => b.symbol === "^NSEBANK");

  const indexCards = [
    nifty && { ...nifty, accent: "#22d3ee", subtitle: "NSE 50 · ~2,850+ cos" },
    sensex && { ...sensex, accent: "#3b82f6", subtitle: "BSE 30 · ~5,400+ cos" },
    banknifty && { ...banknifty, accent: "#a78bfa", subtitle: "NSE Bank · 12 cos" },
  ].filter(Boolean);

  // Reserve exact vertical height before overview arrives to keep CLS near 0.
  if (indexCards.length === 0 && !goldLive && !silverLive) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }} aria-hidden="true">
        <div className="pulse-grid-5">
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="card skeleton-box" style={{ height: 74, opacity: 0.38 }} />
          ))}
        </div>
        <div className="card skeleton-box" style={{ height: 36, opacity: 0.3 }} />
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {/* Row 1: Symmetrical 5-Card Benchmark & Bullion Strip */}
      <div className="pulse-grid-5">
        {indexCards.map((idx) => {
          const isPos = idx.pct_change >= 0;
          const isActive = activeSymbol === idx.symbol;
          return (
            <button
              key={idx.symbol}
              type="button"
              className="card home-pulse-card"
              onClick={() => onSelectSymbol(idx.symbol)}
              style={{
                padding: "9px 11px",
                textAlign: "left",
                cursor: "pointer",
                borderColor: isActive ? idx.accent : "var(--border)",
                background: isActive ? "var(--bg-elevated)" : "var(--bg-panel)",
                display: "flex",
                flexDirection: "column",
                gap: 4,
              }}
              title={`Open ${idx.short} live chart & AI forecast`}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 7, minWidth: 0 }}>
                  <SymbolLogo symbol={idx.symbol} size={28} radius={7} />
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                      <span style={{ fontWeight: 700, fontSize: 12, color: "var(--text-primary)", whiteSpace: "nowrap" }}>{idx.short}</span>
                      <Radio size={9} className="cyan" />
                    </div>
                    <div style={{ fontSize: 9.5, color: "var(--text-muted)", whiteSpace: "nowrap" }}>{idx.subtitle}</div>
                  </div>
                </div>
                <Sparkline data={idx.sparkline} positive={isPos} width={44} height={18} />
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 6 }}>
                <span className="mono" style={{ fontSize: 15, fontWeight: 800, color: "var(--text-primary)" }}>
                  {idx.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                </span>
                <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                  {isPos ? "+" : ""}{idx.pct_change.toFixed(2)}%
                </span>
              </div>
            </button>
          );
        })}

        {goldLive && (
          <button
            type="button"
            className="card home-pulse-card"
            onClick={() => onSelectSymbol("GC=F")}
            style={{
              padding: "9px 11px",
              textAlign: "left",
              cursor: "pointer",
              borderColor: activeSymbol === "GC=F" || activeSymbol === "GOLDBEES.NS" ? "#fbbf24" : "rgba(245,158,11,0.28)",
              background: "linear-gradient(135deg, rgba(245,158,11,0.07), var(--bg-panel))",
              display: "flex",
              flexDirection: "column",
              gap: 4,
            }}
            title="Intl spot x USD/INR; excludes import duty, GST & local premiums"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 7, minWidth: 0 }}>
                <img src="/images/gold-bullion.webp" alt="24K Gold" width={28} height={28} style={{ borderRadius: 7, objectFit: "cover", border: "1px solid rgba(251,191,36,0.4)" }} />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 700, fontSize: 12, color: "#fbbf24", whiteSpace: "nowrap" }}>GOLD / g</div>
                  <div style={{ fontSize: 10, color: "var(--text-muted)", whiteSpace: "nowrap" }}>24K · 22K ₹{goldLive.inr_22k_1g.toLocaleString("en-IN")}</div>
                </div>
              </div>
              <Sparkline data={goldLive.sparkline} positive={goldLive.pct_change >= 0} width={44} height={18} />
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 6 }}>
              <span className="mono" style={{ fontSize: 15, fontWeight: 800, color: "#fde68a" }}>
                ₹{goldLive.inr_24k_1g.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </span>
              <span className={`mono ${goldLive.pct_change >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                {goldLive.pct_change >= 0 ? "+" : ""}{goldLive.pct_change.toFixed(2)}%
              </span>
            </div>
          </button>
        )}

        {silverLive && (
          <button
            type="button"
            className="card home-pulse-card"
            onClick={() => onSelectSymbol("SI=F")}
            style={{
              padding: "9px 11px",
              textAlign: "left",
              cursor: "pointer",
              borderColor: activeSymbol === "SI=F" || activeSymbol === "SILVERBEES.NS" ? "#cbd5e1" : "rgba(148,163,184,0.24)",
              background: "linear-gradient(135deg, rgba(148,163,184,0.06), var(--bg-panel))",
              display: "flex",
              flexDirection: "column",
              gap: 4,
            }}
            title="Intl spot x USD/INR; excludes import duty, GST & local premiums"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 7, minWidth: 0 }}>
                <img src="/images/silver-bullion.webp" alt="Silver" width={28} height={28} style={{ borderRadius: 7, objectFit: "cover", border: "1px solid rgba(203,213,225,0.4)" }} />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 700, fontSize: 12, color: "#e2e8f0", whiteSpace: "nowrap" }}>SILVER / g</div>
                  <div style={{ fontSize: 10, color: "var(--text-muted)", whiteSpace: "nowrap" }}>1kg ₹{silverLive.inr_1kg.toLocaleString("en-IN", { maximumFractionDigits: 0 })}</div>
                </div>
              </div>
              <Sparkline data={silverLive.sparkline} positive={silverLive.pct_change >= 0} width={44} height={18} />
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 6 }}>
              <span className="mono" style={{ fontSize: 15, fontWeight: 800, color: "#f8fafc" }}>
                ₹{silverLive.inr_1g.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </span>
              <span className={`mono ${silverLive.pct_change >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                {silverLive.pct_change >= 0 ? "+" : ""}{silverLive.pct_change.toFixed(2)}%
              </span>
            </div>
          </button>
        )}
      </div>

      {/* Row 2: Single-Line Global & US Mega-Cap Ribbon */}
      {(usIndices.length > 0 || fearGreed) && (
        <div className="card compact-ticker-strip" style={{ minHeight: 36 }}>
          <span style={{ fontSize: 10, fontWeight: 800, color: "var(--cyan)", display: "inline-flex", alignItems: "center", gap: 4, flexShrink: 0 }}>
            <Globe size={12} /> US
          </span>
          {usMarket && (
            <span className={`badge ${usMarket.is_open ? "badge-green" : "badge-muted"}`} style={{ fontSize: 9, flexShrink: 0 }}>
              {usMarket.is_open ? "OPEN" : "CLOSED"}
            </span>
          )}
          {usIndices.map((u) => {
            const isPos = u.pct_change >= 0;
            const countHint =
              u.symbol === "^GSPC"
                ? "500 companies (503 stock lines)"
                : u.symbol === "^IXIC"
                ? "~3,350+ listed companies"
                : u.symbol === "^DJI"
                ? "30 blue-chip companies"
                : "";
            return (
              <button
                key={u.symbol}
                type="button"
                className={`chip ${activeSymbol === u.symbol ? "active" : ""}`}
                onClick={() => onSelectSymbol(u.symbol)}
                title={countHint ? `${u.short} — ${countHint}` : u.short}
                style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "2px 7px", fontSize: 10.5, flexShrink: 0 }}
              >
                <SymbolLogo symbol={u.symbol} size={16} radius={4} />
                <strong style={{ color: "var(--text-primary)" }}>{u.short}</strong>
                <span className="mono">{u.price.toLocaleString("en-US")}</span>
                <span className={`mono ${isPos ? "pos" : "neg"}`}>{isPos ? "+" : ""}{u.pct_change.toFixed(2)}%</span>
              </button>
            );
          })}

          {fearGreed && (
            <span className={`badge ${fearGreed.value >= 55 ? "badge-green" : fearGreed.value <= 30 ? "badge-red" : "badge-amber"}`} style={{ fontSize: 9.5, flexShrink: 0 }}>
              F&amp;G {fearGreed.value}
            </span>
          )}

          {breadth && breadth.advances + breadth.declines > 0 && (
            <span className="mono" style={{ fontSize: 10, color: "var(--text-muted)", flexShrink: 0, display: "inline-flex", gap: 4 }}>
              <span className="pos">{breadth.advances}↑</span>
              <span className="neg">{breadth.declines}↓</span>
            </span>
          )}

          <span style={{ width: 1, height: 14, background: "var(--border-accent)", flexShrink: 0, margin: "0 2px" }} />

          {US_MEGA_CAPS.map((sym) => (
            <button
              key={sym}
              type="button"
              className={`chip ${activeSymbol === sym ? "active" : ""}`}
              onClick={() => onSelectSymbol(sym)}
              style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "2px 6px", fontSize: 10, flexShrink: 0 }}
            >
              <SymbolLogo symbol={sym} size={12} radius={3} />
              {sym}
            </button>
          ))}

          <div style={{ marginLeft: "auto", display: "inline-flex", alignItems: "center", gap: 5, flexShrink: 0 }}>
            {onOpenUsScreener && (
              <button type="button" className="btn btn-sm" style={{ fontSize: 10, padding: "2px 8px" }} onClick={onOpenUsScreener}>
                All US →
              </button>
            )}
            <button type="button" className="btn btn-sm" style={{ padding: "2px 6px" }} onClick={onRefresh} aria-label="Refresh global quotes" title="Refresh quotes">
              <RefreshCw size={11} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

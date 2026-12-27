import React from "react";
import { RefreshCw, Radio, Globe } from "lucide-react";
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
    nifty && { ...nifty, accent: "#06b6d4", subtitle: "NSE Benchmark (50 Stocks)" },
    sensex && { ...sensex, accent: "#3b82f6", subtitle: "BSE Benchmark (30 Stocks)" },
    banknifty && { ...banknifty, accent: "#8b5cf6", subtitle: "NSE Banking Heavyweights" },
  ].filter(Boolean);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, minHeight: 168 }}>
      {/* Row 1: India Benchmarks + Gold Per Gram + Silver Per Gram */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(205px, 1fr))", gap: 10 }}>
        {indexCards.map((idx) => {
          const isPos = idx.pct_change >= 0;
          const isActive = activeSymbol === idx.symbol;
          return (
            <div
              key={idx.symbol}
              className="card home-pulse-card"
              onClick={() => onSelectSymbol(idx.symbol)}
              style={{
                padding: "10px 12px",
                cursor: "pointer",
                borderColor: isActive ? idx.accent : "var(--border)",
                background: isActive ? "var(--bg-elevated)" : "var(--bg-panel)",
                display: "flex",
                flexDirection: "column",
                gap: 5,
              }}
              title={`Click to open ${idx.short} live chart & AI prediction`}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <SymbolLogo symbol={idx.symbol} size={26} radius={7} />
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                      <span style={{ fontWeight: 800, fontSize: 13 }}>{idx.short}</span>
                      <span className="badge badge-cyan" style={{ fontSize: 8.5, padding: "1px 5px" }}>
                        <Radio size={8} /> LIVE
                      </span>
                    </div>
                    <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{idx.subtitle}</div>
                  </div>
                </div>
                <Sparkline data={idx.sparkline} positive={isPos} width={56} height={22} />
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 4 }}>
                <span className="mono" style={{ fontSize: 17, fontWeight: 800 }}>
                  {idx.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                </span>
                <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11.5, fontWeight: 700 }}>
                  {isPos ? "+" : ""}{idx.pct_change.toFixed(2)}%
                </span>
              </div>

              {idx.day_high > idx.day_low && (
                <div className="range-bar" title={`Day Range Position: ${idx.day_low} - ${idx.day_high}`}>
                  <div
                    className="range-fill"
                    style={{
                      width: `${Math.max(4, Math.min(100, ((idx.price - idx.day_low) / (idx.day_high - idx.day_low)) * 100))}%`,
                      background: isPos ? "linear-gradient(90deg, #06b6d4, #10b981)" : "linear-gradient(90deg, #f59e0b, #ef4444)",
                    }}
                  />
                </div>
              )}

              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-muted)" }}>
                <span className="mono">L: {idx.day_low} · H: {idx.day_high}</span>
                <span>{idx.last_trade_ist?.slice(11, 16) || "IST"}</span>
              </div>
            </div>
          );
        })}

        {/* Gold Live Rate Per Gram */}
        {goldLive && (
          <div
            className="card"
            onClick={() => onSelectSymbol("GC=F")}
            style={{
              padding: "10px 12px",
              cursor: "pointer",
              borderColor: activeSymbol === "GC=F" || activeSymbol === "GOLDBEES.NS" ? "#f59e0b" : "rgba(245, 158, 11, 0.35)",
              background: "linear-gradient(135deg, rgba(245,158,11,0.09), var(--bg-panel))",
              display: "flex",
              flexDirection: "column",
              gap: 5,
            }}
            title="Click to open Live Gold Futures (GC=F) chart"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <img
                  src="/images/gold-bullion.webp"
                  alt="24K Gold"
                  width={28}
                  height={28}
                  style={{ borderRadius: 7, objectFit: "cover", border: "1px solid rgba(251, 191, 36, 0.45)" }}
                />
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                    <span style={{ fontWeight: 800, fontSize: 13, color: "#fbbf24", whiteSpace: "nowrap" }}>GOLD / GRAM</span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onRefresh?.();
                      }}
                      style={{ background: "transparent", border: "none", color: "var(--text-muted)", cursor: "pointer", padding: 0, display: "inline-flex" }}
                      aria-label="Sync live market data"
                      title="Sync Live Gold, Silver, Nifty, Sensex & US"
                    >
                      <RefreshCw size={10} />
                    </button>
                  </div>
                  <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                    ${goldLive.usd_per_oz.toLocaleString("en-US")}/oz · FX ₹{goldLive.usdinr}
                  </div>
                </div>
              </div>
              <Sparkline data={goldLive.sparkline} positive={goldLive.pct_change >= 0} width={56} height={22} />
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <span className="mono" style={{ fontSize: 17, fontWeight: 800, color: "#fde68a" }}>
                ₹{goldLive.inr_24k_1g.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                <span style={{ fontSize: 10, fontWeight: 600, color: "var(--text-secondary)" }}> /g 24K</span>
              </span>
              <span className={`mono ${goldLive.pct_change >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11.5, fontWeight: 700 }}>
                {goldLive.pct_change >= 0 ? "+" : ""}{goldLive.pct_change.toFixed(2)}%
              </span>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-secondary)" }}>
              <span className="mono">22K: ₹{goldLive.inr_22k_1g.toLocaleString("en-IN")}/g</span>
              {goldLive.goldbees_price && (
                <span
                  className="mono"
                  style={{ color: "var(--cyan)", textDecoration: "underline" }}
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectSymbol("GOLDBEES.NS");
                  }}
                >
                  GOLDBEES ₹{goldLive.goldbees_price}
                </span>
              )}
            </div>
            <div style={{ fontSize: 9.5, color: "var(--text-muted)", lineHeight: 1.3 }}>
              Intl spot × USD/INR; excludes import duty, GST &amp; local premiums.
            </div>
          </div>
        )}

        {/* Silver Live Rate Per Gram */}
        {silverLive && (
          <div
            className="card"
            onClick={() => onSelectSymbol("SI=F")}
            style={{
              padding: "10px 12px",
              cursor: "pointer",
              borderColor: activeSymbol === "SI=F" || activeSymbol === "SILVERBEES.NS" ? "#cbd5e1" : "rgba(148, 163, 184, 0.32)",
              background: "linear-gradient(135deg, rgba(148,163,184,0.09), var(--bg-panel))",
              display: "flex",
              flexDirection: "column",
              gap: 5,
            }}
            title="Click to open Live Silver Futures (SI=F) chart"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <img
                  src="/images/silver-bullion.webp"
                  alt="Silver"
                  width={28}
                  height={28}
                  style={{ borderRadius: 7, objectFit: "cover", border: "1px solid rgba(203, 213, 225, 0.45)" }}
                />
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                    <span style={{ fontWeight: 800, fontSize: 13, color: "#e2e8f0", whiteSpace: "nowrap" }}>SILVER / GRAM</span>
                    <span className="badge badge-muted" style={{ fontSize: 8.5, padding: "1px 5px" }}>LIVE</span>
                  </div>
                  <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                    ${silverLive.usd_per_oz.toLocaleString("en-US")}/oz · FX ₹{silverLive.usdinr}
                  </div>
                </div>
              </div>
              <Sparkline data={silverLive.sparkline} positive={silverLive.pct_change >= 0} width={56} height={22} />
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <span className="mono" style={{ fontSize: 17, fontWeight: 800, color: "#f8fafc" }}>
                ₹{silverLive.inr_1g.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                <span style={{ fontSize: 10, fontWeight: 600, color: "var(--text-secondary)" }}> /g</span>
              </span>
              <span className={`mono ${silverLive.pct_change >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11.5, fontWeight: 700 }}>
                {silverLive.pct_change >= 0 ? "+" : ""}{silverLive.pct_change.toFixed(2)}%
              </span>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-secondary)" }}>
              <span className="mono">1kg: ₹{silverLive.inr_1kg.toLocaleString("en-IN", { maximumFractionDigits: 0 })}</span>
              {silverLive.silverbees_price && (
                <span
                  className="mono"
                  style={{ color: "var(--cyan)", textDecoration: "underline" }}
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectSymbol("SILVERBEES.NS");
                  }}
                >
                  SILVERBEES ₹{silverLive.silverbees_price}
                </span>
              )}
            </div>
            <div style={{ fontSize: 9.5, color: "var(--text-muted)", lineHeight: 1.3 }}>
              Intl spot × USD/INR; excludes import duty, GST &amp; local premiums.
            </div>
          </div>
        )}
      </div>

      {/* Row 2: Live US Markets, Fear & Greed + Mega-Cap Quick Watchlist */}
      {(usIndices.length > 0 || fearGreed) && (
        <div
          className="card"
          style={{
            padding: "8px 12px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 8,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span style={{ fontSize: 11, fontWeight: 800, color: "var(--cyan)", display: "inline-flex", alignItems: "center", gap: 4 }}>
              <Globe size={13} /> US MARKETS
            </span>
            {usMarket && (
              <span className={`badge ${usMarket.is_open ? "badge-green" : "badge-muted"}`} style={{ fontSize: 9 }}>
                {usMarket.label}
              </span>
            )}
            {usIndices.map((u) => {
              const isPos = u.pct_change >= 0;
              return (
                <button
                  key={u.symbol}
                  className={`chip ${activeSymbol === u.symbol ? "active" : ""}`}
                  onClick={() => onSelectSymbol(u.symbol)}
                  style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
                >
                  <SymbolLogo symbol={u.symbol} size={14} radius={4} />
                  <strong style={{ color: "var(--text-primary)" }}>{u.short}</strong>
                  <span className="mono">{u.price.toLocaleString("en-US")}</span>
                  <span className={`mono ${isPos ? "pos" : "neg"}`}>
                    {isPos ? "+" : ""}{u.pct_change.toFixed(2)}%
                  </span>
                </button>
              );
            })}
            {fearGreed && (
              <span
                className={`badge ${fearGreed.value >= 55 ? "badge-green" : fearGreed.value <= 30 ? "badge-red" : "badge-amber"}`}
                style={{ fontSize: 10, display: "inline-flex", alignItems: "center", gap: 6 }}
              >
                <span>Fear &amp; Greed: {fearGreed.value} ({fearGreed.classification})</span>
                <span style={{ width: 34, height: 5, background: "rgba(0,0,0,0.3)", borderRadius: 99, overflow: "hidden", display: "inline-block" }}>
                  <span style={{ display: "block", width: `${fearGreed.value}%`, height: "100%", background: "currentColor", borderRadius: 99 }} />
                </span>
              </span>
            )}
            {breadth && (breadth.advances + breadth.declines > 0) && (() => {
              const tot = breadth.advances + breadth.declines;
              const advPct = Math.round((breadth.advances / tot) * 100);
              return (
                <span
                  style={{ fontSize: 10, display: "inline-flex", alignItems: "center", gap: 6, background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 99, padding: "2px 8px" }}
                  title={`NSE Breadth: ${breadth.advances} Advancing vs ${breadth.declines} Declining`}
                >
                  <span className="pos mono" style={{ fontWeight: 700 }}>{breadth.advances}↑</span>
                  <span style={{ width: 44, height: 5, background: "#ef4444", borderRadius: 99, overflow: "hidden", display: "inline-block" }}>
                    <span style={{ display: "block", width: `${advPct}%`, height: "100%", background: "#10b981" }} />
                  </span>
                  <span className="neg mono" style={{ fontWeight: 700 }}>{breadth.declines}↓</span>
                </span>
              );
            })()}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
            <span style={{ fontSize: 10, color: "var(--text-muted)", marginRight: 2 }}>US Tech:</span>
            {US_MEGA_CAPS.map((sym) => (
              <button
                key={sym}
                className={`chip ${activeSymbol === sym ? "active" : ""}`}
                onClick={() => onSelectSymbol(sym)}
                style={{ fontSize: 10, padding: "2px 7px", display: "inline-flex", alignItems: "center", gap: 4 }}
              >
                <SymbolLogo symbol={sym} size={13} radius={3} />
                {sym}
              </button>
            ))}
            {onOpenUsScreener && (
              <button
                type="button"
                className="btn btn-sm"
                style={{ fontSize: 10, padding: "2px 8px", marginLeft: 4 }}
                onClick={onOpenUsScreener}
              >
                All 250+ US →
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

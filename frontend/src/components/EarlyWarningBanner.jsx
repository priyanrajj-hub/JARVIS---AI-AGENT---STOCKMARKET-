import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Flame, RefreshCw, ShieldAlert, TrendingUp } from "lucide-react";
import { apiJson } from "../hooks/useApi";

export default function EarlyWarningBanner() {
  const [ew, setEw] = useState(null);
  const [loading, setLoading] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const d = await apiJson("/api/market/early-warning");
      if (d && typeof d.score === "number") setEw(d);
    } catch {
      // ignore transient network errors
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (!ew) {
    return (
      <div
        className="card skeleton-box"
        role="status"
        aria-label="Loading Market Radar"
        style={{ minHeight: 40, padding: "8px 12px", opacity: loading ? 0.8 : 0.4 }}
      />
    );
  }

  const isRisk = ew.regime === "FIRE_RISK_ALERT";
  const isBull = ew.regime === "PRE_BREAKOUT_BULLISH";
  const mmi = ew.tickertape_mmi?.available ? ew.tickertape_mmi : null;
  const dedupedSignals = (ew.signals || []).filter(
    (s) => !(mmi && String(s.name || "").toLowerCase().includes("tickertape"))
  );

  const shortRegime = isRisk ? "RISK ALERT" : isBull ? "BULLISH" : "NEUTRAL";

  return (
    <div
      className="card"
      style={{
        padding: 0,
        borderColor: isRisk
          ? "rgba(239,68,68,0.38)"
          : isBull
          ? "rgba(16,185,129,0.32)"
          : "rgba(245,158,11,0.28)",
        overflow: "hidden",
      }}
    >
      <div className="radar-bar">
        <div className="radar-bar-left">
          {isRisk ? <ShieldAlert size={14} className="neg" style={{ flexShrink: 0 }} /> : isBull ? <TrendingUp size={14} className="pos" style={{ flexShrink: 0 }} /> : <Flame size={14} className="amber" style={{ flexShrink: 0 }} />}
          <span style={{ fontSize: 11, fontWeight: 800, letterSpacing: "0.04em", color: "var(--text-primary)", whiteSpace: "nowrap", flexShrink: 0 }}>
            MARKET RADAR
          </span>
          <span className={`badge ${isRisk ? "badge-red" : isBull ? "badge-green" : "badge-amber"}`} style={{ fontSize: 9.5, flexShrink: 0 }}>
            {shortRegime} · {ew.score}/100
          </span>
          {mmi && (
            <span
              className={`badge ${mmi.value < 40 ? "badge-green" : mmi.value > 68 ? "badge-red" : "badge-cyan"}`}
              style={{ fontSize: 9.5, flexShrink: 0 }}
              title={`Tickertape India MMI — Day: ${mmi.last_day} | Week: ${mmi.last_week} | Month: ${mmi.last_month}`}
            >
              MMI {mmi.value} · {mmi.zone}
            </span>
          )}
          <span className="radar-headline">{ew.headline}</span>
        </div>

        <div className="radar-bar-actions">
          <button
            type="button"
            className="btn btn-sm"
            style={{ fontSize: 10.5, padding: "3px 8px", whiteSpace: "nowrap" }}
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            {expanded ? "Hide" : `Signals (${dedupedSignals.length})`}
            {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            style={{ padding: "3px 7px" }}
            onClick={load}
            disabled={loading}
            aria-label="Refresh Market Radar"
            title="Refresh Market Radar"
          >
            <RefreshCw size={11} />
          </button>
        </div>
      </div>

      {expanded && (
        <div style={{ borderTop: "1px solid var(--border)", padding: "10px 12px", background: "var(--bg-root)", display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 6 }}>
            {dedupedSignals.map((s) => (
              <div
                key={s.name}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  background: "var(--bg-panel)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: "6px 9px",
                  fontSize: 11,
                }}
              >
                <span className={`badge ${s.bias === "BULLISH" ? "badge-green" : s.bias === "RISK_OFF" ? "badge-red" : "badge-amber"}`} style={{ fontSize: 8.5, flexShrink: 0 }}>
                  {s.bias}
                </span>
                <div style={{ minWidth: 0 }}>
                  <strong>{s.name}</strong>
                  <span style={{ color: "var(--text-muted)", marginLeft: 4 }}>{s.detail}</span>
                </div>
              </div>
            ))}
          </div>
          {(ew.trending_coins || []).length > 0 && (
            <div style={{ fontSize: 10.5, color: "var(--text-muted)", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
              <span>
                Smoke Odds: <span className="neg mono">Fall {ew.crash_probability_pct ?? 0}%</span> · <span className="pos mono">Rise {ew.surge_probability_pct ?? 0}%</span>
              </span>
              <span style={{ color: "var(--cyan)" }}>
                Trending Crypto: {ew.trending_coins.slice(0, 4).map((c) => c.symbol).join(", ")}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

import React, { useEffect, useState } from "react";
import { Flame, RefreshCw, ShieldAlert, TrendingUp } from "lucide-react";
import { apiJson } from "../hooks/useApi";

export default function EarlyWarningBanner() {
  const [ew, setEw] = useState(null);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const d = await apiJson("/api/market/early-warning");
      if (d && typeof d.score === "number") setEw(d);
    } catch {
      // ignore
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
        aria-label="Loading Early-Warning Radar"
        style={{ minHeight: 112, padding: "10px 14px", opacity: loading ? 0.8 : 0.45 }}
      />
    );
  }
  const isRisk = ew.regime === "FIRE_RISK_ALERT";
  const isBull = ew.regime === "PRE_BREAKOUT_BULLISH";

  return (
    <div
      className="card"
      style={{
        padding: "10px 14px",
        borderColor: isRisk
          ? "rgba(239,68,68,0.45)"
          : isBull
          ? "rgba(16,185,129,0.4)"
          : "rgba(245,158,11,0.3)",
        background: isRisk
          ? "linear-gradient(135deg, rgba(239,68,68,0.07) 0%, var(--bg-panel) 100%)"
          : isBull
          ? "linear-gradient(135deg, rgba(16,185,129,0.06) 0%, var(--bg-panel) 100%)"
          : "var(--bg-panel)",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {isRisk ? <ShieldAlert size={15} className="neg" /> : isBull ? <TrendingUp size={15} className="pos" /> : <Flame size={15} className="amber" />}
          <strong style={{ fontSize: 12 }}>EARLY-WARNING RADAR (&quot;BEFORE THE FIRE&quot;)</strong>
          <span className={`badge ${isRisk ? "badge-red" : isBull ? "badge-green" : "badge-amber"}`} style={{ fontSize: 9.5 }}>
            {ew.regime.replaceAll("_", " ")} · {ew.score}/100
          </span>
          {ew.tickertape_mmi?.available && (
            <span
              className={`badge ${
                ew.tickertape_mmi.value < 40
                  ? "badge-green"
                  : ew.tickertape_mmi.value > 68
                  ? "badge-red"
                  : "badge-cyan"
              }`}
              style={{ fontSize: 9.5 }}
              title={`Tickertape India MMI — Day: ${ew.tickertape_mmi.last_day} | Week: ${ew.tickertape_mmi.last_week} | Month: ${ew.tickertape_mmi.last_month}`}
            >
              Tickertape MMI: {ew.tickertape_mmi.value} ({ew.tickertape_mmi.zone} · {ew.tickertape_mmi.trend})
            </span>
          )}
          {ew.smoke_level && (
            <span className={`badge ${ew.smoke_level === "FIRE_IMMINENT" ? "badge-red" : ew.smoke_level === "SMOKE_DETECTED" ? "badge-amber" : "badge-muted"}`} style={{ fontSize: 9.5 }}>
              SMOKE: {ew.smoke_level.replaceAll("_", " ")} · Fall {ew.crash_probability_pct ?? 0}% / Rise {ew.surge_probability_pct ?? 0}%
            </span>
          )}
          <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>{ew.headline}</span>
        </div>
        <button className="btn btn-sm" onClick={load} disabled={loading} style={{ fontSize: 10 }}>
          <RefreshCw size={11} /> {loading ? "Scanning..." : "Refresh Radar"}
        </button>
      </div>

      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        {(ew.signals || []).map((s) => (
          <div
            key={s.name}
            style={{
              background: "var(--bg-root)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "4px 8px",
              fontSize: 10.5,
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
            }}
            title={s.detail}
          >
            <span
              className={`badge ${s.bias === "BULLISH" ? "badge-green" : s.bias === "RISK_OFF" ? "badge-red" : "badge-amber"}`}
              style={{ fontSize: 8.5 }}
            >
              {s.bias}
            </span>
            <strong>{s.name}:</strong>
            <span style={{ color: "var(--text-muted)" }}>{s.detail}</span>
          </div>
        ))}
        {(ew.trending_coins || []).length > 0 && (
          <div style={{ fontSize: 10, color: "var(--cyan)", marginLeft: 4 }}>
            Trending: {ew.trending_coins.slice(0, 3).map((c) => c.symbol).join(", ")}
          </div>
        )}
      </div>
    </div>
  );
}

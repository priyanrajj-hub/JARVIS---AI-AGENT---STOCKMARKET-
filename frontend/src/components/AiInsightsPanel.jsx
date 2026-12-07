import React from "react";
import { Cpu, Gauge, Activity, Zap } from "lucide-react";

export default function AiInsightsPanel({ insights, currencySymbol = "₹" }) {
  if (!insights) return null;
  const netPos = insights.net_ai_score >= 0;

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-header" style={{ marginBottom: 0, flexWrap: "wrap", gap: 6 }}>
        <div className="card-title">
          <Cpu size={15} className="cyan" /> AI Deep Insights, Factor Attribution &amp; Benchmark
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <span className="badge badge-muted" style={{ fontSize: 10 }}>
            <Zap size={10} style={{ marginRight: 3 }} />
            ML+Quant {insights.inference_ms} ms
          </span>
          <span className={`badge ${netPos ? "badge-green" : "badge-red"}`} style={{ fontSize: 10 }}>
            Net Score: {netPos ? "+" : ""}{insights.net_ai_score}
          </span>
        </div>
      </div>

      {/* 4 Quantitative Edge Metrics */}
      <div className="metrics-grid">
        <div className="metric-box">
          <div className="metric-label">Expected Value (EV / 1R)</div>
          <div className={`metric-val mono ${insights.ev_per_r >= 0 ? "pos" : "neg"}`}>
            {insights.ev_per_r >= 0 ? "+" : ""}{insights.ev_per_r}R
          </div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Half-Kelly Position Cap</div>
          <div className="metric-val mono cyan">{insights.half_kelly_pct}%</div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Volatility (ATR %)</div>
          <div className="metric-val mono" style={{ fontSize: 12 }}>
            {insights.atr_pct}% · {insights.volatility_regime.replace(" VOLATILITY", "")}
          </div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Monte Carlo P10–P90</div>
          <div className="metric-val mono" style={{ fontSize: 12 }}>
            {currencySymbol}{insights.mc_p10.toLocaleString("en-IN")} – {currencySymbol}{insights.mc_p90.toLocaleString("en-IN")}
          </div>
        </div>
      </div>

      {/* 6-Factor AI Attribution Bars */}
      <div
        style={{
          background: "var(--bg-root)",
          border: "1px solid var(--border)",
          borderRadius: 8,
          padding: "10px 12px",
          display: "flex",
          flexDirection: "column",
          gap: 7,
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10.5, color: "var(--text-secondary)", fontWeight: 700 }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <Gauge size={12} className="cyan" /> 6-FACTOR AI ATTRIBUTION BREAKDOWN
          </span>
          <span style={{ color: "var(--text-muted)" }}>Bullish (+) vs Bearish (−)</span>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: "7px 14px" }}>
          {(insights.factors || []).map((f) => {
            const isPos = f.score >= 0;
            const pct = Math.min(100, Math.round((Math.abs(f.score) / Math.max(1, f.max)) * 100));
            return (
              <div key={f.name} style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11 }}>
                  <span style={{ fontWeight: 600 }}>{f.name}</span>
                  <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                    {isPos ? "+" : ""}{f.score}/{f.max}
                  </span>
                </div>
                <div style={{ height: 6, background: "rgba(148,163,184,0.14)", borderRadius: 99, overflow: "hidden" }}>
                  <div
                    style={{
                      width: `${Math.max(5, pct)}%`,
                      height: "100%",
                      borderRadius: 99,
                      background: isPos
                        ? "linear-gradient(90deg, #059669, #34d399)"
                        : "linear-gradient(90deg, #dc2626, #f87171)",
                    }}
                  />
                </div>
                <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>{f.detail}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Top AI Driver Summary */}
      <div
        style={{
          fontSize: 11,
          color: "var(--text-secondary)",
          background: "rgba(6,182,212,0.06)",
          border: "1px solid rgba(6,182,212,0.22)",
          borderRadius: 7,
          padding: "7px 10px",
          display: "flex",
          flexDirection: "column",
          gap: 5,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
          <Activity size={13} className="cyan" style={{ flexShrink: 0 }} />
          <span>
            <strong style={{ color: "var(--cyan)" }}>Primary AI Driver:</strong> {insights.top_driver}
          </span>
        </div>
        {insights.ensemble_weights && Object.keys(insights.ensemble_weights).length > 0 && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", fontSize: 10, color: "var(--text-muted)" }}>
            <strong style={{ color: "var(--text-secondary)" }}>ML+DL Weights:</strong>
            {Object.entries(insights.ensemble_weights).map(([k, v]) => (
              <span key={k} className="badge badge-muted" style={{ fontSize: 9 }}>
                {k}: {Math.round(Number(v) * 100)}%
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

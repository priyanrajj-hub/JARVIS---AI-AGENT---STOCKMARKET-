import React, { useEffect, useState } from "react";
import { AlertTriangle, Bell, CheckCircle2, Gauge, RefreshCw, ShieldCheck } from "lucide-react";
import { apiJson } from "../hooks/useApi";

export default function MarketAnalyzerPanel({ symbol, interval = "5m", onCreateAlert }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [savedLabels, setSavedLabels] = useState({});

  const load = async () => {
    if (!symbol) return;
    setLoading(true);
    setErr("");
    setSavedLabels({});
    try {
      const res = await apiJson(`/api/analyzer/${encodeURIComponent(symbol)}?interval=${encodeURIComponent(interval)}`);
      setData(res);
    } catch (e) {
      setErr(e.message || "Analyzer unavailable");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, interval]);

  if (!data && loading) {
    return (
      <div className="card skeleton-box" style={{ padding: 14, minHeight: 160, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
        Running 360° Market Analyzer (Technicals + AI + Tickertape + Valuation + Flows)...
      </div>
    );
  }
  if (err && !data) {
    return (
      <div className="card" style={{ padding: 12, color: "var(--red)", borderColor: "var(--red)" }}>
        Analyzer error: {err}
      </div>
    );
  }
  if (!data) return null;

  const toneClass = data.tone === "BULLISH" ? "badge-green" : data.tone === "BEARISH" ? "badge-red" : "badge-amber";
  const curr = data.currency === "USD" ? "$" : "₹";

  const triggerAlert = async (al) => {
    if (!onCreateAlert) return;
    try {
      await onCreateAlert({
        symbol: data.symbol,
        name: data.name,
        currency: data.currency,
        condition: al.condition,
        target_price: al.target_price,
        baseline_price: data.price || undefined,
        note: al.note,
        notify_browser: true,
      });
      setSavedLabels((prev) => ({ ...prev, [al.label]: true }));
    } catch (e) {
      alert(e.message);
    }
  };

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-header" style={{ marginBottom: 0, flexWrap: "wrap", gap: 8 }}>
        <div className="card-title">
          <Gauge size={15} className="cyan" />
          360° Complete Market Analyzer — {data.symbol}
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          <span className={`badge ${toneClass}`} style={{ fontSize: 10 }}>
            <ShieldCheck size={10} style={{ marginRight: 3 }} />
            {data.verdict} · {data.composite_score}/100
          </span>
          <button type="button" className="btn btn-sm" onClick={load} disabled={loading} aria-label="Refresh 360 Market Analyzer">
            <RefreshCw size={11} /> {loading ? "Analyzing..." : "Re-Analyze"}
          </button>
        </div>
      </div>

      {/* 5-Pillar Scorecard */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 8 }}>
        {(data.pillars || []).map((p) => {
          const pct = Math.max(4, Math.min(100, Math.round((p.score / Math.max(1, p.max)) * 100)));
          const barCol = pct >= 66 ? "#10b981" : pct >= 45 ? "#f59e0b" : "#ef4444";
          return (
            <div key={p.name} className="metric-box" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-secondary)" }}>
                <span>{p.name}</span>
                <strong className="mono">{p.score}/{p.max}</strong>
              </div>
              <div style={{ height: 6, background: "rgba(148,163,184,0.16)", borderRadius: 99, overflow: "hidden" }}>
                <div style={{ width: `${pct}%`, height: "100%", background: barCol, borderRadius: 99 }} />
              </div>
            </div>
          );
        })}
      </div>

      {/* Catalysts vs Risks */}
      <div className="two-col-equal">
        <div style={{ background: "var(--green-soft)", border: "1px solid rgba(16,185,129,0.28)", borderRadius: 8, padding: "8px 10px" }}>
          <div style={{ fontSize: 10, fontWeight: 800, color: "var(--green)", marginBottom: 4, display: "flex", alignItems: "center", gap: 4 }}>
            <CheckCircle2 size={12} /> BULLISH CATALYSTS
          </div>
          {(data.catalysts || []).length > 0 ? (
            data.catalysts.map((c, i) => <div key={i} style={{ fontSize: 11, marginBottom: 2 }}>• {c}</div>)
          ) : (
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>No dominant bullish catalysts detected</div>
          )}
        </div>
        <div style={{ background: "var(--red-soft)", border: "1px solid rgba(239,68,68,0.28)", borderRadius: 8, padding: "8px 10px" }}>
          <div style={{ fontSize: 10, fontWeight: 800, color: "var(--red)", marginBottom: 4, display: "flex", alignItems: "center", gap: 4 }}>
            <AlertTriangle size={12} /> RISK FACTORS
          </div>
          {(data.risks || []).length > 0 ? (
            data.risks.map((r, i) => <div key={i} style={{ fontSize: 11, marginBottom: 2 }}>• {r}</div>)
          ) : (
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>No major structural risks flagged</div>
          )}
        </div>
      </div>

      {/* One-Click Suggested Price Alerts */}
      {(data.suggested_alerts || []).length > 0 && onCreateAlert && (
        <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
          <div style={{ fontSize: 10, fontWeight: 700, color: "var(--amber)", textTransform: "uppercase", marginBottom: 6, display: "flex", alignItems: "center", gap: 5 }}>
            <Bell size={12} /> One-Click Smart Alerts (Derived from Live S/R, SL &amp; AI Targets)
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {data.suggested_alerts.map((al) => {
              const saved = Boolean(savedLabels[al.label]);
              return (
                <button
                  key={al.label}
                  type="button"
                  className={`chip ${saved ? "active" : ""}`}
                  disabled={saved}
                  onClick={() => triggerAlert(al)}
                  style={{ fontSize: 10.5, display: "inline-flex", alignItems: "center", gap: 5 }}
                >
                  <Bell size={10} className={saved ? "pos" : "amber"} />
                  <span>{saved ? "Saved: " : ""}{al.label}</span>
                  <strong className="mono">{al.condition} {curr}{al.target_price}</strong>
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
        {data.disclaimer}
      </div>
    </div>
  );
}

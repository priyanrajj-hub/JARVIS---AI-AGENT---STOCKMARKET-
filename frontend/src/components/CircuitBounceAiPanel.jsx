import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bell,
  Calendar,
  Cpu,
  ExternalLink,
  FileText,
  Newspaper,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingUp,
  Trophy,
  Zap,
} from "lucide-react";
import { apiJson, safeExternalUrl } from "../hooks/useApi";
import SymbolLogo from "./SymbolLogo";

function scoreTone(sc) {
  if (sc >= 55) return "#22c55e";
  if (sc >= 40) return "#22d3ee";
  if (sc >= 30) return "#f59e0b";
  return "#94a3b8";
}

function peBadgeClass(flag = "") {
  if (flag === "VALUE P/E") return "badge-green";
  if (flag === "FAIR P/E") return "badge-cyan";
  if (flag === "SPECULATIVE P/E") return "badge-red";
  return "badge-muted";
}

export default function CircuitBounceAiPanel({ onSelectStock, onQuickAlert, onPlaceOrder }) {
  const [data, setData] = useState(null);
  const [automl, setAutoml] = useState(null);
  const [automlRunning, setAutomlRunning] = useState(false);
  const [automlErr, setAutomlErr] = useState("");
  const [showAllModels, setShowAllModels] = useState(true);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [filterMode, setFilterMode] = useState("ALL"); // ALL | LOW52 | UPCOMING | VALUE_PE | HIGH_PROB
  const [sortBy, setSortBy] = useState("final"); // final | ml | dist_low | pe_low
  const [expandedSym, setExpandedSym] = useState(null);

  const loadAutoml = useCallback(async () => {
    try {
      const res = await apiJson("/api/ai/automl/status");
      if (res) setAutoml(res);
    } catch {
      // Non-fatal: Bounce AI still renders even if arena registry hasn't been generated yet
    }
  }, []);

  const runAutomlNow = useCallback(async () => {
    setAutomlRunning(true);
    setAutomlErr("");
    try {
      const res = await apiJson("/api/ai/automl/run?force=true", {
        method: "POST",
        timeoutMs: 180000,
      });
      if (res) {
        setAutoml(res);
        // Refresh Bounce AI scan so the newly promoted champion scores live setups
        const refreshed = await apiJson("/api/ai/circuit-bounce?force=true", { timeoutMs: 60000 });
        if (refreshed) setData(refreshed);
      }
    } catch (e) {
      setAutomlErr(e?.message || "AutoML tournament failed");
    } finally {
      setAutomlRunning(false);
    }
  }, []);

  const load = useCallback(async (force = false) => {
    setLoading(true);
    setErr("");
    try {
      const res = await apiJson(`/api/ai/circuit-bounce?force=${force}`);
      if (res) {
        setData(res);
        if (!expandedSym && res.items?.[0]?.symbol) {
          setExpandedSym(res.items[0].symbol);
        }
      }
    } catch (e) {
      setErr(e?.message || "Failed to run Circuit & Early Bounce AI scan");
    } finally {
      setLoading(false);
    }
  }, [expandedSym]);

  useEffect(() => {
    load(false);
    loadAutoml();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const items = useMemo(() => {
    const base = data?.items || [];
    const filtered = base.filter((it) => {
      if (filterMode === "LOW52") return it.dist_52w_low_pct <= 20.0;
      if (filterMode === "UPCOMING") return (it.nse_filings?.upcoming_meetings?.length || 0) > 0;
      if (filterMode === "VALUE_PE") return it.screener?.stock_pe != null && it.screener.stock_pe > 0 && it.screener.stock_pe <= 30.0;
      if (filterMode === "HIGH_PROB") return it.ml_prob_pct >= 30.0;
      return true;
    });
    const out = [...filtered];
    if (sortBy === "ml") out.sort((a, b) => b.ml_prob_pct - a.ml_prob_pct);
    else if (sortBy === "dist_low") out.sort((a, b) => a.dist_52w_low_pct - b.dist_52w_low_pct);
    else if (sortBy === "pe_low") out.sort((a, b) => (a.screener?.stock_pe || 9999) - (b.screener?.stock_pe || 9999));
    else out.sort((a, b) => b.final_conviction_score - a.final_conviction_score);
    return out;
  }, [data, filterMode, sortBy]);

  const model = data?.model || {};
  const activeChamp = model.active_champion || {};
  const kernel = data?.kernel || {};
  const nse = data?.nse_status || {};
  const replays = data?.zero_peek_replays || [];
  const arenaChamp = automl?.champion || null;
  const arenaBoard = automl?.leaderboard || [];
  const arenaHistory = automl?.history || [];
  const arenaSched = automl?.scheduler || {};
  const visibleBoard = showAllModels ? arenaBoard : arenaBoard.slice(0, 5);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {/* Top Telemetry Bar: NSE Status + Native Kernel + ML Out-of-Sample Audit */}
      <div className="card" style={{ padding: "10px 14px", background: "#0b0f14", borderColor: "rgba(255,255,255,0.09)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
              <Sparkles size={15} className="cyan" />
              <span style={{ fontSize: 13.5, fontWeight: 800, color: "#f8fafc" }}>
                Early Bounce &amp; Circuit-Watch AI
              </span>
              <span className={`badge ${nse.status === "Open" ? "badge-green" : "badge-amber"}`} style={{ fontSize: 9 }}>
                NSE {nse.status || "SYNC"} · {nse.trade_date || "—"}
              </span>
              {kernel.backend && (
                <span
                  className={`badge ${kernel.native_dll_loaded ? "badge-green" : "badge-cyan"}`}
                  style={{ fontSize: 9 }}
                  title={kernel.native_dll_loaded ? `Compiled ${kernel.library_path}` : "No gcc/rustc installed on host — running C-backed vectorized NumPy kernel (C/Rust sources in native/)"}
                >
                  <Cpu size={10} /> {kernel.native_dll_loaded ? kernel.backend.toUpperCase() : "NUMPY C-VEC"} · {kernel.elapsed_ms ?? "—"} ms ({kernel.bars_per_sec?.toLocaleString("en-US") ?? "—"} bars/s)
                </span>
              )}
            </div>
            <div style={{ fontSize: 10.5, color: "#94a3b8", marginTop: 3 }}>
              Active Scorer: <strong style={{ color: "#e2e8f0" }}>{activeChamp.label || model.architecture || "AutoML Champion"}</strong>
              {activeChamp.source === "automl_champion" && (
                <span className="badge badge-green" style={{ fontSize: 8, marginLeft: 6 }}>CHAMPION</span>
              )}
              {" · "}<strong>{model.symbols_trained ?? "—"}</strong> NSE stocks ({model.total_bars_scanned?.toLocaleString("en-US") ?? "—"} daily bars) + <strong>NSE Quote/Filings</strong>, <strong>Screener.in P/E</strong> &amp; <strong>21-Day News</strong>.
            </div>
          </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0, flexWrap: "nowrap" }}>
              {data?.updated_ist && (
                <span className="mono" style={{ fontSize: 9.5, color: "#64748b", whiteSpace: "nowrap" }}>
                  {data.updated_ist} · {(data.scan_elapsed_ms / 1000).toFixed(1)}s
                </span>
              )}
              <button type="button" className="btn btn-primary btn-sm" onClick={() => load(true)} disabled={loading}>
                <RefreshCw size={12} /> {loading ? "Scanning..." : "Retrain & Scan Live"}
              </button>
            </div>
          </div>

          {/* Active Scorer Out-of-Sample Metrics (matches active Champion when loaded) */}
          {(activeChamp.roc_auc != null || model.train_samples > 0) && (() => {
            const useChamp = activeChamp.source === "automl_champion" && activeChamp.roc_auc != null;
            const showAuc = useChamp ? activeChamp.roc_auc : model.roc_auc;
            const showHit = useChamp ? activeChamp.precision_top10_pct : model.precision_top_decile_pct;
            const showLift = useChamp ? activeChamp.lift_x : model.lift_x;
            const showBase = arenaChamp?.base_rate_pct ?? model.base_rate_pct;
            const showHi = useChamp ? arenaChamp?.avg_5d_hi_top10_pct : model.avg_5d_high_ret_top_decile_pct;
            const showTr = useChamp ? (automl?.dataset?.train_samples ?? model.train_samples) : model.train_samples;
            const showTe = useChamp ? (automl?.dataset?.test_samples ?? model.test_samples) : model.test_samples;
            return (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(128px, 1fr))", gap: 6, marginTop: 9 }}>
                <div className="metric-box" style={{ padding: "6px 9px" }}>
                  <div className="metric-label">{useChamp ? "Champion OOS ROC-AUC" : "OOS ROC-AUC"}</div>
                  <div className={`metric-val mono ${(showAuc || 0) >= 0.57 ? "pos" : "amber"}`}>
                    {showAuc ?? "—"}
                    {useChamp && model.roc_auc != null && (
                      <span style={{ fontSize: 9, color: "#64748b", marginLeft: 5 }}>(base {model.roc_auc})</span>
                    )}
                  </div>
                </div>
                <div className="metric-box" style={{ padding: "6px 9px" }}>
                  <div className="metric-label">Top-10% Hit Rate</div>
                  <div className="metric-val mono pos">
                    {showHit ?? "—"}%
                    {useChamp && model.precision_top_decile_pct != null && (
                      <span style={{ fontSize: 9, color: "#64748b", marginLeft: 5 }}>(base {model.precision_top_decile_pct}%)</span>
                    )}
                  </div>
                </div>
                <div className="metric-box" style={{ padding: "6px 9px" }}>
                  <div className="metric-label">Base Rate / Lift</div>
                  <div className="metric-val mono cyan">
                    {showBase ?? "—"}% · {showLift ?? "—"}x
                  </div>
                </div>
                <div className="metric-box" style={{ padding: "6px 9px" }}>
                  <div className="metric-label">Top-10% Avg 5D Hi</div>
                  <div className="metric-val mono pos">
                    {showHi != null ? `+${showHi}%` : "—"}{" "}
                    <span style={{ fontSize: 9.5, color: "#64748b" }}>(vs +{model.avg_5d_high_ret_all_pct}%)</span>
                  </div>
                </div>
                <div className="metric-box" style={{ padding: "6px 9px" }}>
                  <div className="metric-label">Train / Test Bars</div>
                  <div className="metric-val mono" style={{ fontSize: 11.5 }}>
                    {showTr?.toLocaleString("en-US") ?? "—"} / {showTe?.toLocaleString("en-US") ?? "—"}
                  </div>
                </div>
              </div>
            );
          })()}
      </div>

      {err && (
        <div role="alert" className="card" style={{ color: "var(--red)", fontSize: 11 }}>{err}</div>
      )}

      {/* AutoML Algorithm Arena & Daily Self-Training Card */}
      <div className="card" style={{ padding: "10px 14px", background: "#0b0f14", borderColor: "rgba(34,211,238,0.24)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <div style={{ flex: "1 1 520px", minWidth: 0 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
              <Trophy size={14} className="amber" />
              <span style={{ fontSize: 12.5, fontWeight: 800, color: "#f8fafc" }}>
                AutoML Algorithm Arena &amp; Daily Self-Training
              </span>
              {arenaChamp && (
                <span className="badge badge-green" style={{ fontSize: 8.8 }}>
                  CHAMPION: {arenaChamp.label}
                </span>
              )}
              <span className={`badge ${automl?.torch_available ? "badge-cyan" : "badge-muted"}`} style={{ fontSize: 8.5 }}>
                {automl?.torch_available ? "PyTorch ResNet ON (9+1)" : "sklearn Arena (8+1)"}
              </span>
              <span className={`badge ${arenaSched.enabled ? "badge-green" : "badge-amber"}`} style={{ fontSize: 8.5 }}>
                Auto: {arenaSched.enabled ? "Weekdays 16:15 IST" : (arenaSched.last_status || "Cron")}
              </span>
              {automl?.db && (
                <span
                  className={`badge ${automl.db.ok ? "badge-cyan" : "badge-red"}`}
                  style={{ fontSize: 8.5 }}
                  title={`Alerts: ${automl.db.counts?.price_alerts ?? 0} · AutoML runs: ${automl.db.counts?.automl_runs ?? 0} · AutoBot logs: ${automl.db.counts?.autobot_logs ?? 0}`}
                >
                  DB: {automl.db.ok ? `${String(automl.db.dialect).toUpperCase()} (${automl.db.journal_mode})` : "ERROR"}
                </span>
              )}
            </div>
            <div style={{ fontSize: 10, color: "#94a3b8", marginTop: 2 }}>
              Composite Gate: <span className="mono">0.45·ROC-AUC + 0.35·Top10%Hit + 0.20·(1 − Brier/0.30)</span> on strict 7-day purged chronological split.
              {automl?.promotion_reason ? ` · ${automl.promotion_reason}` : ""}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
            {arenaBoard.length > 5 && (
              <button type="button" className="btn btn-sm" onClick={() => setShowAllModels((v) => !v)}>
                {showAllModels ? "Top 5" : `All ${arenaBoard.length}`}
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={runAutomlNow}
              disabled={automlRunning}
            >
              <Play size={11} /> {automlRunning ? "Running..." : "Run Tournament Now"}
            </button>
          </div>
        </div>

        {automlErr && (
          <div role="alert" style={{ color: "var(--red)", fontSize: 10.5, marginTop: 6 }}>{automlErr}</div>
        )}

        {arenaChamp && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(135px, 1fr))", gap: 6, marginTop: 8 }}>
            <div className="metric-box" style={{ padding: "5px 9px" }}>
              <div className="metric-label">Champion Score</div>
              <div className="metric-val mono pos">{arenaChamp.selection_score}</div>
            </div>
            <div className="metric-box" style={{ padding: "5px 9px" }}>
              <div className="metric-label">Champion ROC / PR AUC</div>
              <div className="metric-val mono cyan">{arenaChamp.roc_auc} / {arenaChamp.pr_auc}</div>
            </div>
            <div className="metric-box" style={{ padding: "5px 9px" }}>
              <div className="metric-label">Top-10% Hit / Lift</div>
              <div className="metric-val mono pos">{arenaChamp.precision_top10_pct}% · {arenaChamp.lift_x}x</div>
            </div>
            <div className="metric-box" style={{ padding: "5px 9px" }}>
              <div className="metric-label">Avg 5D Hi (Top-10%)</div>
              <div className="metric-val mono pos">+{arenaChamp.avg_5d_hi_top10_pct}%</div>
            </div>
            <div className="metric-box" style={{ padding: "5px 9px" }}>
              <div className="metric-label">Last Daily Run</div>
              <div className="metric-val mono" style={{ fontSize: 10.5 }}>{automl?.updated_ist || "—"}</div>
            </div>
          </div>
        )}

        {visibleBoard.length > 0 ? (
          <div style={{ overflowX: "auto", marginTop: 8 }}>
            <table className="data-table" style={{ fontSize: 10.5 }}>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Algorithm</th>
                  <th>ROC-AUC</th>
                  <th>PR-AUC</th>
                  <th>Top-10% Hit</th>
                  <th>Lift</th>
                  <th>Avg 5D Hi</th>
                  <th>Brier</th>
                  <th>Fit ms</th>
                  <th>Score</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {visibleBoard.map((row) => {
                  const st = row.status || "CHALLENGER";
                  const badgeCls =
                    st === "CHAMPION" ? "badge-green" :
                    st === "CHALLENGER_HELD" ? "badge-amber" :
                    st === "ERROR" ? "badge-red" : "badge-muted";
                  return (
                    <tr key={row.id} style={st === "CHAMPION" ? { background: "rgba(34,197,94,0.06)" } : undefined}>
                      <td className="mono">{row.rank}</td>
                      <td style={{ fontWeight: st === "CHAMPION" || row.is_ensemble ? 700 : 500, color: "#e2e8f0" }}>
                        {row.label}
                      </td>
                      <td className="mono">{row.error ? "—" : row.roc_auc?.toFixed(4)}</td>
                      <td className="mono">{row.error ? "—" : row.pr_auc?.toFixed(4)}</td>
                      <td className="mono pos">{row.error ? "—" : `${row.precision_top10_pct}%`}</td>
                      <td className="mono cyan">{row.error ? "—" : `${row.lift_x}x`}</td>
                      <td className="mono pos">{row.error ? "—" : `+${row.avg_5d_hi_top10_pct}%`}</td>
                      <td className="mono">{row.error ? "—" : row.brier?.toFixed(4)}</td>
                      <td className="mono" style={{ color: "#94a3b8" }}>{row.fit_ms != null ? Math.round(row.fit_ms) : "—"}</td>
                      <td className="mono" style={{ fontWeight: 700 }}>{row.error ? "ERR" : row.selection_score?.toFixed(4)}</td>
                      <td>
                        <span className={`badge ${badgeCls}`} style={{ fontSize: 8.2 }} title={row.error || ""}>
                          {st.replace("_", " ")}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div style={{ fontSize: 10.5, color: "#64748b", marginTop: 8 }}>
            No persisted tournament yet. Click <strong>Run Daily Tournament Now</strong> to benchmark all algorithms and crown the data-driven Champion.
          </div>
        )}

        {arenaHistory.length > 0 && (
          <div style={{ marginTop: 8, paddingTop: 7, borderTop: "1px solid rgba(255,255,255,0.06)", display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 9.5, fontWeight: 700, color: "#94a3b8", textTransform: "uppercase" }}>Run History:</span>
            {arenaHistory.slice(-6).reverse().map((h, i) => (
              <span
                key={`${h.date}-${h.timestamp_ist}-${i}`}
                className={`badge ${h.promoted ? "badge-green" : "badge-muted"}`}
                style={{ fontSize: 8.6 }}
                title={`${h.timestamp_ist} · ${h.trigger} · ${h.symbols_trained} syms · ${h.train_samples}/${h.test_samples} bars`}
              >
                {h.date} · {h.winner_id} · AUC {h.roc_auc} · T10 {h.precision_top10_pct}% ({h.promoted ? "PROMOTED" : "HELD"})
              </span>
            ))}
          </div>
        )}
      </div>

      {!data && loading ? (
        <div className="skeleton-box card" style={{ height: 280, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
          Training walk-forward washout AI across 118+ NSE stocks &amp; pulling live NSE quotes, filings, Screener P/E &amp; 21-day news…
        </div>
      ) : data && (
        <>
          {/* Zero-Peek Historical Replay (Patanjali & Cupid) */}
          {replays.length > 0 && (
            <div className="card" style={{ padding: "9px 12px", background: "#0b0f14", borderColor: "rgba(255,255,255,0.09)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 7, flexWrap: "wrap", gap: 6 }}>
                <span style={{ fontSize: 11, fontWeight: 800, color: "#e2e8f0", textTransform: "uppercase", letterSpacing: "0.04em", display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <Zap size={12} className="amber" /> Zero-Peek Historical Replay (Trained Strictly 7+ Days BEFORE Each Crash)
                </span>
                <span style={{ fontSize: 9.5, color: "#64748b" }}>Honest audit — includes false early calls</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 7 }}>
                {replays.map((rp) => {
                  const isWin = rp.gain_from_close_pct >= 5.0;
                  return (
                    <div
                      key={`${rp.symbol}-${rp.signal_date}`}
                      style={{
                        background: "#06090d",
                        border: `1px solid ${isWin ? "rgba(34,197,94,0.32)" : "rgba(245,158,11,0.3)"}`,
                        borderRadius: 7,
                        padding: "7px 9px",
                        display: "flex",
                        flexDirection: "column",
                        gap: 3,
                        cursor: "pointer",
                      }}
                      onClick={() => onSelectStock?.(rp.symbol)}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <SymbolLogo symbol={rp.symbol} name={rp.name} size={18} radius={4} />
                          <strong style={{ fontSize: 11.5 }}>{rp.symbol.replace(".NS", "")}</strong>
                          <span className="mono" style={{ fontSize: 9.5, color: "#64748b" }}>{rp.signal_date}</span>
                        </div>
                        <span className={`badge ${isWin ? "badge-green" : "badge-amber"}`} style={{ fontSize: 8.5 }}>
                          ML {rp.ml_prob_pct}% · {isWin ? "REBOUND HIT" : "EARLY DIP"}
                        </span>
                      </div>
                      <div className="mono" style={{ fontSize: 10, color: "#cbd5e1" }}>
                        Low ₹{rp.washout_low} / Cls ₹{rp.signal_close} → Peak <strong className={isWin ? "pos" : "amber"}>₹{rp.actual_peak_after}</strong> ({rp.gain_from_low_pct >= 0 ? "+" : ""}{rp.gain_from_low_pct}% off low, {rp.gain_from_close_pct >= 0 ? "+" : ""}{rp.gain_from_close_pct}% off cls)
                      </div>
                      <div style={{ fontSize: 9, color: "#64748b" }}>
                        Trained on {rp.train_bars_before_date.toLocaleString("en-US")} prior bars (zero future leak)
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Filter & Sort Bar */}
          <div className="card" style={{ padding: "8px 12px", background: "#0b0f14", borderColor: "rgba(255,255,255,0.09)", display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
              {[
                ["ALL", `All Setups (${data.items?.length || 0})`],
                ["LOW52", "Near 52W Low (≤20%)"],
                ["UPCOMING", "Upcoming NSE Meeting"],
                ["VALUE_PE", "Quality P/E ≤ 30"],
                ["HIGH_PROB", "High ML Prob (≥30%)"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`chip ${filterMode === id ? "active" : ""}`}
                  onClick={() => setFilterMode(id)}
                >
                  {label}
                </button>
              ))}
            </div>
            <select
              className="input-field"
              style={{ width: 175, fontSize: 11, padding: "4px 6px" }}
              aria-label="Sort Bounce AI setups"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
            >
              <option value="final">Sort: Conviction (ML+News+P/E)</option>
              <option value="ml">Sort: Pure ML Prob %</option>
              <option value="dist_low">Sort: Nearest 52W Low</option>
              <option value="pe_low">Sort: Lowest P/E</option>
            </select>
          </div>

          {/* Live Enriched Candidate Cards with NSE Quote, Screener Ratios, Filings & 21D News */}
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {items.map((it) => {
              const isPos = it.pct_change >= 0;
              const sc = it.screener || {};
              const fl = it.nse_filings || {};
              const nw = it.news_21d || {};
              const isExp = expandedSym === it.symbol;
              const scoreColor = scoreTone(it.final_conviction_score);

              return (
                <div
                  key={it.symbol}
                  className="card"
                  style={{
                    padding: "11px 13px",
                    background: "#0b0f14",
                    borderColor: isExp ? "rgba(34,211,238,0.42)" : "rgba(255,255,255,0.09)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                  }}
                >
                  {/* Card Top Row */}
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0, flex: "1 1 280px" }}>
                      <SymbolLogo symbol={it.symbol} name={it.name} size={32} radius={8} />
                      <div style={{ minWidth: 0 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            style={{ background: "none", border: "none", padding: 0, cursor: "pointer", fontWeight: 800, fontSize: 14, color: "#f8fafc" }}
                            onClick={() => onSelectStock?.(it.symbol)}
                          >
                            {it.symbol.replace(".NS", "")}
                          </button>
                          <span className={`badge ${peBadgeClass(sc.pe_flag)}`} style={{ fontSize: 8.5 }}>
                            {sc.pe_flag || "P/E"} {sc.stock_pe != null ? sc.stock_pe.toFixed(1) : "—"}
                          </span>
                          {it.nse_live && (
                            <span className="badge badge-cyan" style={{ fontSize: 8 }}>
                              NSE LIVE TS: {it.exchange_timestamp_ist}
                            </span>
                          )}
                          {(fl.upcoming_meetings || []).length > 0 && (
                            <span className="badge badge-amber" style={{ fontSize: 8.5 }}>
                              <Calendar size={9} /> {fl.upcoming_meetings[0].purpose} · {fl.upcoming_meetings[0].date}
                            </span>
                          )}
                        </div>
                        <div style={{ fontSize: 10.5, color: "#94a3b8", marginTop: 1 }}>
                          {it.name} · {it.sector}
                          {sc.market_cap ? ` · MCap ${sc.market_cap}` : ""}
                          {sc.book_value ? ` · BV ${sc.book_value}` : ""}
                          {it.delivery_pct != null ? ` · Deliv ${it.delivery_pct}%` : ""}
                          {it.traded_value_cr != null ? ` · ₹${it.traded_value_cr} Cr` : ""}
                        </div>
                      </div>
                    </div>

                    {/* Price + ML + Final Score */}
                    <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
                      <div style={{ textAlign: "right" }}>
                        <div className="mono" style={{ fontSize: 16, fontWeight: 800 }}>
                          ₹{it.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </div>
                        <div className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 10.5, fontWeight: 700 }}>
                          {isPos ? "▲ +" : "▼ "}{it.pct_change.toFixed(2)}%
                        </div>
                      </div>

                      <div style={{ textAlign: "center", minWidth: 64 }}>
                        <div style={{ fontSize: 8.5, color: "#64748b", fontWeight: 700 }}>ML 5D PROB</div>
                        <div className="mono" style={{ fontSize: 15, fontWeight: 800, color: it.ml_prob_pct >= 32 ? "#22c55e" : "#cbd5e1" }}>
                          {it.ml_prob_pct}%
                        </div>
                      </div>

                      <div style={{ textAlign: "center", minWidth: 68, padding: "3px 8px", borderRadius: 7, background: "rgba(255,255,255,0.03)", border: `1px solid ${scoreColor}` }}>
                        <div style={{ fontSize: 8.5, color: "#94a3b8", fontWeight: 700 }}>CONVICTION</div>
                        <div className="mono" style={{ fontSize: 16, fontWeight: 900, color: scoreColor }}>
                          {it.final_conviction_score}
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Trade Levels & Trigger Strip */}
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, paddingTop: 6, borderTop: "1px solid rgba(255,255,255,0.06)", fontSize: 10.5 }}>
                    <div className="mono" style={{ display: "flex", gap: 12, flexWrap: "wrap", color: "#cbd5e1" }}>
                      <span>Buy Zone: <strong className="cyan">₹{it.buy_zone_low}–₹{it.buy_zone_high}</strong></span>
                      <span>5D Tgt: <strong className="pos">₹{it.target_5d}</strong></span>
                      <span>SL (3D Low): <strong className="neg">₹{it.stop_loss}</strong></span>
                      <span>52W Low: <strong>₹{it.low_52w}</strong> (+{it.dist_52w_low_pct}%)</span>
                      <span>RSI: <strong>{it.rsi14}</strong></span>
                      <span>Climax: <strong>{it.climax_vol_3}x</strong></span>
                    </div>

                    <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                      <button type="button" className="btn btn-sm" onClick={() => setExpandedSym(isExp ? null : it.symbol)}>
                        <Newspaper size={11} /> {isExp ? "Hide News & Filings" : `News (${nw.total_headlines_21d || 0}) & Filings`}
                      </button>
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => onSelectStock?.(it.symbol)}>
                        <TrendingUp size={11} /> Chart
                      </button>
                      {onQuickAlert && (
                        <button type="button" className="btn btn-sm" aria-label={`Alert ${it.symbol}`} onClick={() => onQuickAlert(it.symbol, it.price, "INR", it.name)}>
                          <Bell size={11} className="amber" />
                        </button>
                      )}
                      {onPlaceOrder && (
                        <button
                          type="button"
                          className="btn btn-buy btn-sm"
                          onClick={() => onPlaceOrder({ symbol: it.symbol, side: "LONG", qty: 1, product: "CNC", stop_loss: it.stop_loss, target_price: it.target_5d, notes: `Bounce AI ${it.final_conviction_score}` })}
                        >
                          Paper Buy
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Trigger Summary Chips */}
                  <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                    {(it.triggers || []).map((t, idx) => (
                      <span
                        key={idx}
                        className={`badge ${t.includes("UPCOMING") ? "badge-amber" : t.includes("SPECULATIVE") ? "badge-red" : "badge-muted"}`}
                        style={{ fontSize: 9.2 }}
                      >
                        {t}
                      </span>
                    ))}
                  </div>

                  {/* Expanded Multi-Week News, NSE Filings & Screener Details */}
                  {isExp && (
                    <div className="two-col-equal" style={{ gap: 10, paddingTop: 8, borderTop: "1px solid rgba(255,255,255,0.08)" }}>
                      {/* Column 1: 21-Day News Catalysts & Sell-off Causes */}
                      <div style={{ background: "#06090d", border: "1px solid rgba(255,255,255,0.08)", borderRadius: 7, padding: "8px 10px", display: "flex", flexDirection: "column", gap: 5 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, fontWeight: 700, color: "#94a3b8" }}>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                            <Newspaper size={11} className="cyan" /> 21-DAY NEWS (BEFORE &amp; UPCOMING)
                          </span>
                          <span className="mono">+{nw.positive_hits || 0} pos · {nw.negative_hits || 0} drop · {nw.upcoming_hits || 0} fwd</span>
                        </div>
                        {(nw.latest_headlines || []).slice(0, 5).map((h, i) => (
                          <a
                            key={i}
                            href={safeExternalUrl(h.url) || "#"}
                            target="_blank"
                            rel="noreferrer"
                            style={{ fontSize: 10.2, color: "#e2e8f0", textDecoration: "none", display: "flex", justifyContent: "space-between", gap: 8, padding: "3px 0", borderBottom: "1px solid rgba(255,255,255,0.05)" }}
                          >
                            <span style={{ minWidth: 0 }}>
                              <span className={`badge ${h.tag.includes("CATALYST") ? "badge-green" : h.tag.includes("SELL_OFF") ? "badge-red" : "badge-muted"}`} style={{ fontSize: 7.5, marginRight: 5 }}>
                                {h.tag.replace("_", " ")}
                              </span>
                              {h.title}
                            </span>
                            <span className="mono" style={{ fontSize: 9, color: "#64748b", whiteSpace: "nowrap", flexShrink: 0 }}>{h.date}</span>
                          </a>
                        ))}
                        {!(nw.latest_headlines || []).length && (
                          <div style={{ fontSize: 10, color: "#64748b" }}>No Google News RSS hits in last 21 days.</div>
                        )}
                      </div>

                      {/* Column 2: Official NSE Board Meetings, Filings & Screener.in */}
                      <div style={{ background: "#06090d", border: "1px solid rgba(255,255,255,0.08)", borderRadius: 7, padding: "8px 10px", display: "flex", flexDirection: "column", gap: 6 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 10, fontWeight: 700, color: "#94a3b8" }}>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                            <FileText size={11} className="amber" /> OFFICIAL NSE FILINGS &amp; SCREENER.IN
                          </span>
                          <a href={safeExternalUrl(sc.url) || "#"} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)", textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 3, fontSize: 9.5 }}>
                            Screener <ExternalLink size={9} />
                          </a>
                        </div>

                        {(fl.upcoming_meetings || []).map((m, i) => (
                          <div key={`u-${i}`} style={{ fontSize: 10, padding: "4px 6px", borderRadius: 5, background: "rgba(245,158,11,0.1)", border: "1px solid rgba(245,158,11,0.3)", color: "#fde68a" }}>
                            <strong>UPCOMING {m.date}:</strong> {m.purpose} — {m.description}
                          </div>
                        ))}

                        {(fl.recent_announcements || []).map((a, i) => (
                          <div key={`f-${i}`} style={{ fontSize: 9.8, color: "#cbd5e1", display: "flex", justifyContent: "space-between", gap: 6, borderBottom: "1px solid rgba(255,255,255,0.05)", paddingBottom: 3 }}>
                            <span>
                              <strong style={{ color: "#94a3b8" }}>{a.category}:</strong> {a.summary}
                            </span>
                            {a.url ? (
                              <a href={safeExternalUrl(a.url) || "#"} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)", whiteSpace: "nowrap", flexShrink: 0, fontSize: 9 }}>PDF ↗</a>
                            ) : (
                              <span className="mono" style={{ fontSize: 8.5, color: "#64748b", whiteSpace: "nowrap" }}>{a.date.slice(0, 11)}</span>
                            )}
                          </div>
                        ))}

                        <div style={{ fontSize: 9.5, color: "#94a3b8", display: "flex", gap: 10, flexWrap: "wrap", paddingTop: 2 }}>
                          <span>ROCE: <strong className="mono" style={{ color: "#f8fafc" }}>{sc.roce || "—"}</strong></span>
                          <span>ROE: <strong className="mono" style={{ color: "#f8fafc" }}>{sc.roe || "—"}</strong></span>
                          <span>Sector P/E: <strong className="mono" style={{ color: "#f8fafc" }}>{sc.sector_pe ?? "—"}</strong></span>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
            {items.length === 0 && (
              <div className="card" style={{ textAlign: "center", color: "#64748b", padding: 18 }}>
                No setups match this filter right now.
              </div>
            )}
          </div>

          <div style={{ fontSize: 9.5, color: "#64748b", display: "flex", alignItems: "center", gap: 6, padding: "2px 4px" }}>
            <ShieldAlert size={11} className="amber" />
            <span>{data.note}</span>
          </div>
        </>
      )}
    </div>
  );
}

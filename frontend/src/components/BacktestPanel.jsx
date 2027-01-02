import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, LineChart, RefreshCw, XCircle } from "lucide-react";
import { apiJson } from "../hooks/useApi";

export default function BacktestPanel({ symbol = "RELIANCE.NS" }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");

  const loadBacktest = async (targetSym, targetDays) => {
    setLoading(true);
    setErr("");
    try {
      const json = await apiJson(`/api/backtest/${encodeURIComponent(targetSym)}?days=${targetDays}`);
      setData(json);
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBacktest(symbol, days);
  }, [symbol, days]);

  const curve = data?.equity_curve || [];
  const w = 680;
  const h = 210;
  const pad = 20;

  let stratPath = "";
  let bhPath = "";
  if (curve.length >= 2) {
    const allVals = curve.flatMap((p) => [p.strategy_equity, p.buy_hold_equity]);
    const minV = Math.min(...allVals);
    const maxV = Math.max(...allVals);
    const span = Math.max(1, maxV - minV);
    const mapX = (i) => pad + (i / (curve.length - 1)) * (w - pad * 2);
    const mapY = (v) => h - pad - ((v - minV) / span) * (h - pad * 2);
    stratPath = curve.map((p, i) => `${i === 0 ? "M" : "L"}${mapX(i).toFixed(1)},${mapY(p.strategy_equity).toFixed(1)}`).join(" ");
    bhPath = curve.map((p, i) => `${i === 0 ? "M" : "L"}${mapX(i).toFixed(1)},${mapY(p.buy_hold_equity).toFixed(1)}`).join(" ");
  }

  const val = data?.validation;
  const symU = symbol.toUpperCase();
  const isIndianSym = symU.endsWith(".NS") || symU.endsWith(".BO") || symU.startsWith("^NSE") || symU.startsWith("^BSE") || symU === "^INDIAVIX";
  const currSym = isIndianSym ? "₹" : "$";
  const locale = isIndianSym ? "en-IN" : "en-US";
  const fmtMoney = (v) => `${currSym}${Number(v || 0).toLocaleString(locale, { maximumFractionDigits: 2 })}`;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
          <div>
            <div className="card-title">
              <LineChart size={15} className="cyan" />
              {symbol.toUpperCase().endsWith(".NS") || symbol.toUpperCase().endsWith(".BO")
                ? `Vectorized Backtest (Net of NSE Charges & Slippage) — ${symbol}`
                : `Vectorized Backtest (Net of Est. Charges & Slippage) — ${symbol}`}
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              EMA9/21 + RSI14 signal shifted by 1 bar vs passive Buy-and-Hold · {data?.bars_tested || 0} bars evaluated
            </div>
          </div>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            {[15, 30, 60].map((d) => (
              <button
                key={d}
                type="button"
                className={`chip ${days === d ? "active" : ""}`}
                onClick={() => setDays(d)}
              >
                {d}D
              </button>
            ))}
            <button type="button" className="btn btn-sm" onClick={() => loadBacktest(symbol, days)} disabled={loading}>
              <RefreshCw size={12} /> {loading ? "Running..." : "Re-Run"}
            </button>
          </div>
        </div>

        {err && <div className="alert-banner neg">{err}</div>}

        {loading && !data && (
          <div style={{ padding: 24, textAlign: "center", color: "var(--text-muted)", fontSize: 12 }}>
            Running vectorized simulation &amp; purged TimeSeriesSplit validation...
          </div>
        )}

        {data && (
          <>
            <div className="metrics-grid" style={{ marginBottom: 12 }}>
              <div className="metric-box">
                <div className="metric-label">Strategy Return (Net)</div>
                <div className={`metric-val mono ${data.total_return_pct >= 0 ? "pos" : "neg"}`}>
                  {data.total_return_pct >= 0 ? "▲ +" : "▼ "}{data.total_return_pct}%
                </div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>Gross: {data.gross_return_pct}%</div>
              </div>
              <div className="metric-box">
                <div className="metric-label">Buy &amp; Hold Return</div>
                <div className={`metric-val mono ${data.buy_and_hold_return_pct >= 0 ? "pos" : "neg"}`}>
                  {data.buy_and_hold_return_pct >= 0 ? "▲ +" : "▼ "}{data.buy_and_hold_return_pct}%
                </div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>Excess: {data.excess_return_pct >= 0 ? "+" : ""}{data.excess_return_pct}%</div>
              </div>
              <div className="metric-box">
                <div className="metric-label">CAGR / Sharpe / Sortino</div>
                <div className="metric-val mono" style={{ fontSize: 12 }}>
                  {data.cagr_pct}% · {data.sharpe} · {data.sortino}
                </div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>Annualized (252d)</div>
              </div>
              <div className="metric-box">
                <div className="metric-label">Max Drawdown</div>
                <div className="metric-val mono neg">-{data.max_drawdown_pct}%</div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>B&amp;H Max DD: -{data.buy_hold_max_drawdown_pct}%</div>
              </div>
              <div className="metric-box">
                <div className="metric-label">Hit Rate / Profit Factor</div>
                <div className="metric-val mono">
                  {data.hit_rate_pct}% · PF {data.profit_factor}
                </div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{data.trade_count} trades</div>
              </div>
              <div className="metric-box">
                <div className="metric-label">{isIndianSym ? "NSE Charges + Slippage" : "Est. Charges + Slippage"}</div>
                <div className="metric-val mono">{fmtMoney(data.total_costs_inr + data.total_slippage_inr)}</div>
                <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{data.slippage_bps_per_side} bps/side</div>
              </div>
            </div>

            {curve.length >= 2 && (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10, marginBottom: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, marginBottom: 6, flexWrap: "wrap", gap: 6 }}>
                  <span style={{ fontWeight: 700 }}>Equity Curve Comparison ({fmtMoney(data.initial_capital)} Initial)</span>
                  <span style={{ display: "flex", gap: 12 }}>
                    <span style={{ color: "#22d3ee" }}>━━ Strategy Net ({fmtMoney(data.final_equity)})</span>
                    <span style={{ color: "#94a3b8" }}>━━ Buy &amp; Hold ({fmtMoney(data.buy_hold_final_equity)})</span>
                  </span>
                </div>
                <svg viewBox={`0 0 ${w} ${h}`} style={{ width: "100%", height: "auto", maxHeight: 220 }} role="img" aria-label="Backtest Equity Curve Comparison">
                  <path d={bhPath} fill="none" stroke="#94a3b8" strokeWidth="1.8" strokeDasharray="4 3" />
                  <path d={stratPath} fill="none" stroke="#22d3ee" strokeWidth="2.4" />
                </svg>
              </div>
            )}

            {val && (() => {
              const bestDirBase = Math.max(
                Number(val.baselines?.always_up_dir_acc_pct ?? 0),
                Number(val.baselines?.prev_direction_dir_acc_pct ?? 0)
              );
              const beatsDir =
                typeof val.beats_direction_baseline === "boolean"
                  ? val.beats_direction_baseline
                  : Number(val.mean_dir_acc_pct ?? 0) > bestDirBase;
              const beatsMae =
                typeof val.beats_mae_baseline === "boolean"
                  ? val.beats_mae_baseline
                  : Number(val.mean_mae_pct ?? 999) < Number(val.baselines?.zero_drift_mae_pct ?? 0);
              const beatsBoth = beatsDir && beatsMae;
              return (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10, marginBottom: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6, marginBottom: 8 }}>
                  <div style={{ fontWeight: 700, fontSize: 12 }}>{val.method}</div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <span className={`badge ${beatsDir ? "badge-green" : "badge-amber"}`}>
                      {beatsDir ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
                      {" "}Dir Edge: {beatsDir ? "YES" : "NO"}
                    </span>
                    <span className={`badge ${beatsMae ? "badge-green" : "badge-red"}`}>
                      {beatsMae ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
                      {" "}MAE Edge: {beatsMae ? "YES" : "NO"}
                    </span>
                    <span className={`badge ${beatsBoth ? "badge-green" : (beatsDir || beatsMae) ? "badge-amber" : "badge-red"}`}>
                      {beatsBoth ? "Beats Both Baselines" : beatsDir ? "Dir Only (MAE Worse)" : beatsMae ? "MAE Only (Dir Worse)" : "No Edge vs Naive"}
                    </span>
                  </div>
                </div>
                <div className="metrics-grid" style={{ marginBottom: 8 }}>
                  <div className="metric-box">
                    <div className="metric-label">Mean Balanced Acc</div>
                    <div className="metric-val mono">{val.mean_balanced_acc_pct}%</div>
                  </div>
                  <div className="metric-box">
                    <div className="metric-label">Mean Dir Acc vs Baselines</div>
                    <div className={`metric-val mono ${beatsDir ? "pos" : "amber"}`} style={{ fontSize: 11.5 }}>
                      {val.mean_dir_acc_pct}% (Up: {val.baselines?.always_up_dir_acc_pct}% / Prev: {val.baselines?.prev_direction_dir_acc_pct}%)
                    </div>
                  </div>
                  <div className="metric-box">
                    <div className="metric-label">Mean MAE vs Zero-Drift</div>
                    <div className={`metric-val mono ${beatsMae ? "pos" : "neg"}`} style={{ fontSize: 11.5 }}>
                      {val.mean_mae_pct}% (Zero: {val.baselines?.zero_drift_mae_pct}%)
                    </div>
                  </div>
                </div>
                {val.folds?.length > 0 && (
                  <div style={{ overflowX: "auto" }}>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Fold</th>
                          <th>Train</th>
                          <th>Purge Gap</th>
                          <th>Test</th>
                          <th>Dir Acc</th>
                          <th>Balanced Acc</th>
                          <th>MAE %</th>
                          <th>Always-Up</th>
                          <th>Prev-Dir</th>
                        </tr>
                      </thead>
                      <tbody>
                        {val.folds.map((f) => (
                          <tr key={f.fold}>
                            <td className="mono">#{f.fold}</td>
                            <td className="mono">{f.train_size}</td>
                            <td className="mono">{f.purge_gap}</td>
                            <td className="mono">{f.test_size}</td>
                            <td className="mono">{f.dir_acc_pct}%</td>
                            <td className="mono">{f.balanced_acc_pct}%</td>
                            <td className="mono">{f.mae_pct}%</td>
                            <td className="mono">{f.always_up_dir_acc_pct}%</td>
                            <td className="mono">{f.prev_dir_acc_pct}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
              );
            })()}

            <div
              role="note"
              style={{
                background: "rgba(245, 158, 11, 0.08)",
                border: "1px solid rgba(245, 158, 11, 0.3)",
                borderRadius: 6,
                padding: "8px 10px",
                fontSize: 11,
                color: "#fde68a",
                display: "flex",
                alignItems: "center",
                gap: 8,
              }}
            >
              <AlertTriangle size={14} style={{ flexShrink: 0 }} />
              <span>{data.caveat}</span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

import React, { useEffect, useState } from "react";
import { Bot, Briefcase, Download, Play, Power, RotateCcw, XCircle } from "lucide-react";
import SymbolLogo from "./SymbolLogo";

export default function PaperDesk({
  portfolio,
  benchmarks = [],
  commodities = [],
  onClosePosition,
  onResetPortfolio,
  onSelectStock,
  onPlaceOrder,
  onPortfolioUpdate,
}) {
  const [botStatus, setBotStatus] = useState(null);
  const [botRunning, setBotRunning] = useState(false);
  const [botMsg, setBotMsg] = useState("");

  const loadBot = async () => {
    try {
      const r = await fetch("/api/paper/autobot");
      const d = await r.json();
      setBotStatus(d);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadBot();
  }, []);

  if (!portfolio) return null;
  const totalPnlPos = portfolio.total_pnl >= 0;

  const _adminHeaders = () => {
    const tok = typeof sessionStorage !== "undefined" ? sessionStorage.getItem("jarvis_admin_token") || "" : "";
    return tok ? { "X-Admin-Token": tok } : {};
  };

  const toggleBot = async () => {
    if (!botStatus) return;
    try {
      const r = await fetch(`/api/paper/autobot/toggle?enabled=${!botStatus.enabled}`, {
        method: "POST",
        credentials: "include",
        headers: _adminHeaders(),
      });
      const d = await r.json();
      if (!r.ok) {
        setBotMsg(`Error (${r.status}): ${d.detail || "Admin token required (set in Plugins & CI tab)"}`);
        return;
      }
      setBotStatus(d);
    } catch (err) {
      setBotMsg(`Error: ${err.message}`);
    }
  };

  const runBotNow = async () => {
    setBotRunning(true);
    setBotMsg("Scanning Nifty 50, Sensex, Commodities & US Leaders...");
    try {
      const r = await fetch("/api/paper/autobot/run?force_scan=true", {
        method: "POST",
        credentials: "include",
        headers: _adminHeaders(),
      });
      const d = await r.json();
      if (!r.ok) {
        setBotMsg(`Error (${r.status}): ${d.detail || "Admin token required (set X-Admin-Token in Plugins & CI)"}`);
        return;
      }
      if (d.status) setBotStatus(d.status);
      if (d.portfolio && onPortfolioUpdate) onPortfolioUpdate(d.portfolio);
      const execCount = (d.executed || []).length;
      setBotMsg(
        execCount > 0
          ? `Executed ${execCount} signal-based paper trade(s)!`
          : d.skipped_reason || `Scanned ${d.candidates_evaluated || 0} candidate setups.`
      );
    } catch (err) {
      setBotMsg(`Error: ${err.message}`);
    } finally {
      setBotRunning(false);
    }
  };

  const quickAssets = [
    ...benchmarks.filter((b) => ["^NSEI", "^BSESN", "^NSEBANK"].includes(b.symbol)),
    ...commodities,
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Hybrid Autonomous Paper-Trading Bot Panel (Mon–Fri) */}
      <div className="card" style={{ borderColor: "rgba(34,211,238,0.28)" }}>
        <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
          <div className="card-title">
            <Bot size={15} className="cyan" />
            Hybrid Auto-Bot — Nifty 50, Sensex, Commodities &amp; US (Mon–Fri)
            {botStatus && (
              <span
                className={`badge ${botStatus.enabled ? "badge-green" : "badge-muted"}`}
                style={{ fontSize: 9 }}
                title="Heuristic signal score (0-100) from intraday momentum & range position — NOT a calibrated win probability."
              >
                {botStatus.enabled ? `AUTO-BOT ACTIVE (SCORE >=${botStatus.min_signal_score ?? botStatus.min_conviction ?? 75})` : "PAUSED"}
              </span>
            )}
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="btn btn-sm" onClick={toggleBot} disabled={!botStatus}>
              <Power size={12} /> {botStatus?.enabled ? "Pause Bot" : "Enable Bot"}
            </button>
            <button className="btn btn-primary btn-sm" onClick={runBotNow} disabled={botRunning}>
              <Play size={12} /> {botRunning ? "Scanning..." : "Run Auto-Bot Scan Now"}
            </button>
          </div>
        </div>

        {/* Live Mon–Fri Market Sessions */}
        {botStatus?.sessions && (
          <div className="metrics-grid" style={{ marginBottom: 10 }}>
            <div className="metric-box">
              <div className="metric-label">India NSE / Sensex (Mon–Fri)</div>
              <div className={`metric-val ${botStatus.sessions.india?.is_open ? "pos" : "amber"}`} style={{ fontSize: 12 }}>
                {botStatus.sessions.india?.label}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">US NYSE / NASDAQ (Mon–Fri)</div>
              <div className={`metric-val ${botStatus.sessions.us?.is_open ? "pos" : "amber"}`} style={{ fontSize: 12 }}>
                {botStatus.sessions.us?.label}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Commodities Gold/Silver/Oil</div>
              <div className={`metric-val ${botStatus.sessions.commodities?.is_open ? "pos" : "amber"}`} style={{ fontSize: 12 }}>
                {botStatus.sessions.commodities?.label}
              </div>
            </div>
          </div>
        )}

        {/* 1-Click Paper Trade Nifty 50, Sensex, Gold, Silver, Crude */}
        {quickAssets.length > 0 && onPlaceOrder && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginBottom: botMsg || botStatus?.logs?.length ? 8 : 0 }}>
            <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700 }}>1-Click Index / Commodity Trade:</span>
            {quickAssets.map((a) => {
              const isPos = a.pct_change >= 0;
              return (
                <button
                  key={a.symbol}
                  className="btn btn-sm"
                  style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
                  onClick={() =>
                    onPlaceOrder({
                      symbol: a.symbol,
                      side: isPos ? "LONG" : "SHORT",
                      qty: 1,
                      product: "MIS",
                      notes: `Quick Paper ${isPos ? "LONG" : "SHORT"}`,
                    })
                  }
                  title={`Auto-direction (${isPos ? "LONG" : "SHORT"}) 1x Paper Order at ${a.price}`}
                >
                  <SymbolLogo symbol={a.symbol} size={14} radius={3} />
                  <strong>{a.short || a.symbol}</strong>
                  <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 10 }}>
                    {isPos ? "+" : ""}{Number(a.pct_change || 0).toFixed(2)}%
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {botMsg && <div style={{ fontSize: 11, color: "var(--cyan)", marginBottom: 6 }}>{botMsg}</div>}

        {(botStatus?.logs || []).length > 0 && (
          <div style={{ maxHeight: 150, overflowY: "auto", border: "1px solid var(--border)", borderRadius: 8 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Market</th>
                  <th>Side</th>
                  <th title="Heuristic signal score (0-100) based on momentum & range position — NOT a probability">Signal Score (?)</th>
                  <th>Price</th>
                  <th>Status</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {botStatus.logs.slice(0, 6).map((lg) => (
                  <tr key={lg.id}>
                    <td style={{ fontWeight: 700 }}>{lg.symbol}</td>
                    <td><span className="badge badge-muted" style={{ fontSize: 9 }}>{lg.market}</span></td>
                    <td><span className={`badge ${lg.action === "LONG" ? "badge-green" : "badge-red"}`}>{lg.action}</span></td>
                    <td className="mono" title="Heuristic signal score (NOT a win probability)">{lg.signal_score ?? lg.conviction}</td>
                    <td className="mono">{lg.price}</td>
                    <td><span className={`badge ${lg.status === "EXECUTED" ? "badge-cyan" : "badge-amber"}`}>{lg.status}</span></td>
                    <td style={{ fontSize: 10, color: "var(--text-muted)" }}>{lg.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Briefcase size={15} className="cyan" />
            Live Paper Trading Account & MTM Performance
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <a className="btn btn-sm" href="/api/paper/export.csv" download="jarvis_trade_journal.csv" style={{ textDecoration: "none" }}>
              <Download size={12} /> Export CSV
            </a>
            {[10000, 20000, 50000, 100000].map((cap) => (
              <button
                key={cap}
                className="btn btn-sm"
                onClick={() => {
                  if (window.confirm(`Reset paper portfolio to ₹${cap.toLocaleString("en-IN")}?`)) {
                    onResetPortfolio(cap);
                  }
                }}
              >
                <RotateCcw size={11} /> ₹{cap >= 100000 ? "1L" : `${cap / 1000}K`}{cap === 10000 ? " (Min)" : ""}
              </button>
            ))}
          </div>
        </div>

        <div className="metrics-grid">
          <div className="metric-box">
            <div className="metric-label">Total Equity (Min ₹10K)</div>
            <div className="metric-val mono">₹{portfolio.total_equity.toLocaleString("en-IN")}</div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Available Margin</div>
            <div className="metric-val mono">₹{portfolio.available_cash.toLocaleString("en-IN")}</div>
          </div>
          <div className="metric-box">
            <div className="metric-label">5x MIS Buying Power</div>
            <div className="metric-val mono cyan">₹{(portfolio.mis_buying_power || portfolio.available_cash * 5).toLocaleString("en-IN")}</div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Used Margin</div>
            <div className="metric-val mono">₹{portfolio.used_margin.toLocaleString("en-IN")}</div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Unrealized MTM</div>
            <div className={`metric-val mono ${portfolio.unrealized_pnl >= 0 ? "pos" : "neg"}`}>
              {portfolio.unrealized_pnl >= 0 ? "▲ +" : "▼ "}₹{portfolio.unrealized_pnl.toLocaleString("en-IN")}
            </div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Realized P&L</div>
            <div className={`metric-val mono ${portfolio.realized_pnl >= 0 ? "pos" : "neg"}`}>
              {portfolio.realized_pnl >= 0 ? "▲ +" : "▼ "}₹{portfolio.realized_pnl.toLocaleString("en-IN")}
            </div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Win Rate / PF</div>
            <div className="metric-val mono">
              {portfolio.win_rate}% · PF {portfolio.profit_factor}
            </div>
          </div>
        </div>

        {/* Visual Margin Utilization & Win Rate Bars */}
        {(() => {
          const totalEq = Math.max(1, portfolio.total_equity || 10000);
          const marginPct = Math.min(100, Math.round(((portfolio.used_margin || 0) / totalEq) * 100));
          const winPct = Math.min(100, Math.max(0, Math.round(portfolio.win_rate || 0)));
          return (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10, marginTop: 10 }}>
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-secondary)", marginBottom: 4 }}>
                  <span>Capital &amp; Margin Utilization</span>
                  <span className="mono cyan">{marginPct}% Used</span>
                </div>
                <div style={{ height: 7, background: "rgba(148,163,184,0.15)", borderRadius: 99, overflow: "hidden" }}>
                  <div style={{ width: `${Math.max(3, marginPct)}%`, height: "100%", background: "linear-gradient(90deg, #06b6d4, #3b82f6)", borderRadius: 99 }} />
                </div>
              </div>
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-secondary)", marginBottom: 4 }}>
                  <span>Strategy Win-Rate Meter</span>
                  <span className="mono pos">{winPct}% Win</span>
                </div>
                <div style={{ height: 7, background: "rgba(148,163,184,0.15)", borderRadius: 99, overflow: "hidden" }}>
                  <div style={{ width: `${Math.max(3, winPct)}%`, height: "100%", background: "linear-gradient(90deg, #059669, #34d399)", borderRadius: 99 }} />
                </div>
              </div>
            </div>
          );
        })()}
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            Open Live Positions ({portfolio.open_positions.length})
          </div>
          <span className={`badge ${totalPnlPos ? "badge-green" : "badge-red"}`}>
            Net P&L: {totalPnlPos ? "▲ +" : "▼ "}₹{portfolio.total_pnl.toLocaleString("en-IN")}
          </span>
        </div>

        {portfolio.open_positions.length === 0 ? (
          <div style={{ padding: 20, textAlign: "center", color: "var(--text-muted)" }}>
            No open positions. Use the Order Ticket on the right or click "Execute Paper Trade" from any AI Blueprint.
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Side / Prod</th>
                  <th>Qty</th>
                  <th>Entry</th>
                  <th>Live LTP</th>
                  <th>SL / Target</th>
                  <th>MTM P&L</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {portfolio.open_positions.map((pos) => {
                  const isPos = pos.unrealized_pnl >= 0;
                  return (
                    <tr key={pos.id}>
                      <td>
                        <div
                          style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700, cursor: "pointer", color: "var(--cyan)" }}
                          onClick={() => onSelectStock(pos.symbol)}
                        >
                          <SymbolLogo symbol={pos.symbol} size={20} radius={5} />
                          <span>{pos.symbol}</span>
                        </div>
                      </td>
                      <td>
                        <span className={`badge ${pos.side === "LONG" ? "badge-green" : "badge-red"}`}>
                          {pos.side}
                        </span>{" "}
                        <span className="badge badge-muted">{pos.product}</span>
                      </td>
                      <td className="mono">{pos.qty}</td>
                      <td className="mono">{pos.entry_price}</td>
                      <td className="mono" style={{ fontWeight: 700 }}>{pos.ltp}</td>
                      <td className="mono" style={{ fontSize: 11 }}>
                        <span className="neg">SL {pos.stop_loss ?? "—"}</span> /{" "}
                        <span className="pos">T {pos.target_price ?? "—"}</span>
                      </td>
                      <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 800 }}>
                        {isPos ? "+" : ""}₹{pos.unrealized_pnl.toLocaleString("en-IN")} ({pos.pnl_pct}%)
                      </td>
                      <td>
                        <button className="btn btn-sell btn-sm" onClick={() => onClosePosition(pos.id)}>
                          <XCircle size={12} /> Exit Market
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">Trade Journal History ({portfolio.closed_trades.length})</div>
        </div>
        {portfolio.closed_trades.length === 0 ? (
          <div style={{ padding: 14, color: "var(--text-muted)", textAlign: "center" }}>
            Closed trades and auto-triggered SL/Target executions appear here.
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Side</th>
                  <th>Qty</th>
                  <th>Entry → Exit</th>
                  <th>Status</th>
                  <th>Realized P&L</th>
                  <th>Closed At</th>
                </tr>
              </thead>
              <tbody>
                {portfolio.closed_trades.map((tr) => {
                  const isPos = tr.realized_pnl >= 0;
                  return (
                    <tr key={tr.id}>
                      <td>
                        <div
                          style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700, cursor: "pointer" }}
                          onClick={() => onSelectStock?.(tr.symbol)}
                        >
                          <SymbolLogo symbol={tr.symbol} size={20} radius={5} />
                          <span>{tr.symbol}</span>
                        </div>
                      </td>
                      <td>
                        <span className={`badge ${tr.side === "LONG" ? "badge-green" : "badge-red"}`}>{tr.side}</span>
                      </td>
                      <td className="mono">{tr.qty}</td>
                      <td className="mono">{tr.entry_price} → {tr.exit_price}</td>
                      <td>
                        <span className={`badge ${tr.status === "TARGET_HIT" ? "badge-green" : tr.status === "SL_HIT" ? "badge-red" : "badge-muted"}`}>
                          {tr.status}
                        </span>
                      </td>
                      <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        {isPos ? "+" : ""}₹{tr.realized_pnl.toLocaleString("en-IN")}
                      </td>
                      <td style={{ fontSize: 11, color: "var(--text-muted)" }}>{tr.closed_at}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

import React from "react";
import { Briefcase, Download, RotateCcw, XCircle } from "lucide-react";
import SymbolLogo from "./SymbolLogo";

export default function PaperDesk({ portfolio, onClosePosition, onResetPortfolio, onSelectStock }) {
  if (!portfolio) return null;
  const totalPnlPos = portfolio.total_pnl >= 0;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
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
              {portfolio.unrealized_pnl >= 0 ? "+" : ""}₹{portfolio.unrealized_pnl.toLocaleString("en-IN")}
            </div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Realized P&L</div>
            <div className={`metric-val mono ${portfolio.realized_pnl >= 0 ? "pos" : "neg"}`}>
              {portfolio.realized_pnl >= 0 ? "+" : ""}₹{portfolio.realized_pnl.toLocaleString("en-IN")}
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
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 10 }}>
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
            Net P&L: {totalPnlPos ? "+" : ""}₹{portfolio.total_pnl.toLocaleString("en-IN")}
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

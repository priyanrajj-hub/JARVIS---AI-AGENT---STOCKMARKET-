import React from "react";
import { Radar, RefreshCw } from "lucide-react";
import Sparkline from "./Sparkline";

const FILTERS = [
  { id: "heavyweights", label: "Core 8 Sector Top-3 Heavyweights" },
  { id: "all", label: "Highest Conviction" },
  { id: "gainers", label: "Top Gainers (Longs)" },
  { id: "losers", label: "Top Losers (Shorts)" },
  { id: "volatility", label: "High Volatility (2-4%)" },
  { id: "open_eq", label: "Open = Low / Open = High" },
  { id: "nifty50", label: "Nifty 50 Liquid" },
];

export default function ScannerView({ items = [], filter, onFilterChange, onSelectStock, onRefresh, loading }) {
  return (
    <div className="card">
      <div className="card-header" style={{ flexWrap: "wrap" }}>
        <div>
          <div className="card-title">
            <Radar size={15} className="cyan" />
            Live Intraday Stock Selection Screener (130+ NSE Stocks)
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
            Filters high-liquidity, sector-aligned momentum stocks using Open=Low/High, Volatility Range, and Nifty alignment.
          </div>
        </div>
        <button className="btn btn-sm" onClick={onRefresh} disabled={loading}>
          <RefreshCw size={13} /> Rescan Live
        </button>
      </div>

      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 12 }}>
        {FILTERS.map((f) => (
          <button
            key={f.id}
            className={`chip ${filter === f.id ? "active" : ""}`}
            onClick={() => onFilterChange(f.id)}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div style={{ overflowX: "auto" }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Sector (Rank)</th>
              <th>LTP (₹)</th>
              <th>Chg %</th>
              <th>Day Range %</th>
              <th>Signals</th>
              <th>Trend</th>
              <th>Score</th>
              <th>Terminal</th>
            </tr>
          </thead>
          <tbody>
            {items.map((row) => {
              const isPos = row.pct_change >= 0;
              return (
                <tr key={row.symbol}>
                  <td>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <span style={{ fontWeight: 700 }}>{row.symbol.replace(".NS", "")}</span>
                      {row.nifty50 && <span className="badge badge-cyan" style={{ fontSize: 9 }}>N50</span>}
                    </div>
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{row.name}</div>
                  </td>
                  <td>
                    <div style={{ fontSize: 12 }}>{row.sector_name}</div>
                    <div style={{ fontSize: 10, color: row.sector_pct_change >= 0 ? "var(--green)" : "var(--red)" }}>
                      Rank #{row.sector_rank} ({row.sector_pct_change >= 0 ? "+" : ""}{row.sector_pct_change}%)
                    </div>
                  </td>
                  <td className="mono" style={{ fontWeight: 700 }}>
                    ₹{row.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </td>
                  <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                    {isPos ? "+" : ""}{row.pct_change.toFixed(2)}%
                  </td>
                  <td className="mono">{row.intraday_range_pct.toFixed(2)}%</td>
                  <td>
                    <span className={`badge ${isPos ? "badge-green" : "badge-red"}`} style={{ fontSize: 10 }}>
                      {row.tag}
                    </span>
                  </td>
                  <td>
                    <Sparkline data={row.sparkline} positive={isPos} />
                  </td>
                  <td className="mono" style={{ fontWeight: 800, color: row.score >= 75 ? "var(--cyan)" : "var(--text-primary)" }}>
                    {row.score}
                  </td>
                  <td>
                    <button className="btn btn-primary btn-sm" onClick={() => onSelectStock(row.symbol)}>
                      Trade / AI
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

import React, { useState } from "react";
import { Radar, RefreshCw, SlidersHorizontal } from "lucide-react";
import Sparkline from "./Sparkline";
import SymbolLogo from "./SymbolLogo";

const FILTERS = [
  { id: "heavyweights", label: "Core 8 Sector Top-3 Heavyweights" },
  { id: "all", label: "Highest Conviction" },
  { id: "gainers", label: "Top Gainers (Longs)" },
  { id: "losers", label: "Top Losers (Shorts)" },
  { id: "volatility", label: "High Volatility (2-4%)" },
  { id: "open_eq", label: "Open = Low / Open = High" },
  { id: "nifty50", label: "Nifty 50 Liquid" },
];

export default function ScannerView({ items = [], filter, onFilterChange, onCustomScan, onSelectStock, onRefresh, loading }) {
  const [minChg, setMinChg] = useState("");
  const [minRange, setMinRange] = useState("");
  const [bias, setBias] = useState("");

  const applyCustom = (e) => {
    e.preventDefault();
    onCustomScan?.({
      min_chg: minChg === "" ? null : Number(minChg),
      min_range: minRange === "" ? null : Number(minRange),
      bias: bias || null,
    });
  };

  return (
    <div className="card">
      <div className="card-header" style={{ flexWrap: "wrap" }}>
        <div>
          <div className="card-title">
            <Radar size={15} className="cyan" />
            Live Intraday Screener & Custom Scanner (130+ NSE Stocks)
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
            Filter live stocks by Video Heavyweights, Open=Low/High, Volatility %, or build custom scan rules.
          </div>
        </div>
        <button className="btn btn-sm" onClick={onRefresh} disabled={loading}>
          <RefreshCw size={13} /> Rescan Live
        </button>
      </div>

      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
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

      {/* Custom Screener Query Builder */}
      <form
        onSubmit={applyCustom}
        style={{
          display: "flex",
          gap: 8,
          flexWrap: "wrap",
          alignItems: "flex-end",
          background: "var(--bg-root)",
          border: "1px solid var(--border)",
          borderRadius: 8,
          padding: "8px 10px",
          marginBottom: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, fontWeight: 700, color: "var(--cyan)", alignSelf: "center" }}>
          <SlidersHorizontal size={13} /> Custom Screener:
        </div>
        <div>
          <div className="metric-label">Min |Move| %</div>
          <input
            type="number"
            step="0.2"
            placeholder="e.g. 1.0"
            className="input-field mono"
            style={{ width: 95 }}
            value={minChg}
            onChange={(e) => setMinChg(e.target.value)}
          />
        </div>
        <div>
          <div className="metric-label">Min Range %</div>
          <input
            type="number"
            step="0.2"
            placeholder="e.g. 2.0"
            className="input-field mono"
            style={{ width: 95 }}
            value={minRange}
            onChange={(e) => setMinRange(e.target.value)}
          />
        </div>
        <div>
          <div className="metric-label">Direction Bias</div>
          <select className="input-field" style={{ width: 120 }} value={bias} onChange={(e) => setBias(e.target.value)}>
            <option value="">All</option>
            <option value="BULLISH">Bullish Only</option>
            <option value="BEARISH">Bearish Only</option>
          </select>
        </div>
        <button type="submit" className="btn btn-primary btn-sm">Run Custom Screener</button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => {
            setMinChg("");
            setMinRange("");
            setBias("");
            onCustomScan?.({ min_chg: null, min_range: null, bias: null });
          }}
        >
          Clear
        </button>
      </form>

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
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <SymbolLogo symbol={row.symbol} name={row.name} size={24} />
                      <div>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span style={{ fontWeight: 700 }}>{row.symbol.replace(".NS", "")}</span>
                          {row.nifty50 && <span className="badge badge-cyan" style={{ fontSize: 9 }}>N50</span>}
                        </div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{row.name}</div>
                      </div>
                    </div>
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

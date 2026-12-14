import React, { useEffect, useState } from "react";
import { Globe, Radar, RefreshCw, SlidersHorizontal, TrendingUp } from "lucide-react";
import Sparkline from "./Sparkline";
import SymbolLogo from "./SymbolLogo";
import { apiJson } from "../hooks/useApi";

const OPP_FILTERS = [
  { id: "ALL", label: "All Opportunities" },
  { id: "BEST_BUY", label: "Best Buys (India & US)" },
  { id: "US", label: "US Screener (30 Leaders)" },
  { id: "52W_LOW_VALUE", label: "52-Week Low Value Radar" },
  { id: "MOMENTUM", label: "Live Intraday Momentum" },
  { id: "COMMODITY", label: "Commodities & Indices" },
];

const FILTERS = [
  { id: "heavyweights", label: "Core 8 Sector Top-3 Heavyweights" },
  { id: "all", label: "Highest Conviction" },
  { id: "gainers", label: "Top Gainers (Longs)" },
  { id: "losers", label: "Top Losers (Shorts)" },
  { id: "volatility", label: "High Volatility (2-4%)" },
  { id: "open_eq", label: "Open = Low / Open = High" },
  { id: "nifty50", label: "Nifty 50 Liquid" },
];

export default function ScannerView({ items = [], filter, onFilterChange, onCustomScan, onSelectStock, onPlaceOrder, onRefresh, loading }) {
  const [viewMode, setViewMode] = useState("opportunities"); // "opportunities" | "intraday"
  const [oppFilter, setOppFilter] = useState("ALL");
  const [oppItems, setOppItems] = useState([]);
  const [loadingOpp, setLoadingOpp] = useState(false);

  const [minChg, setMinChg] = useState("");
  const [minRange, setMinRange] = useState("");
  const [bias, setBias] = useState("");

  const loadOpportunities = async (force = false) => {
    setLoadingOpp(true);
    try {
      const d = await apiJson(`/api/scanner/opportunities?force=${force}`);
      if (d.items) setOppItems(d.items);
    } catch {
      // ignore
    } finally {
      setLoadingOpp(false);
    }
  };

  useEffect(() => {
    loadOpportunities(false);
  }, []);

  const filteredOpps = oppItems.filter((it) => {
    if (oppFilter === "ALL") return true;
    if (oppFilter === "US" || oppFilter === "COMMODITY") return it.region === oppFilter;
    return (it.tags || []).includes(oppFilter);
  });

  const applyCustom = (e) => {
    e.preventDefault();
    onCustomScan?.({
      min_chg: minChg === "" ? null : Number(minChg),
      min_range: minRange === "" ? null : Number(minRange),
      bias: bias || null,
    });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Mode Switcher */}
      <div className="card" style={{ padding: "10px 14px", display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button
            className={`btn btn-sm ${viewMode === "opportunities" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("opportunities")}
          >
            <Globe size={13} /> India &amp; US Screener · Best Buys · 52W Lows ({oppItems.length})
          </button>
          <button
            className={`btn btn-sm ${viewMode === "intraday" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("intraday")}
          >
            <Radar size={13} /> NSE Intraday Technical Scanner ({items.length})
          </button>
        </div>
        <button
          className="btn btn-sm"
          onClick={() => (viewMode === "opportunities" ? loadOpportunities(true) : onRefresh?.())}
          disabled={loading || loadingOpp}
        >
          <RefreshCw size={13} /> {loadingOpp ? "Scanning 52W..." : "Rescan Live"}
        </button>
      </div>

      {viewMode === "opportunities" ? (
        <div className="card">
          <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
            <div>
              <div className="card-title">
                <TrendingUp size={15} className="cyan" />
                Global India + US Best Buys, 52-Week Low Value Radar &amp; Live Momentum
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                Live 1-year 52W High/Low scan across Nifty 50, Top 30 US Mega-Caps, and Commodities (Gold, Silver, Crude).
              </div>
            </div>
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 12 }}>
            {OPP_FILTERS.map((f) => (
              <button
                key={f.id}
                className={`chip ${oppFilter === f.id ? "active" : ""}`}
                onClick={() => setOppFilter(f.id)}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Asset / Region</th>
                  <th>LTP</th>
                  <th>Chg %</th>
                  <th>52W Range (Low → High)</th>
                  <th>vs 52W Low</th>
                  <th>Score &amp; Verdict</th>
                  <th>Trend</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {filteredOpps.slice(0, 60).map((it) => {
                  const isPos = it.pct_change >= 0;
                  const currSym = it.currency === "USD" ? "$" : "₹";
                  const span52 = Math.max(0.01, it.high_52w - it.low_52w);
                  const pos52 = Math.max(2, Math.min(98, Math.round(((it.price - it.low_52w) / span52) * 100)));
                  const isLowOpp = (it.tags || []).includes("52W_LOW_VALUE");
                  return (
                    <tr key={it.symbol}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <SymbolLogo symbol={it.symbol} name={it.name} size={24} radius={6} />
                          <div>
                            <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                              <button
                                type="button"
                                onClick={() => onSelectStock?.(it.symbol)}
                                style={{
                                  background: "transparent",
                                  border: "none",
                                  padding: 0,
                                  fontWeight: 700,
                                  cursor: "pointer",
                                  color: "var(--cyan)",
                                  fontSize: "inherit",
                                }}
                              >
                                {it.symbol}
                              </button>
                              <span
                                className={`badge ${it.region === "US" ? "badge-cyan" : it.region === "COMMODITY" ? "badge-amber" : "badge-muted"}`}
                                style={{ fontSize: 8.5 }}
                              >
                                {it.region}
                              </span>
                            </div>
                            <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>{it.name}</div>
                          </div>
                        </div>
                      </td>
                      <td className="mono" style={{ fontWeight: 700 }}>{currSym}{it.price.toLocaleString("en-IN")}</td>
                      <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        {isPos ? "▲ +" : "▼ "}{it.pct_change.toFixed(2)}%
                      </td>
                      <td style={{ minWidth: 145 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 9.5, color: "var(--text-muted)" }}>
                          <span>{currSym}{it.low_52w.toLocaleString("en-IN")}</span>
                          <span>{currSym}{it.high_52w.toLocaleString("en-IN")}</span>
                        </div>
                        <div style={{ height: 5, background: "rgba(148,163,184,0.18)", borderRadius: 99, position: "relative", marginTop: 3 }}>
                          <div
                            style={{
                              position: "absolute",
                              left: `${pos52}%`,
                              top: -2,
                              width: 8,
                              height: 9,
                              borderRadius: 3,
                              background: isLowOpp ? "#f59e0b" : "#22d3ee",
                              transform: "translateX(-50%)",
                            }}
                          />
                        </div>
                      </td>
                      <td className={`mono ${isLowOpp ? "amber" : ""}`} style={{ fontSize: 11, fontWeight: 700 }}>
                        +{it.pct_from_52w_low}%
                      </td>
                      <td>
                        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                          <span
                            className={`badge ${
                              it.recommendation.includes("STRONG")
                                ? "badge-green"
                                : it.recommendation.includes("52W")
                                ? "badge-amber"
                                : "badge-cyan"
                            }`}
                            style={{ fontSize: 9, width: "fit-content" }}
                          >
                            {it.recommendation} ({it.score})
                          </span>
                        </div>
                      </td>
                      <td>
                        <Sparkline data={it.sparkline} positive={isPos} />
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: 4 }}>
                          <button className="btn btn-sm" onClick={() => onSelectStock?.(it.symbol)}>
                            Chart
                          </button>
                          {onPlaceOrder && (
                            <button
                              className="btn btn-primary btn-sm"
                              onClick={() =>
                                onPlaceOrder({
                                  symbol: it.symbol,
                                  side: "LONG",
                                  qty: 1,
                                  product: "MIS",
                                  notes: `Screener: ${it.recommendation}`,
                                })
                              }
                            >
                              Buy
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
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
            aria-label="Minimum absolute price move percent"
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
            aria-label="Minimum intraday range percent"
            className="input-field mono"
            style={{ width: 95 }}
            value={minRange}
            onChange={(e) => setMinRange(e.target.value)}
          />
        </div>
        <div>
          <div className="metric-label">Direction Bias</div>
          <select aria-label="Direction Bias" className="input-field" style={{ width: 120 }} value={bias} onChange={(e) => setBias(e.target.value)}>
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
      )}
    </div>
  );
}

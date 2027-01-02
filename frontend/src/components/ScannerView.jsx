import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Award, Bell, Flame, Globe, Radar, RefreshCw, Search, SlidersHorizontal, TrendingDown, TrendingUp, Zap } from "lucide-react";
import { apiJson, safeExternalUrl } from "../hooks/useApi";
import Sparkline from "./Sparkline";
import SymbolLogo from "./SymbolLogo";
import AccumulationRadarPanel from "./AccumulationRadarPanel";

const REGIONS = [
  { id: "ALL", label: "All Markets" },
  { id: "US", label: "US Stocks & ETFs" },
  { id: "INDIA", label: "India NSE" },
  { id: "COMMODITY", label: "Commodities" },
];

const CATEGORIES = [
  { id: "ALL", label: "All Signals" },
  { id: "BEST_BUY", label: "Best Buy" },
  { id: "BREAKOUT", label: "Breakout" },
  { id: "MOMENTUM", label: "Momentum" },
  { id: "52W_LOW_VALUE", label: "52W Low Value" },
  { id: "PE_VALUE", label: "P/E Value" },
  { id: "CONSIDER", label: "Consider" },
];

const SORT_OPTIONS = [
  { id: "score", label: "Highest Potential Score" },
  { id: "fwd_pe_low", label: "Lowest Forward P/E" },
  { id: "pe_low", label: "Lowest Trailing P/E" },
  { id: "pe_compression", label: "Best P/E Compression %" },
  { id: "momentum", label: "Top Momentum %" },
  { id: "low52", label: "Nearest 52W Low" },
  { id: "rvol", label: "Highest Relative Vol" },
  { id: "mcap", label: "Largest Market Cap" },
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

function fmtMcap(v, curr = "USD") {
  if (!v) return "—";
  if (curr === "INR") return `₹${(v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 0 })}Cr`;
  if (v >= 1e12) return `$${(v / 1e12).toFixed(2)}T`;
  if (v >= 1e9) return `$${(v / 1e9).toFixed(1)}B`;
  return `$${(v / 1e6).toFixed(0)}M`;
}

function tierBadgeClass(tier) {
  if (tier === "UNDERVALUED") return "badge-green";
  if (tier === "ATTRACTIVE") return "badge-cyan";
  if (tier === "FAIR") return "badge-muted";
  if (tier === "GROWTH PREMIUM") return "badge-amber";
  if (tier === "EXPENSIVE") return "badge-red";
  return "badge-muted";
}

function recBadgeClass(rec = "") {
  if (rec.includes("STRONG") || rec === "BEST BUY") return "badge-green";
  if (rec.includes("BREAKOUT")) return "badge-cyan";
  if (rec.includes("MOMENTUM")) return "badge-purple";
  if (rec.includes("52W") || rec === "CONSIDER") return "badge-amber";
  if (rec.includes("AVOID")) return "badge-red";
  return "badge-muted";
}

export default function ScannerView({
  items = [],
  filter,
  onFilterChange,
  onCustomScan,
  onSelectStock,
  onPlaceOrder,
  onQuickAlert,
  onRefresh,
  loading,
  initialRegion = "ALL",
}) {
  const [viewMode, setViewMode] = useState("accumulation"); // "accumulation" | "opportunities" | "tickertape" | "intraday"
  const [ttRes, setTtRes] = useState(null);
  const [ttLoading, setTtLoading] = useState(false);
  const [ttSort, setTtSort] = useState("mrktCapf");
  const [ttMaxPe, setTtMaxPe] = useState("");
  const [ttMinRoe, setTtMinRoe] = useState("");
  const [ttMinMcap, setTtMinMcap] = useState("5000");
  const [ttQ, setTtQ] = useState("");
  const [ttRegion, setTtRegion] = useState("IN");
  const [usScrRes, setUsScrRes] = useState(null);
  const [usScrSort, setUsScrSort] = useState("mcap");
  const [usScrMinMcapB, setUsScrMinMcapB] = useState("10");
  const [usScrMaxPe, setUsScrMaxPe] = useState("");
  const [usScrMaxFwdPe, setUsScrMaxFwdPe] = useState("");
  const [region, setRegion] = useState(initialRegion);
  const [category, setCategory] = useState("ALL");
  const [sector, setSector] = useState("ALL");
  const [sortBy, setSortBy] = useState("score");
  const [maxPe, setMaxPe] = useState("");
  const [maxFwdPe, setMaxFwdPe] = useState("");
  const [minRvol, setMinRvol] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [visibleLimit, setVisibleLimit] = useState(80);

  const [screenerRes, setScreenerRes] = useState(null);
  const [loadingOpp, setLoadingOpp] = useState(false);

  // Intraday NSE filter state
  const [minChg, setMinChg] = useState("");
  const [minRange, setMinRange] = useState("");
  const [bias, setBias] = useState("");

  useEffect(() => {
    setRegion(initialRegion);
  }, [initialRegion]);

  const loadFullScreener = useCallback(async (reg = region, force = false) => {
    setLoadingOpp(true);
    try {
      const params = new URLSearchParams({
        region: reg,
        limit: "500",
        force: String(force),
      });
      const d = await apiJson(`/api/screener/full?${params.toString()}`);
      if (d?.items) setScreenerRes(d);
    } catch {
      // ignore transient error
    } finally {
      setLoadingOpp(false);
    }
  }, [region]);

  useEffect(() => {
    loadFullScreener(region, false);
  }, [region, loadFullScreener]);

  const loadTickertapeScreener = useCallback(async (sort = ttSort, peMax = ttMaxPe, roeMin = ttMinRoe, mcapMin = ttMinMcap) => {
    setTtLoading(true);
    try {
      const p = new URLSearchParams({ sort_by: sort, count: "100" });
      if (peMax !== "") p.set("max_pe", peMax);
      if (roeMin !== "") p.set("min_roe", roeMin);
      if (mcapMin !== "") p.set("min_mcap", mcapMin);
      const d = await apiJson(`/api/tickertape/screener?${p.toString()}`);
      if (d) setTtRes(d);
    } catch {
      // ignore transient error
    } finally {
      setTtLoading(false);
    }
  }, [ttSort, ttMaxPe, ttMinRoe, ttMinMcap]);

  const loadUsRatioScreener = useCallback(async (sort = usScrSort, mcapB = usScrMinMcapB, peMax = usScrMaxPe, fwdMax = usScrMaxFwdPe) => {
    setTtLoading(true);
    try {
      const p = new URLSearchParams({ sort_by: sort, count: "120" });
      if (mcapB !== "") p.set("min_mcap_b", mcapB);
      if (peMax !== "") p.set("max_pe", peMax);
      if (fwdMax !== "") p.set("max_fwd_pe", fwdMax);
      const d = await apiJson(`/api/us/screener?${p.toString()}`);
      if (d) setUsScrRes(d);
    } catch {
      // ignore transient error
    } finally {
      setTtLoading(false);
    }
  }, [usScrSort, usScrMinMcapB, usScrMaxPe, usScrMaxFwdPe]);

  useEffect(() => {
    if (viewMode === "tickertape" && ttRegion === "IN" && !ttRes) {
      loadTickertapeScreener();
    } else if (viewMode === "tickertape" && ttRegion === "US" && !usScrRes) {
      loadUsRatioScreener();
    }
  }, [viewMode, ttRegion, ttRes, usScrRes, loadTickertapeScreener, loadUsRatioScreener]);

  const allOppItems = screenerRes?.items || [];
  const summary = screenerRes?.summary || {};
  const topPicks = screenerRes?.top_picks || {};
  const sectors = screenerRes?.sectors || [];

  const filteredOpps = useMemo(() => {
    const ql = searchQ.trim().toLowerCase();
    const maxPeNum = maxPe === "" ? null : Number(maxPe);
    const maxFwdNum = maxFwdPe === "" ? null : Number(maxFwdPe);
    const minRvolNum = minRvol === "" ? null : Number(minRvol);

    const out = allOppItems.filter((it) => {
      if (category !== "ALL" && !(it.tags || []).includes(category)) return false;
      if (sector !== "ALL" && it.sector !== sector) return false;
      if (maxPeNum != null && (it.trailing_pe == null || it.trailing_pe <= 0 || it.trailing_pe > maxPeNum)) return false;
      if (maxFwdNum != null && (it.forward_pe == null || it.forward_pe <= 0 || it.forward_pe > maxFwdNum)) return false;
      if (minRvolNum != null && (it.rvol == null || it.rvol < minRvolNum)) return false;
      if (ql && !it.symbol.toLowerCase().includes(ql) && !it.name.toLowerCase().includes(ql) && !it.sector.toLowerCase().includes(ql)) {
        return false;
      }
      return true;
    });

    const sortKey = {
      score: (x) => x.score,
      pe_low: (x) => -(x.trailing_pe && x.trailing_pe > 0 ? x.trailing_pe : 9999),
      fwd_pe_low: (x) => -(x.forward_pe && x.forward_pe > 0 ? x.forward_pe : 9999),
      pe_compression: (x) => (x.pe_compression_pct != null ? x.pe_compression_pct : -999),
      momentum: (x) => x.pct_change,
      low52: (x) => -x.pct_from_52w_low,
      rvol: (x) => x.rvol || 0,
      mcap: (x) => x.market_cap || 0,
    }[sortBy] || ((x) => x.score);

    out.sort((a, b) => sortKey(b) - sortKey(a));
    return out;
  }, [allOppItems, category, sector, maxPe, maxFwdPe, minRvol, searchQ, sortBy]);

  const applyCustom = (e) => {
    e.preventDefault();
    onCustomScan?.({
      min_chg: minChg === "" ? null : Number(minChg),
      min_range: minRange === "" ? null : Number(minRange),
      bias: bias || null,
    });
  };

  const spotlights = [
    { id: "BEST_BUY", title: "Best Buy Picks", icon: Award, color: "var(--green)", count: summary.best_buy_count || 0, list: (topPicks.best_buy || []).slice(0, 3) },
    { id: "BREAKOUT", title: "Breakout Setups", icon: Zap, color: "var(--cyan)", count: summary.breakout_count || 0, list: (topPicks.breakout || []).slice(0, 3) },
    { id: "MOMENTUM", title: "Momentum Leaders", icon: Flame, color: "#a78bfa", count: summary.momentum_count || 0, list: (topPicks.momentum || []).slice(0, 3) },
    { id: "52W_LOW_VALUE", title: "52W Low Value", icon: TrendingDown, color: "var(--amber)", count: summary.low52_count || 0, list: (topPicks.low52 || []).slice(0, 3) },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Mode Switcher */}
      <div className="card" style={{ padding: "10px 14px", display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button
            className={`btn btn-sm ${viewMode === "accumulation" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("accumulation")}
          >
            <TrendingDown size={13} /> 52W Low &amp; Bounce (IN + US + ETFs)
          </button>
          <button
            className={`btn btn-sm ${viewMode === "opportunities" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("opportunities")}
          >
            <Globe size={13} /> P/E Potential &amp; Recommendations ({allOppItems.length})
          </button>
          <button
            className={`btn btn-sm ${viewMode === "tickertape" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("tickertape")}
          >
            <Award size={13} /> Ratios Screener ({ttRegion === "US" ? (usScrRes?.count ?? "US") : (ttRes?.count ?? "IN")})
          </button>
          <button
            className={`btn btn-sm ${viewMode === "intraday" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("intraday")}
          >
            <Radar size={13} /> NSE Intraday Technical Scanner ({items.length})
          </button>
        </div>
        {viewMode !== "accumulation" && (
          <button
            className="btn btn-sm"
            onClick={() =>
              viewMode === "opportunities"
                ? loadFullScreener(region, true)
                : viewMode === "tickertape"
                ? (ttRegion === "US"
                  ? loadUsRatioScreener(usScrSort, usScrMinMcapB, usScrMaxPe, usScrMaxFwdPe)
                  : loadTickertapeScreener(ttSort, ttMaxPe, ttMinRoe, ttMinMcap))
                : onRefresh?.()
            }
            disabled={loading || loadingOpp || ttLoading}
          >
            <RefreshCw size={13} /> {loadingOpp || ttLoading ? "Scanning..." : "Rescan Live"}
          </button>
        )}
      </div>

      {viewMode === "accumulation" ? (
        <AccumulationRadarPanel onSelectStock={onSelectStock} onQuickAlert={onQuickAlert} />
      ) : viewMode === "opportunities" ? (
        <>
          {/* 4 Recommendation Spotlight Cards */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10 }}>
            {spotlights.map((sp) => {
              const Icon = sp.icon;
              const isSelected = category === sp.id;
              return (
                <div
                  key={sp.id}
                  className="card"
                  style={{
                    padding: "10px 12px",
                    cursor: "pointer",
                    borderColor: isSelected ? sp.color : "var(--border)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 6,
                  }}
                  onClick={() => setCategory(isSelected ? "ALL" : sp.id)}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 800, fontSize: 12, color: sp.color }}>
                      <Icon size={14} /> {sp.title}
                    </span>
                    <span className="badge badge-muted mono" style={{ fontSize: 10 }}>{sp.count}</span>
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    {sp.list.length === 0 ? (
                      <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{loadingOpp ? "Loading..." : "Scanning live data"}</span>
                    ) : (
                      sp.list.map((it) => {
                        const c = it.currency === "USD" ? "$" : "₹";
                        return (
                          <div
                            key={it.symbol}
                            style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 11, gap: 6 }}
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectStock?.(it.symbol);
                            }}
                          >
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 5, fontWeight: 700, minWidth: 0 }}>
                              <SymbolLogo symbol={it.symbol} name={it.name} size={16} radius={4} />
                              <span style={{ color: "var(--text-primary)" }}>{it.symbol.replace(".NS", "")}</span>
                              {it.forward_pe != null && (
                                <span style={{ fontSize: 9.5, color: "var(--text-muted)" }}>F/PE {it.forward_pe}</span>
                              )}
                            </span>
                            <span className={`mono ${it.pct_change >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 700, fontSize: 10.5 }}>
                              {c}{it.price} ({it.pct_change >= 0 ? "+" : ""}{it.pct_change}%)
                            </span>
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <div className="card">
            <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
              <div>
                <div className="card-title">
                  <TrendingUp size={15} className="cyan" />
                  Global P/E, Valuation Potential, Breakout, Momentum &amp; 52W Low Screener
                </div>
                <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                  Live Yahoo Finance institutional data across {summary.us_count ?? 254} US stocks/ETFs + {summary.india_count ?? 131} India NSE equities ({screenerRes?.universe_counts?.total_catalog ?? 396} catalog).
                </div>
              </div>
              <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                {REGIONS.map((r) => (
                  <button
                    key={r.id}
                    className={`chip ${region === r.id ? "active" : ""}`}
                    onClick={() => {
                      setRegion(r.id);
                      setSector("ALL");
                      setVisibleLimit(80);
                    }}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Recommendation Category Chips */}
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
              {CATEGORIES.map((c) => {
                const cnt =
                  c.id === "ALL"
                    ? allOppItems.length
                    : c.id === "BEST_BUY"
                    ? summary.best_buy_count
                    : c.id === "BREAKOUT"
                    ? summary.breakout_count
                    : c.id === "MOMENTUM"
                    ? summary.momentum_count
                    : c.id === "52W_LOW_VALUE"
                    ? summary.low52_count
                    : c.id === "PE_VALUE"
                    ? summary.pe_value_count
                    : summary.consider_count;
                return (
                  <button
                    key={c.id}
                    className={`chip ${category === c.id ? "active" : ""}`}
                    onClick={() => setCategory(c.id)}
                  >
                    {c.label} {cnt != null ? `(${cnt})` : ""}
                  </button>
                );
              })}
            </div>

            {/* Multi-Factor P/E & Potential Filter Bar */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(125px, 1fr))",
                gap: 8,
                background: "var(--bg-root)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: "9px 10px",
                marginBottom: 12,
                alignItems: "end",
              }}
            >
              <div>
                <label htmlFor="scr-q" className="metric-label">Filter Ticker / Name</label>
                <div style={{ position: "relative" }}>
                  <Search size={12} style={{ position: "absolute", left: 7, top: 8, color: "var(--text-muted)" }} />
                  <input
                    id="scr-q"
                    className="input-field"
                    style={{ paddingLeft: 24, width: "100%" }}
                    placeholder="NVDA, TCS, AI..."
                    value={searchQ}
                    onChange={(e) => setSearchQ(e.target.value)}
                  />
                </div>
              </div>
              <div>
                <label htmlFor="scr-sec" className="metric-label">Sector</label>
                <select id="scr-sec" className="input-field" style={{ width: "100%" }} value={sector} onChange={(e) => setSector(e.target.value)}>
                  <option value="ALL">All Sectors</option>
                  {sectors.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="scr-pe" className="metric-label">Max P/E (TTM)</label>
                <input
                  id="scr-pe"
                  type="number"
                  step="1"
                  min="1"
                  className="input-field mono"
                  style={{ width: "100%" }}
                  placeholder="e.g. 25"
                  value={maxPe}
                  onChange={(e) => setMaxPe(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="scr-fpe" className="metric-label">Max Fwd P/E</label>
                <input
                  id="scr-fpe"
                  type="number"
                  step="1"
                  min="1"
                  className="input-field mono"
                  style={{ width: "100%" }}
                  placeholder="e.g. 20"
                  value={maxFwdPe}
                  onChange={(e) => setMaxFwdPe(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="scr-rvol" className="metric-label">Min RVOL (x)</label>
                <input
                  id="scr-rvol"
                  type="number"
                  step="0.1"
                  min="0"
                  className="input-field mono"
                  style={{ width: "100%" }}
                  placeholder="e.g. 1.2"
                  value={minRvol}
                  onChange={(e) => setMinRvol(e.target.value)}
                />
              </div>
              <div style={{ minWidth: 165 }}>
                <label htmlFor="scr-sort" className="metric-label">Sort By</label>
                <select id="scr-sort" name="sort_by" className="input-field" style={{ width: "100%" }} value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
                  {SORT_OPTIONS.map((o) => (
                    <option key={o.id} value={o.id}>{o.label}</option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                className="btn btn-sm"
                style={{ height: 31 }}
                onClick={() => {
                  setCategory("ALL");
                  setSector("ALL");
                  setMaxPe("");
                  setMaxFwdPe("");
                  setMinRvol("");
                  setSearchQ("");
                  setSortBy("score");
                }}
              >
                Reset
              </button>
            </div>

            <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 8 }}>
              Showing <strong className="mono">{Math.min(visibleLimit, filteredOpps.length)}</strong> of <strong className="mono">{filteredOpps.length}</strong> matched stocks
            </div>

            <div style={{ overflowX: "auto", scrollbarWidth: "thin" }}>
              <table className="data-table compact">
                <thead>
                  <tr>
                    <th>Asset / Sector</th>
                    <th>Price / Chg%</th>
                    <th>P/E · Fwd P/E</th>
                    <th>MCap · P/B</th>
                    <th>DMA Trend / RVOL</th>
                    <th>52W Range</th>
                    <th>Analyst</th>
                    <th>Verdict &amp; Reasons</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredOpps.slice(0, visibleLimit).map((it) => {
                    const isPos = it.pct_change >= 0;
                    const currSym = it.currency === "USD" ? "$" : "₹";
                    const pos52 = Math.max(2, Math.min(98, Math.round(it.pos_52w_pct ?? 50)));
                    const isLowOpp = (it.tags || []).includes("52W_LOW_VALUE");
                    return (
                      <tr key={it.symbol}>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <SymbolLogo symbol={it.symbol} name={it.name} size={24} radius={6} />
                            <div>
                              <div style={{ display: "flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
                                <button
                                  type="button"
                                  style={{ background: "none", border: "none", padding: 0, cursor: "pointer", color: "var(--cyan)", fontWeight: 800 }}
                                  onClick={() => onSelectStock?.(it.symbol)}
                                >
                                  {it.symbol}
                                </button>
                                <span
                                  className={`badge ${it.region === "US" ? "badge-cyan" : it.region === "COMMODITY" ? "badge-amber" : "badge-muted"}`}
                                  style={{ fontSize: 8 }}
                                >
                                  {it.region}
                                </span>
                              </div>
                              <div style={{ fontSize: 10, color: "var(--text-muted)", maxWidth: 130, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{it.name} · {it.sector}</div>
                            </div>
                          </div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap" }}>
                          <div style={{ fontWeight: 700 }}>{currSym}{it.price.toLocaleString("en-US", { minimumFractionDigits: 2 })}</div>
                          <div className={isPos ? "pos" : "neg"} style={{ fontSize: 10.5, fontWeight: 700 }}>
                            {isPos ? "+" : ""}{it.pct_change.toFixed(2)}%
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: 11, whiteSpace: "nowrap" }}>
                          <div>
                            {it.trailing_pe != null ? it.trailing_pe.toFixed(1) : "—"}
                            <span style={{ color: "var(--text-muted)" }}> / </span>
                            <strong style={{ color: "var(--cyan)" }}>{it.forward_pe != null ? it.forward_pe.toFixed(1) : "—"}</strong>
                          </div>
                          <div style={{ display: "flex", gap: 4, alignItems: "center", marginTop: 2 }}>
                            <span className={`badge ${tierBadgeClass(it.valuation_tier)}`} style={{ fontSize: 8 }}>
                              {it.valuation_tier}
                            </span>
                            {it.pe_compression_pct != null && it.pe_compression_pct > 5 && (
                              <span className="pos" style={{ fontSize: 9.5 }}>-{it.pe_compression_pct}%</span>
                            )}
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: 10.5, whiteSpace: "nowrap" }}>
                          <div>{fmtMcap(it.market_cap, it.currency)}</div>
                          <div style={{ color: "var(--text-muted)" }}>
                            P/B {it.price_to_book != null ? it.price_to_book.toFixed(1) : "—"}
                            {it.dividend_yield_pct ? ` · Div ${it.dividend_yield_pct}%` : ""}
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: 10, whiteSpace: "nowrap" }}>
                          <div style={{ display: "flex", gap: 3, flexWrap: "wrap" }}>
                            {it.above_50dma != null && (
                              <span className={`badge ${it.above_50dma ? "badge-green" : "badge-red"}`} style={{ fontSize: 8 }}>
                                50D {it.above_50dma ? "↑" : "↓"}
                              </span>
                            )}
                            {it.above_200dma != null && (
                              <span className={`badge ${it.above_200dma ? "badge-green" : "badge-red"}`} style={{ fontSize: 8 }}>
                                200D {it.above_200dma ? "↑" : "↓"}
                              </span>
                            )}
                            {it.golden_cross && <span className="badge badge-amber" style={{ fontSize: 8 }}>GX</span>}
                          </div>
                          <div style={{ color: it.rvol >= 1.3 ? "var(--cyan)" : "var(--text-muted)", marginTop: 2 }}>
                            RVOL {it.rvol != null ? `${it.rvol.toFixed(2)}x` : "—"}
                          </div>
                        </td>
                        <td style={{ minWidth: 96 }}>
                          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 9, color: "var(--text-muted)" }}>
                            <span>{currSym}{it.low_52w.toLocaleString("en-US")}</span>
                            <span>{currSym}{it.high_52w.toLocaleString("en-US")}</span>
                          </div>
                          <div style={{ height: 5, background: "rgba(148,163,184,0.2)", borderRadius: 99, position: "relative", marginTop: 3 }}>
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
                          <div style={{ fontSize: 9, color: isLowOpp ? "var(--amber)" : "var(--text-muted)", marginTop: 2 }}>
                            +{it.pct_from_52w_low}% low · {it.pct_from_52w_high}% high
                          </div>
                        </td>
                        <td style={{ fontSize: 10, color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
                          {it.analyst_rating || "—"}
                        </td>
                        <td style={{ maxWidth: 145 }}>
                          <span className={`badge ${recBadgeClass(it.recommendation)}`} style={{ fontSize: 8.5 }}>
                            {it.recommendation} ({it.score})
                          </span>
                          {(it.reasons || []).length > 0 && (
                            <div style={{ fontSize: 9.5, color: "var(--text-muted)", marginTop: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={it.reasons.join(" · ")}>
                              {it.reasons.slice(0, 2).join(" · ")}
                            </div>
                          )}
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: 4 }}>
                            <button className="btn btn-sm" onClick={() => onSelectStock?.(it.symbol)}>Chart</button>
                            {onQuickAlert && (
                              <button
                                className="btn btn-sm"
                                title={`Set price alert for ${it.symbol}`}
                                aria-label={`Set price alert for ${it.symbol}`}
                                onClick={() => onQuickAlert(it.symbol, it.price, it.currency, it.name)}
                              >
                                <Bell size={11} className="amber" />
                              </button>
                            )}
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

            {filteredOpps.length > visibleLimit && (
              <div style={{ display: "flex", justifyContent: "center", marginTop: 12 }}>
                <button className="btn btn-sm" onClick={() => setVisibleLimit((n) => n + 100)}>
                  Load More Stocks ({filteredOpps.length - visibleLimit} remaining)
                </button>
              </div>
            )}
          </div>
        </>
      ) : viewMode === "tickertape" ? (
        <div className="card">
          <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
            <div>
              <div className="card-title">
                <Award size={15} className="cyan" />
                {ttRegion === "US"
                  ? "US Wall St. Ratios Screener (P/E · Fwd P/E · Compression · P/B · Div · 52W)"
                  : "Tickertape Live NSE Screener (P/E · P/B · ROE · EPS Growth · Div Yield · 52W)"}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                {ttRegion === "US" ? (
                  <>Source: <strong style={{ color: "var(--cyan)" }}>{usScrRes?.source || "Yahoo Finance Live US Screener"}</strong></>
                ) : (
                  <>
                    Source: <strong style={{ color: ttRes?.fallback_used ? "var(--amber)" : "var(--cyan)" }}>{ttRes?.source || "Tickertape Live Screener API"}</strong>
                    {ttRes?.note ? ` · ${ttRes.note}` : " — live institutional NSE valuation & profitability ratios."}
                  </>
                )}
              </div>
            </div>
            <div style={{ display: "flex", gap: 5, alignItems: "center" }}>
              <button type="button" className={`chip ${ttRegion === "IN" ? "active" : ""}`} onClick={() => setTtRegion("IN")}>
                India (Tickertape)
              </button>
              <button type="button" className={`chip ${ttRegion === "US" ? "active" : ""}`} onClick={() => setTtRegion("US")}>
                US (Wall St. Ratios)
              </button>
              {ttRegion === "IN" && ttRes?.fallback_used && (
                <span className="badge badge-amber" style={{ fontSize: 9.5 }}>Fallback Active</span>
              )}
            </div>
          </div>

          {ttRegion === "US" ? (
            <>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  loadUsRatioScreener(usScrSort, usScrMinMcapB, usScrMaxPe, usScrMaxFwdPe);
                }}
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(135px, 1fr))",
                  gap: 8,
                  background: "var(--bg-root)",
                  border: "1px solid var(--border)",
                  borderRadius: 8,
                  padding: "9px 10px",
                  marginBottom: 12,
                  alignItems: "end",
                }}
              >
                <div>
                  <label htmlFor="us-tt-q" className="metric-label">Filter Ticker / Name</label>
                  <input id="us-tt-q" name="us_tt_q" className="input-field" placeholder="NVDA, AAPL, JPM..." value={ttQ} onChange={(e) => setTtQ(e.target.value)} />
                </div>
                <div>
                  <label htmlFor="us-tt-sort" className="metric-label">Sort By</label>
                  <select id="us-tt-sort" name="us_tt_sort" className="input-field" value={usScrSort} onChange={(e) => { setUsScrSort(e.target.value); loadUsRatioScreener(e.target.value, usScrMinMcapB, usScrMaxPe, usScrMaxFwdPe); }}>
                    <option value="mcap">Largest Market Cap</option>
                    <option value="fwd_pe_low">Lowest Fwd P/E</option>
                    <option value="pe_low">Lowest TTM P/E</option>
                    <option value="pe_compression">Best P/E Compression %</option>
                    <option value="div_yield">Highest Dividend Yield</option>
                    <option value="pr1d">Top 1D Gainers</option>
                    <option value="52w_low">Nearest 52W Low</option>
                    <option value="score">Highest AI Score</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="us-tt-mcap" className="metric-label">Min MCap ($B)</label>
                  <select id="us-tt-mcap" name="us_tt_mcap" className="input-field" value={usScrMinMcapB} onChange={(e) => { setUsScrMinMcapB(e.target.value); loadUsRatioScreener(usScrSort, e.target.value, usScrMaxPe, usScrMaxFwdPe); }}>
                    <option value="">All Caps</option>
                    <option value="1">&ge; $1B</option>
                    <option value="10">&ge; $10B</option>
                    <option value="50">&ge; $50B</option>
                    <option value="100">&ge; $100B</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="us-tt-pe" className="metric-label">Max P/E</label>
                  <input id="us-tt-pe" name="us_tt_pe" type="number" step="1" min="1" className="input-field mono" placeholder="e.g. 30" value={usScrMaxPe} onChange={(e) => setUsScrMaxPe(e.target.value)} />
                </div>
                <div>
                  <label htmlFor="us-tt-fpe" className="metric-label">Max Fwd P/E</label>
                  <input id="us-tt-fpe" name="us_tt_fpe" type="number" step="1" min="1" className="input-field mono" placeholder="e.g. 22" value={usScrMaxFwdPe} onChange={(e) => setUsScrMaxFwdPe(e.target.value)} />
                </div>
                <button type="submit" className="btn btn-primary btn-sm" style={{ height: 31 }} disabled={ttLoading}>
                  {ttLoading ? "Querying..." : "Apply US Filter"}
                </button>
              </form>

              <div style={{ overflowX: "auto" }}>
                <table className="data-table compact">
                  <thead>
                    <tr>
                      <th>Stock</th>
                      <th>Sector</th>
                      <th>Price ($)</th>
                      <th>1D %</th>
                      <th>MCap ($B)</th>
                      <th>P/E · Fwd</th>
                      <th>Comp %</th>
                      <th>P/B</th>
                      <th>Div %</th>
                      <th>From 52W Low</th>
                      <th>Signal</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(usScrRes?.items || [])
                      .filter((it) => {
                        const ql = ttQ.trim().toLowerCase();
                        if (!ql) return true;
                        return it.ticker.toLowerCase().includes(ql) || it.name.toLowerCase().includes(ql) || it.sector.toLowerCase().includes(ql);
                      })
                      .map((it) => {
                        const pos = (it.pct_change ?? 0) >= 0;
                        return (
                          <tr key={it.symbol}>
                            <td>
                              <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                                <SymbolLogo symbol={it.symbol} name={it.name} size={22} radius={5} />
                                <div>
                                  <button type="button" style={{ background: "none", border: "none", padding: 0, color: "var(--cyan)", fontWeight: 700, cursor: "pointer" }} onClick={() => onSelectStock?.(it.symbol)}>
                                    {it.ticker}
                                  </button>
                                  <div style={{ fontSize: 10, color: "var(--text-muted)", maxWidth: 130, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{it.name}</div>
                                </div>
                              </div>
                            </td>
                            <td style={{ fontSize: 10.5 }}>{it.sector}</td>
                            <td className="mono" style={{ fontWeight: 700 }}>{it.price != null ? `$${Number(it.price).toFixed(2)}` : "—"}</td>
                            <td className={`mono ${pos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>{it.pct_change != null ? `${pos ? "+" : ""}${it.pct_change}%` : "—"}</td>
                            <td className="mono">{it.market_cap_b != null ? (it.market_cap_b >= 1000 ? `$${(it.market_cap_b / 1000).toFixed(2)}T` : `$${it.market_cap_b}B`) : "—"}</td>
                            <td className="mono">{it.pe ?? "—"} / <strong className="cyan">{it.forward_pe ?? "—"}</strong></td>
                            <td className={`mono ${(it.pe_compression_pct ?? 0) > 0 ? "pos" : "neg"}`}>{it.pe_compression_pct != null ? `${it.pe_compression_pct}%` : "—"}</td>
                            <td className="mono">{it.pb ?? "—"}</td>
                            <td className="mono">{it.div_yield_pct != null ? `${it.div_yield_pct}%` : "—"}</td>
                            <td className="mono">{it.pct_from_52w_low != null ? `+${it.pct_from_52w_low}%` : "—"}</td>
                            <td>
                              <span className={`badge ${recBadgeClass(it.recommendation)}`} style={{ fontSize: 8.5 }}>{it.recommendation}</span>
                            </td>
                            <td>
                              <div style={{ display: "flex", gap: 4 }}>
                                <button className="btn btn-sm" onClick={() => onSelectStock?.(it.symbol)}>Chart</button>
                                {onQuickAlert && it.price != null && (
                                  <button className="btn btn-sm" aria-label={`Set alert for ${it.symbol}`} onClick={() => onQuickAlert(it.symbol, it.price, "USD", it.name)}>
                                    <Bell size={11} className="amber" />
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
            </>
          ) : (
          <>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              loadTickertapeScreener(ttSort, ttMaxPe, ttMinRoe, ttMinMcap);
            }}
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(135px, 1fr))",
              gap: 8,
              background: "var(--bg-root)",
              border: "1px solid var(--border)",
              borderRadius: 8,
              padding: "9px 10px",
              marginBottom: 12,
              alignItems: "end",
            }}
          >
            <div>
              <label htmlFor="tt-q" className="metric-label">Filter Ticker / Name</label>
              <input id="tt-q" className="input-field" style={{ width: "100%" }} placeholder="RELIANCE, TCS..." value={ttQ} onChange={(e) => setTtQ(e.target.value)} />
            </div>
            <div>
              <label htmlFor="tt-sort" className="metric-label">Sort By</label>
              <select id="tt-sort" className="input-field" style={{ width: "100%" }} value={ttSort} onChange={(e) => { setTtSort(e.target.value); loadTickertapeScreener(e.target.value, ttMaxPe, ttMinRoe, ttMinMcap); }}>
                <option value="mrktCapf">Largest Market Cap</option>
                <option value="pe_low">Lowest P/E</option>
                <option value="roe">Highest ROE %</option>
                <option value="epsg">Highest EPS Growth %</option>
                <option value="divDps">Highest Dividend Yield</option>
                <option value="pr1d">Top 1D Gainers</option>
                <option value="52w_low">Biggest 52W Pullback</option>
                <option value="52w_high">Top 52W Performers</option>
              </select>
            </div>
            <div>
              <label htmlFor="tt-mcap" className="metric-label">Min MCap (Cr)</label>
              <select id="tt-mcap" className="input-field" style={{ width: "100%" }} value={ttMinMcap} onChange={(e) => { setTtMinMcap(e.target.value); loadTickertapeScreener(ttSort, ttMaxPe, ttMinRoe, e.target.value); }}>
                <option value="">All Caps</option>
                <option value="500">&ge; ₹500 Cr</option>
                <option value="5000">&ge; ₹5,000 Cr</option>
                <option value="25000">&ge; ₹25,000 Cr</option>
                <option value="100000">&ge; ₹1 Lakh Cr</option>
              </select>
            </div>
            <div>
              <label htmlFor="tt-pe" className="metric-label">Max P/E</label>
              <input id="tt-pe" type="number" step="1" min="1" className="input-field mono" style={{ width: "100%" }} placeholder="e.g. 25" value={ttMaxPe} onChange={(e) => setTtMaxPe(e.target.value)} />
            </div>
            <div>
              <label htmlFor="tt-roe" className="metric-label">Min ROE %</label>
              <input id="tt-roe" type="number" step="1" className="input-field mono" style={{ width: "100%" }} placeholder="e.g. 15" value={ttMinRoe} onChange={(e) => setTtMinRoe(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary btn-sm" style={{ height: 31 }} disabled={ttLoading}>
              {ttLoading ? "Querying..." : "Apply Tickertape Filter"}
            </button>
          </form>

          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th>Sector</th>
                  <th>LTP (₹)</th>
                  <th>1D %</th>
                  <th>MCap (Cr)</th>
                  <th>P/E · P/B</th>
                  <th>ROE %</th>
                  <th>EPS Gr %</th>
                  <th>Div %</th>
                  <th>52W %</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {(ttRes?.items || [])
                  .filter((it) => {
                    const ql = ttQ.trim().toLowerCase();
                    if (!ql) return true;
                    return it.ticker.toLowerCase().includes(ql) || it.name.toLowerCase().includes(ql) || it.sector.toLowerCase().includes(ql);
                  })
                  .map((it) => {
                    const pos = (it.pct_change ?? 0) >= 0;
                    const r52Pos = (it.ret_52w_pct ?? 0) >= 0;
                    return (
                      <tr key={it.symbol}>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <SymbolLogo symbol={it.symbol} name={it.name} size={22} radius={5} />
                            <div>
                              <button type="button" style={{ background: "none", border: "none", padding: 0, color: "var(--cyan)", fontWeight: 700, cursor: "pointer" }} onClick={() => onSelectStock?.(it.symbol)}>
                                {it.ticker}
                              </button>
                              <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{it.name}</div>
                            </div>
                          </div>
                        </td>
                        <td style={{ fontSize: 10.5 }}>{it.sector}</td>
                        <td className="mono" style={{ fontWeight: 700 }}>{it.price != null ? `₹${it.price.toLocaleString("en-IN")}` : "—"}</td>
                        <td className={`mono ${pos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>{it.pct_change != null ? `${pos ? "+" : ""}${it.pct_change}%` : "—"}</td>
                        <td className="mono" style={{ fontSize: 10.5 }}>{it.market_cap_cr != null ? `₹${Number(it.market_cap_cr).toLocaleString("en-IN")}` : "—"}</td>
                        <td className="mono" style={{ fontSize: 10.5 }}>{it.pe ?? "—"} / {it.pb ?? "—"}</td>
                        <td className="mono">{it.roe_pct != null ? `${it.roe_pct}%` : "—"}</td>
                        <td className={`mono ${(it.eps_growth_pct ?? 0) >= 0 ? "pos" : "neg"}`}>{it.eps_growth_pct != null ? `${it.eps_growth_pct}%` : "—"}</td>
                        <td className="mono">{it.div_yield_pct != null ? `${it.div_yield_pct}%` : "—"}</td>
                        <td className={`mono ${r52Pos ? "pos" : "neg"}`}>{it.ret_52w_pct != null ? `${r52Pos ? "+" : ""}${it.ret_52w_pct}%` : "—"}</td>
                        <td>
                          <div style={{ display: "flex", gap: 4 }}>
                            <button className="btn btn-sm" onClick={() => onSelectStock?.(it.symbol)}>Chart</button>
                            {onQuickAlert && it.price != null && (
                              <button className="btn btn-sm" aria-label={`Set alert for ${it.symbol}`} onClick={() => onQuickAlert(it.symbol, it.price, "INR", it.name)}>
                                <Bell size={11} className="amber" />
                              </button>
                            )}
                            {safeExternalUrl(it.url) && (
                              <a className="btn btn-sm" href={safeExternalUrl(it.url)} target="_blank" rel="noopener noreferrer" style={{ textDecoration: "none" }}>
                                TT
                              </a>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
            {!ttLoading && (ttRes?.items || []).length === 0 && (
              <div style={{ padding: 16, textAlign: "center", color: "var(--text-muted)", fontSize: 12 }}>
                Tickertape screener returned no matching stocks for these filters.
              </div>
            )}
          </div>
          </>
          )}
        </div>
      ) : (
        <div className="card">
          <div className="card-header" style={{ flexWrap: "wrap" }}>
            <div>
              <div className="card-title">
                <Radar size={15} className="cyan" />
                Live Intraday Screener &amp; Custom Scanner (131 NSE Stocks)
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
              <button key={f.id} className={`chip ${filter === f.id ? "active" : ""}`} onClick={() => onFilterChange(f.id)}>
                {f.label}
              </button>
            ))}
          </div>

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
              <label htmlFor="intra-chg" className="metric-label">Min |Move| %</label>
              <input id="intra-chg" type="number" step="0.2" placeholder="e.g. 1.0" className="input-field mono" style={{ width: 95 }} value={minChg} onChange={(e) => setMinChg(e.target.value)} />
            </div>
            <div>
              <label htmlFor="intra-rng" className="metric-label">Min Range %</label>
              <input id="intra-rng" type="number" step="0.2" placeholder="e.g. 2.0" className="input-field mono" style={{ width: 95 }} value={minRange} onChange={(e) => setMinRange(e.target.value)} />
            </div>
            <div>
              <label htmlFor="intra-bias" className="metric-label">Direction Bias</label>
              <select id="intra-bias" className="input-field" style={{ width: 120 }} value={bias} onChange={(e) => setBias(e.target.value)}>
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
                        <div style={{ display: "flex", gap: 4 }}>
                          {onQuickAlert && (
                            <button
                              className="btn btn-sm"
                              title={`Set alert for ${row.symbol}`}
                              aria-label={`Set alert for ${row.symbol}`}
                              onClick={() => onQuickAlert(row.symbol, row.price, "INR", row.name)}
                            >
                              <Bell size={11} className="amber" />
                            </button>
                          )}
                          <button className="btn btn-primary btn-sm" onClick={() => onSelectStock(row.symbol)}>
                            Trade / AI
                          </button>
                        </div>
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

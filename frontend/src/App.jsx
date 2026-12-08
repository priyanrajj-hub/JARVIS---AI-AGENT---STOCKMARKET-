import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  Brain,
  Briefcase,
  Building2,
  Flame,
  Globe,
  Layers,
  Newspaper,
  Plug,
  Radar,
  RefreshCw,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Zap,
} from "lucide-react";
import TradingChart from "./components/TradingChart";
const SectorHeatmap = lazy(() => import("./components/SectorHeatmap"));
const ScannerView = lazy(() => import("./components/ScannerView"));
const PaperDesk = lazy(() => import("./components/PaperDesk"));
const BacktestPanel = lazy(() => import("./components/BacktestPanel"));
import JarvisCopilot from "./components/JarvisCopilot";
const HeatmapsHub = lazy(() => import("./components/HeatmapsHub"));
import KeyLevelsLadder from "./components/KeyLevelsLadder";
const ConnectorsHub = lazy(() => import("./components/ConnectorsHub"));
const SharksHub = lazy(() => import("./components/SharksHub"));
import ScreenerToolsPanel from "./components/ScreenerToolsPanel";
import LiveHomePulse from "./components/LiveHomePulse";
import SymbolLogo, { getNewsDomain } from "./components/SymbolLogo";
import SectorImage from "./components/SectorImage";
import AiInsightsPanel from "./components/AiInsightsPanel";
import EarlyWarningBanner from "./components/EarlyWarningBanner";

const INTERVALS = ["1m", "5m", "15m", "1h", "1d"];

async function apiJson(url, opts = {}) {
  const adminTok = typeof sessionStorage !== "undefined" ? sessionStorage.getItem("jarvis_admin_token") || "" : "";
  const headers = {
    ...(opts.headers || {}),
    ...(adminTok ? { "X-Admin-Token": adminTok } : {}),
  };
  const res = await fetch(url, { credentials: "include", ...opts, headers });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "API request failed");
  return data;
}

export default function App() {
  const [activeTab, setActiveTab] = useState("terminal");
  const [activeSymbol, setActiveSymbol] = useState("RELIANCE.NS");
  const [interval, setIntervalVal] = useState("5m");

  const [overview, setOverview] = useState(null);
  const [sectors, setSectors] = useState([]);
  const [scannerItems, setScannerItems] = useState([]);
  const [scannerFilter, setScannerFilter] = useState("all");
  const [stockData, setStockData] = useState(null);
  const [liveCandle, setLiveCandle] = useState(null);
  const [portfolio, setPortfolio] = useState(null);
  const [newsItems, setNewsItems] = useState([]);
  const [heatmapData, setHeatmapData] = useState(null);
  const [connectorsData, setConnectorsData] = useState(null);
  const [sharksData, setSharksData] = useState(null);
  const [screenerData, setScreenerData] = useState(null);
  const [fiscalData, setFiscalData] = useState(null);
  const [tvFallback, setTvFallback] = useState(null);
  const [selectedStrategy, setSelectedStrategy] = useState("jarvis_youtube");
  const [loadingStock, setLoadingStock] = useState(false);
  const [loadingScanner, setLoadingScanner] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [istClock, setIstClock] = useState("");
  const [mobileAiOpen, setMobileAiOpen] = useState(false);

  // Search state
  const [searchQ, setSearchQ] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [showDropdown, setShowDropdown] = useState(false);
  const [macroPolicy, setMacroPolicy] = useState(null);
  const [newsCatFilter, setNewsCatFilter] = useState("ALL");

  // Chart overlays
  const [overlays, setOverlays] = useState({
    vwap: true,
    ema: true,
    cpr: true,
    zones: true,
    forecast: true,
    levels: true,
    bb: false,
  });

  const wsRef = useRef(null);
  const searchInputRef = useRef(null);

  // Press "/" to focus Search (Delta Exchange UX)
  useEffect(() => {
    const onKey = (e) => {
      const tag = (e.target?.tagName || "").toLowerCase();
      if (e.key === "/" && tag !== "input" && tag !== "textarea") {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Live IST clock
  useEffect(() => {
    const updateClock = () => {
      setIstClock(
        new Date().toLocaleString("en-IN", {
          timeZone: "Asia/Kolkata",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        }) + " IST"
      );
    };
    updateClock();
    const id = window.setInterval(updateClock, 1000);
    return () => window.clearInterval(id);
  }, []);

  const loadOverviewAndSectors = useCallback(async (force = false) => {
    try {
      const [ov, sec, port, hm, conn, sh] = await Promise.all([
        apiJson(`/api/market/overview?force=${force}`),
        apiJson(`/api/sectors?force=${force}`),
        apiJson("/api/paper/portfolio"),
        apiJson(`/api/heatmaps?force=${force}`).catch(() => null),
        apiJson("/api/connectors").catch(() => null),
        apiJson(`/api/sharks?force=${force}`).catch(() => null),
      ]);
      setOverview(ov);
      setSectors(sec.sectors || []);
      setPortfolio(port);
      if (hm) setHeatmapData(hm);
      if (conn) setConnectorsData(conn);
      if (sh) setSharksData(sh);
    } catch (err) {
      console.error("Overview load failed", err);
    }
  }, []);

  const loadScanner = useCallback(async (filt, force = false, custom = {}) => {
    setLoadingScanner(true);
    try {
      const params = new URLSearchParams({ filter: filt, force: String(force) });
      if (custom.min_chg != null) params.set("min_chg", String(custom.min_chg));
      if (custom.min_range != null) params.set("min_range", String(custom.min_range));
      if (custom.bias) params.set("bias", custom.bias);
      const data = await apiJson(`/api/scanner?${params.toString()}`);
      setScannerItems(data.items || []);
    } catch (err) {
      console.error("Scanner load failed", err);
    } finally {
      setLoadingScanner(false);
    }
  }, []);

  const loadStock = useCallback(async (sym, intv, force = false) => {
    setLoadingStock(true);
    setErrorMsg("");
    setLiveCandle(null);
    try {
      const [detailRes, newsRes, scRes] = await Promise.allSettled([
        apiJson(`/api/stock/${encodeURIComponent(sym)}?interval=${intv}&force=${force}`),
        apiJson(`/api/news/macro?symbol=${encodeURIComponent(sym)}`),
        apiJson(`/api/screener/${encodeURIComponent(sym)}`),
      ]);
      if (detailRes.status === "fulfilled") {
        setStockData(detailRes.value);
      } else {
        setErrorMsg(detailRes.reason?.message || "Failed to load live feed");
      }
      if (newsRes.status === "fulfilled") {
        setNewsItems(newsRes.value.items || []);
        if (newsRes.value.policy_watch) setMacroPolicy(newsRes.value.policy_watch);
      }
      if (scRes.status === "fulfilled" && scRes.value) {
        setScreenerData(scRes.value.screener || null);
        setFiscalData(scRes.value.fiscal_scorecard || null);
        setTvFallback(scRes.value.tradingview_ta || null);
      }
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoadingStock(false);
    }
  }, []);

  useEffect(() => {
    loadOverviewAndSectors(false);
    loadScanner("all", false);
  }, [loadOverviewAndSectors, loadScanner]);

  useEffect(() => {
    loadStock(activeSymbol, interval, false);
  }, [activeSymbol, interval, loadStock]);

  // WebSocket live tick stream
  useEffect(() => {
    if (wsRef.current) {
      wsRef.current.close();
    }
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${proto}://${window.location.host}/ws/live/${encodeURIComponent(activeSymbol)}?interval=${interval}`;
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "tick") {
          setLiveCandle(msg.latest_candle);
          setStockData((prev) =>
            prev && prev.symbol === msg.symbol
              ? {
                  ...prev,
                  price: msg.price,
                  change: msg.change,
                  pct_change: msg.pct_change,
                  last_trade_ist: msg.last_trade_ist,
                }
              : prev
          );
          if (msg.benchmarks?.length) {
            setOverview((prev) =>
              prev
                ? {
                    ...prev,
                    market: msg.market,
                    us_market: msg.us_market || prev.us_market,
                    benchmarks: msg.benchmarks,
                    us_indices: msg.us_indices || prev.us_indices,
                    gold_live: msg.gold_live || prev.gold_live,
                    silver_live: msg.silver_live || prev.silver_live,
                  }
                : prev
            );
          }
          if (msg.portfolio) {
            setPortfolio(msg.portfolio);
          }
        }
      } catch {
        // ignore parse errors
      }
    };

    return () => {
      ws.close();
    };
  }, [activeSymbol, interval]);

  // Live Symbol Search
  useEffect(() => {
    const q = searchQ.trim();
    if (!q) {
      setSearchResults([]);
      return;
    }
    const t = window.setTimeout(async () => {
      try {
        const data = await apiJson(`/api/search?q=${encodeURIComponent(q)}`);
        setSearchResults(data.results || []);
        setShowDropdown(true);
      } catch {
        setSearchResults([]);
      }
    }, 240);
    return () => window.clearTimeout(t);
  }, [searchQ]);

  const handleSelectSymbol = (sym) => {
    setActiveSymbol(sym);
    setActiveTab("terminal");
    setShowDropdown(false);
    setSearchQ("");
  };

  const handlePlaceOrder = async (orderReq) => {
    const res = await apiJson("/api/paper/order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(orderReq),
    });
    setPortfolio(res.portfolio);
    return res;
  };

  const handleClosePosition = async (posId) => {
    const res = await apiJson(`/api/paper/close/${posId}`, { method: "POST" });
    setPortfolio(res.portfolio);
  };

  const handleResetPortfolio = async (capital) => {
    const port = await apiJson("/api/paper/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ capital }),
    });
    setPortfolio(port);
  };

  const handleAskJarvis = async (message) => {
    return await apiJson("/api/jarvis/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, active_symbol: activeSymbol }),
    });
  };

  const market = overview?.market;
  const bp = stockData?.strategy_options?.strategies?.[selectedStrategy] || stockData?.blueprint;
  const effectiveStockData = stockData && bp ? { ...stockData, blueprint: bp } : stockData;
  const pred = stockData?.prediction;
  const snap = stockData?.snapshot;

  const quickExecuteBlueprint = async () => {
    if (!bp || !stockData) return;
    const riskAmt = ((portfolio?.available_cash || 10000) * 0.01);
    const slDist = Math.max(Math.abs(bp.entry - bp.stop_loss), 1);
    const qty = Math.max(1, Math.floor(riskAmt / slDist));
    try {
      await handlePlaceOrder({
        symbol: stockData.symbol,
        side: bp.direction,
        qty,
        product: "MIS",
        stop_loss: bp.stop_loss,
        target_price: bp.target_2,
        notes: `AI ${bp.action} (Score ${bp.signal_score ?? bp.conviction})`,
      });
      setActiveTab("paper");
    } catch (err) {
      alert(err.message);
    }
  };

  return (
    <div className="app-shell">
      {/* Persistent Site-Wide Educational & SEBI Regulatory Disclaimer Banner */}
      <div
        role="note"
        aria-label="Regulatory Disclaimer"
        style={{
          background: "rgba(245, 158, 11, 0.1)",
          borderBottom: "1px solid rgba(245, 158, 11, 0.32)",
          color: "#fde68a",
          fontSize: 11,
          padding: "5px 14px",
          textAlign: "center",
          lineHeight: 1.4,
        }}
      >
        <strong>Disclaimer:</strong> Educational and paper-trading tool. Not investment advice. Not SEBI-registered. Data may be delayed or inaccurate.
      </div>

      {/* Top Benchmark Ticker Bar */}
      <header className="top-bar">
        <div className="brand">
          <img
            src="/images/jarvis-emblem.webp"
            alt="J.A.R.V.I.S."
            width={26}
            height={26}
            style={{ borderRadius: 7, objectFit: "cover", border: "1px solid rgba(6, 182, 212, 0.55)" }}
          />
          <span className="brand-badge">J.A.R.V.I.S.</span>
          <span>LIVE TRADING & AI PREDICTOR</span>
        </div>

        <div className="ticker-strip">
          {(overview?.benchmarks || []).map((b) => {
            const isPos = b.pct_change >= 0;
            return (
              <div
                key={b.symbol}
                className="ticker-pill"
                onClick={() => handleSelectSymbol(b.symbol)}
                title={`Open ${b.display_name} live chart`}
              >
                <span style={{ fontWeight: 700, fontSize: 11, color: "var(--text-secondary)" }}>{b.short}</span>
                <span className="mono" style={{ fontWeight: 700 }}>{b.price.toLocaleString("en-IN")}</span>
                <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                  {isPos ? "+" : ""}{b.pct_change.toFixed(2)}%
                </span>
              </div>
            );
          })}
          {overview?.breadth && (
            <div className="ticker-pill" style={{ cursor: "default" }}>
              <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Breadth</span>
              <span className="mono pos" style={{ fontWeight: 700 }}>{overview.breadth.advances}↑</span>
              <span className="mono neg" style={{ fontWeight: 700 }}>{overview.breadth.declines}↓</span>
            </div>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span className={`market-badge ${market?.is_open ? "live" : "closed"}`}>
            <span className="pulse-dot" />
            {market?.label || "CONNECTING LIVE FEED..."}
          </span>
          <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>{istClock}</span>
          {portfolio && (
            <button className="btn btn-sm" onClick={() => setActiveTab("paper")}>
              <Briefcase size={12} className="cyan" />
              <span className="mono">₹{portfolio.total_equity.toLocaleString("en-IN")}</span>
              <span className={`mono ${portfolio.total_pnl >= 0 ? "pos" : "neg"}`}>
                ({portfolio.total_pnl >= 0 ? "+" : ""}₹{portfolio.total_pnl.toLocaleString("en-IN")})
              </span>
            </button>
          )}
          <button
            className="btn btn-sm"
            onClick={() => setActiveTab("connectors")}
            title="Configure API Keys, Ollama & TradingView Webhooks"
          >
            <Plug size={12} className="cyan" /> API & Keys
          </button>
        </div>
      </header>

      {/* Secondary Navigation & Search Bar */}
      <nav className="nav-bar">
        <div className="nav-tabs">
          <button className={`nav-tab ${activeTab === "terminal" ? "active" : ""}`} onClick={() => setActiveTab("terminal")}>
            <BarChart3 size={14} /> Terminal & AI Predictor
          </button>
          <button className={`nav-tab ${activeTab === "sectors" ? "active" : ""}`} onClick={() => setActiveTab("sectors")}>
            <Layers size={14} /> 15 Sectors
          </button>
          <button className={`nav-tab ${activeTab === "heatmaps" ? "active" : ""}`} onClick={() => setActiveTab("heatmaps")}>
            <Flame size={14} /> Heatmaps & Matrix
          </button>
          <button className={`nav-tab ${activeTab === "sharks" ? "active" : ""}`} onClick={() => setActiveTab("sharks")}>
            <Building2 size={14} /> Quant Engines &amp; Flows
          </button>
          <button className={`nav-tab ${activeTab === "backtest" ? "active" : ""}`} onClick={() => setActiveTab("backtest")}>
            <Activity size={14} /> Backtest &amp; Validation
          </button>
          <button className={`nav-tab ${activeTab === "scanner" ? "active" : ""}`} onClick={() => setActiveTab("scanner")}>
            <Radar size={14} /> Intraday Scanner
          </button>
          <button className={`nav-tab ${activeTab === "paper" ? "active" : ""}`} onClick={() => setActiveTab("paper")}>
            <Briefcase size={14} /> Paper Desk ({portfolio?.open_positions?.length || 0})
          </button>
          <button className={`nav-tab ${activeTab === "news" ? "active" : ""}`} onClick={() => setActiveTab("news")}>
            <Newspaper size={14} /> News & Global
          </button>
          <button className={`nav-tab ${activeTab === "connectors" ? "active" : ""}`} onClick={() => setActiveTab("connectors")}>
            <Plug size={14} /> Plugins & CI
          </button>
        </div>

        <div className="search-wrap">
          <Search
            size={14}
            style={{ position: "absolute", left: 10, top: 8, color: "var(--text-muted)" }}
          />
          <input
            ref={searchInputRef}
            className="search-input"
            style={{ paddingRight: 28 }}
            placeholder="Search any NSE / US / Gold stock..."
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            onFocus={() => searchResults.length && setShowDropdown(true)}
            onBlur={() => window.setTimeout(() => setShowDropdown(false), 180)}
          />
          <span className="kbd-hint">/</span>
          {showDropdown && searchResults.length > 0 && (
            <div className="search-dropdown">
              {searchResults.map((item) => (
                <div key={item.symbol} className="search-item" onMouseDown={() => handleSelectSymbol(item.symbol)}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <SymbolLogo symbol={item.symbol} name={item.name} size={22} />
                    <div>
                      <div style={{ fontWeight: 700 }}>{item.symbol}</div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{item.name}</div>
                    </div>
                  </div>
                  <span className="badge badge-muted" style={{ fontSize: 10 }}>{item.exchange}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </nav>

      {/* Workspace Content + Right Sidebar */}
      <div className="workspace-grid">
        <main className="main-pane">
          {/* Video Heavyweight Tug-of-War & Sideways Conflict HUD */}
          {overview?.video_logic && (activeTab === "terminal" || activeTab === "sectors") && (
            <div className="card" style={{ padding: "8px 12px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span className={`badge ${overview.video_logic.is_sideways_conflict ? "badge-amber" : "badge-cyan"}`}>
                    {overview.video_logic.market_regime}
                  </span>
                  <span style={{ fontSize: 11, fontWeight: 700, color: "var(--text-primary)" }}>
                    {overview.video_logic.session_phase?.title}
                  </span>
                  <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                    {overview.video_logic.regime_reason}
                  </span>
                </div>
                <span className="badge badge-muted" style={{ fontSize: 10 }}>
                  Nifty: {overview.video_logic.nifty_sentiment?.label}
                </span>
              </div>

              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 7 }}>
                {(overview.video_logic.heavyweights || []).map((hw) => {
                  const isPos = hw.pct_change >= 0;
                  return (
                    <button
                      key={hw.symbol}
                      className="chip"
                      onClick={() => handleSelectSymbol(hw.symbol)}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 5,
                        borderColor: hw.symbol === activeSymbol ? "var(--cyan)" : "var(--border)",
                      }}
                      title={`${hw.name} (${hw.nifty_weight}% Nifty Weight) — ${hw.sentiment}`}
                    >
                      <SymbolLogo symbol={hw.symbol} name={hw.name} size={15} radius={4} />
                      <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>{hw.short}</span>
                      <span style={{ color: "var(--text-muted)", fontSize: 10 }}>{hw.nifty_weight}%</span>
                      <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        {isPos ? "+" : ""}{hw.pct_change.toFixed(2)}%
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {activeTab === "terminal" && (
            <>
              {/* Live Home Page Tracker: NIFTY 50, SENSEX, GOLD/SILV PER GRAM & US MARKETS */}
              <LiveHomePulse
                benchmarks={overview?.benchmarks || []}
                usIndices={overview?.us_indices || []}
                usMarket={overview?.us_market}
                goldLive={overview?.gold_live}
                silverLive={overview?.silver_live}
                fearGreed={overview?.fear_greed}
                breadth={overview?.breadth}
                activeSymbol={activeSymbol}
                onSelectSymbol={handleSelectSymbol}
                onRefresh={() => loadOverviewAndSectors(true)}
              />

              {/* Early-Warning ("Before the Fire Smell") Pre-Market & Trend Radar */}
              <EarlyWarningBanner />

              {/* Active Stock Header Bar */}
              <div className="card" style={{ padding: "10px 14px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
                      <SymbolLogo symbol={stockData?.symbol || activeSymbol} name={stockData?.name} size={34} radius={8} />
                      <div>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span style={{ fontSize: 18, fontWeight: 800 }}>{stockData?.symbol || activeSymbol}</span>
                          {stockData?.sector_name && (
                            <span className="badge badge-cyan" style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                              <SectorImage sectorName={stockData.sector_name} size={15} radius={4} />
                              {stockData.sector_name}
                              {stockData.sector_rank ? ` · Rank #${stockData.sector_rank}/15` : ""}
                            </span>
                          )}
                          <span className="badge badge-muted">{stockData?.exchange || "NSE"}</span>
                        </div>
                        <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                          {stockData?.name || "Loading live quote..."} · Exchange Tick:{" "}
                          <span className="mono">{stockData?.last_trade_ist || "—"}</span>
                        </div>
                      </div>
                    </div>

                    {stockData && (
                      <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
                        <span className="mono" style={{ fontSize: 22, fontWeight: 800 }}>
                          {stockData.currency === "INR" ? "₹" : "$"}
                          {stockData.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                        <span
                          className={`mono ${stockData.pct_change >= 0 ? "pos" : "neg"}`}
                          style={{ fontSize: 14, fontWeight: 700 }}
                        >
                          {stockData.change >= 0 ? "+" : ""}
                          {stockData.change.toFixed(2)} ({stockData.pct_change >= 0 ? "+" : ""}
                          {stockData.pct_change.toFixed(2)}%)
                        </span>
                      </div>
                    )}
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    {INTERVALS.map((iv) => (
                      <button
                        key={iv}
                        className={`chip ${interval === iv ? "active" : ""}`}
                        onClick={() => setIntervalVal(iv)}
                      >
                        {iv.toUpperCase()}
                      </button>
                    ))}
                    <button
                      className="btn btn-sm"
                      onClick={() => loadStock(activeSymbol, interval, true)}
                      disabled={loadingStock}
                    >
                      <RefreshCw size={12} /> Sync Live
                    </button>
                  </div>
                </div>
              </div>

              {errorMsg && (
                <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
                  Error loading live feed: {errorMsg}
                </div>
              )}

              {/* Chart + AI Blueprint Grid */}
              <div className="terminal-top-grid">
                <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
                    <div className="card-title">
                      <Activity size={14} className="cyan" /> Live Price Action & AI Trajectory Cone
                    </div>
                    <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                      {[
                        ["vwap", "VWAP"],
                        ["ema", "EMA 9/21"],
                        ["cpr", "CPR & PDH/L"],
                        ["zones", "S/R Zones"],
                        ["forecast", "AI Cone"],
                        ["levels", "SL / Targets"],
                        ["bb", "Bollinger"],
                      ].map(([key, label]) => (
                        <button
                          key={key}
                          className={`chip ${overlays[key] ? "active" : ""}`}
                          onClick={() => setOverlays((o) => ({ ...o, [key]: !o[key] }))}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>

                  {loadingStock && !stockData ? (
                    <div style={{ height: 410, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--cyan)" }}>
                      Fetching live market candles & running ML ensemble...
                    </div>
                  ) : (
                    <TradingChart stockData={effectiveStockData} overlays={overlays} liveCandle={liveCandle} />
                  )}

                  {/* Technical Indicators Strip */}
                  {snap && (
                    <div className="metrics-grid">
                      <div className="metric-box">
                        <div className="metric-label">VWAP</div>
                        <div className={`metric-val mono ${snap.above_vwap ? "pos" : "neg"}`}>
                          {snap.vwap} ({snap.above_vwap ? "Above" : "Below"})
                        </div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">RSI (14)</div>
                        <div className="metric-val mono">{snap.rsi14}</div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">RVOL (Time-Matched)</div>
                        <div className={`metric-val mono ${snap.rvol >= 1.3 ? "cyan" : ""}`}>{snap.rvol}x</div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">Supertrend (10,3)</div>
                        <div className={`metric-val ${snap.supertrend_bias === "BULLISH" ? "pos" : "neg"}`}>
                          {snap.supertrend_bias}
                        </div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">CPR Width</div>
                        <div className="metric-val" style={{ fontSize: 11 }}>
                          {snap.cpr?.type || "—"} ({snap.cpr?.width_pct ?? "—"}%)
                        </div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">30m ORB Status</div>
                        <div className="metric-val" style={{ fontSize: 11 }}>
                          {snap.orb?.status?.replaceAll("_", " ") || "—"}
                        </div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">Stoch (%K / %D)</div>
                        <div className="metric-val mono" style={{ fontSize: 11 }}>
                          {snap.stoch_k ?? "—"} / {snap.stoch_d ?? "—"}
                        </div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">CCI (20) / W%R</div>
                        <div className="metric-val mono" style={{ fontSize: 11 }}>
                          {snap.cci20 ?? "—"} / {snap.williams_r ?? "—"}
                        </div>
                      </div>
                      <div className="metric-box">
                        <div className="metric-label">Money Flow (MFI 14)</div>
                        <div className={`metric-val mono ${(snap.mfi14 ?? 50) >= 60 ? "pos" : (snap.mfi14 ?? 50) <= 40 ? "neg" : ""}`}>
                          {snap.mfi14 ?? "—"}
                        </div>
                      </div>
                    </div>
                  )}

                  {snap && <KeyLevelsLadder snapshot={snap} />}

                  {snap?.patterns?.length > 0 && (
                    <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                      <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Candlestick Patterns:</span>
                      {snap.patterns.map((p, i) => (
                        <span
                          key={i}
                          className={`badge ${p.bias === "BULLISH" ? "badge-green" : p.bias === "BEARISH" ? "badge-red" : "badge-amber"}`}
                        >
                          {p.name}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* AI Predictor & Stonkzz Trade Blueprint */}
                <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <div className="card-header" style={{ marginBottom: 0 }}>
                    <div className="card-title">
                      <Brain size={15} className="cyan" /> AI Prediction & Trade Plan
                    </div>
                    {bp && (
                      <span className={`badge ${bp.regime === "TRENDING" ? "badge-cyan" : "badge-amber"}`}>
                        {bp.regime}
                      </span>
                    )}
                  </div>

                  {/* Strategy Mode Switcher (Default: J.A.R.V.I.S. YouTube Top-Down Logic) */}
                  {stockData?.strategy_options?.catalog && (
                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                      {stockData.strategy_options.catalog.map((cat) => (
                        <button
                          key={cat.id}
                          className={`chip ${selectedStrategy === cat.id ? "active" : ""}`}
                          onClick={() => setSelectedStrategy(cat.id)}
                          title={cat.description}
                          style={{ fontSize: 10 }}
                        >
                          {cat.short}
                          {cat.id === "jarvis_youtube" ? " ★" : ""}
                        </button>
                      ))}
                    </div>
                  )}

                  {/* 5-Engine AI Consensus Visual Meter */}
                  {stockData?.strategy_options?.strategies && (() => {
                    const strats = Object.values(stockData.strategy_options.strategies);
                    const longs = strats.filter((s) => s.direction === "LONG").length;
                    const shorts = strats.filter((s) => s.direction === "SHORT").length;
                    const neutrals = strats.length - longs - shorts;
                    const total = Math.max(1, strats.length);
                    return (
                      <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 7, padding: "6px 9px" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, marginBottom: 4 }}>
                          <span style={{ color: "var(--text-secondary)", fontWeight: 700 }}>5-ENGINE AI CONSENSUS</span>
                          <span className="mono" style={{ fontWeight: 700 }}>
                            <span className="pos">{longs}L</span> · <span className="neg">{shorts}S</span>
                            {neutrals > 0 ? ` · ${neutrals}N` : ""}
                          </span>
                        </div>
                        <div style={{ display: "flex", height: 6, borderRadius: 99, overflow: "hidden", gap: 2 }}>
                          {longs > 0 && <div style={{ width: `${(longs / total) * 100}%`, background: "#10b981", borderRadius: 99 }} />}
                          {neutrals > 0 && <div style={{ width: `${(neutrals / total) * 100}%`, background: "#f59e0b", borderRadius: 99 }} />}
                          {shorts > 0 && <div style={{ width: `${(shorts / total) * 100}%`, background: "#ef4444", borderRadius: 99 }} />}
                        </div>
                      </div>
                    );
                  })()}

                  {bp && pred && (
                    <>
                      <div
                        style={{
                          padding: "12px 14px",
                          borderRadius: 8,
                          background:
                            bp.action.includes("BUY")
                              ? "var(--green-soft)"
                              : bp.action.includes("SELL")
                              ? "var(--red-soft)"
                              : "var(--amber-soft)",
                          border: `1px solid ${
                            bp.action.includes("BUY")
                              ? "rgba(16,185,129,0.4)"
                              : bp.action.includes("SELL")
                              ? "rgba(239,68,68,0.4)"
                              : "rgba(245,158,11,0.4)"
                          }`,
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                        }}
                      >
                        <div>
                          <div style={{ fontSize: 10, color: "var(--text-secondary)", fontWeight: 700 }}>
                            TOP-DOWN SIGNAL VERDICT
                          </div>
                          <div style={{ fontSize: 20, fontWeight: 800, display: "flex", alignItems: "center", gap: 6 }}>
                            {bp.direction === "LONG" ? <TrendingUp size={18} /> : <TrendingDown size={18} />}
                            {bp.action}
                          </div>
                        </div>
                        <div style={{ textAlign: "right" }} title="Heuristic signal score (0-100) from indicator & range alignment — NOT a probability">
                          <div style={{ fontSize: 10, color: "var(--text-secondary)" }}>SIGNAL SCORE (?)</div>
                          <div className="mono" style={{ fontSize: 22, fontWeight: 800 }}>{bp.signal_score ?? bp.conviction}</div>
                        </div>
                      </div>

                      {/* ML Walk-Forward Forecast */}
                      <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, marginBottom: 8, gap: 6, flexWrap: "wrap" }}>
                          <span style={{ color: "var(--cyan)", fontWeight: 700, display: "flex", alignItems: "center", gap: 4 }}>
                            <Sparkles size={12} /> {pred.model}
                          </span>
                          <span
                            className={`badge ${pred.validation?.beats_baseline ? "badge-green" : "badge-amber"}`}
                            style={{ fontSize: 9.5 }}
                            title={
                              pred.validation
                                ? `${pred.validation.method} | Bal Acc ${pred.validation.mean_balanced_acc_pct}% vs Up ${pred.validation.baselines?.always_up_dir_acc_pct}% / Zero MAE ${pred.validation.baselines?.zero_drift_mae_pct}%`
                                : "Walk-forward validation against naive baselines"
                            }
                          >
                            Beats Naive Baseline: {pred.validation?.beats_baseline ? "YES" : "NO"}
                          </span>
                        </div>
                        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 6 }}>
                          {pred.horizons.map((h) => (
                            <div key={h.label} style={{ background: "var(--bg-panel)", padding: "7px 8px", borderRadius: 6, border: "1px solid var(--border)" }}>
                              <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{h.label} Forecast</div>
                              <div className="mono" style={{ fontWeight: 700, fontSize: 13 }}>{h.price}</div>
                              <div className={`mono ${h.pct >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                                {h.pct >= 0 ? "+" : ""}{h.pct}%
                              </div>
                            </div>
                          ))}
                        </div>
                        {pred.predicted_close && (
                          <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: 6 }}>
                            <div
                              style={{
                                display: "grid",
                                gridTemplateColumns: "repeat(3, 1fr)",
                                gap: 6,
                              }}
                            >
                              <div style={{ background: "rgba(16,185,129,0.08)", border: "1px solid rgba(16,185,129,0.25)", borderRadius: 6, padding: "5px 7px" }}>
                                <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>AI Today High</div>
                                <div className="mono pos" style={{ fontSize: 12, fontWeight: 700 }}>{pred.predicted_day_high}</div>
                              </div>
                              <div style={{ background: "rgba(34,211,238,0.1)", border: "1px solid rgba(34,211,238,0.35)", borderRadius: 6, padding: "5px 7px" }}>
                                <div style={{ fontSize: 9.5, color: "var(--cyan)", fontWeight: 700 }}>Where Market Ends</div>
                                <div className="mono cyan" style={{ fontSize: 12, fontWeight: 800 }}>
                                  {pred.predicted_close} ({pred.predicted_close_pct >= 0 ? "+" : ""}{pred.predicted_close_pct}%)
                                </div>
                              </div>
                              <div style={{ background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.25)", borderRadius: 6, padding: "5px 7px" }}>
                                <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>AI Today Low</div>
                                <div className="mono neg" style={{ fontSize: 12, fontWeight: 700 }}>{pred.predicted_day_low}</div>
                              </div>
                            </div>

                            {pred.anchor_0930 && (
                              <div style={{ background: "var(--bg-panel)", border: "1px solid rgba(34,211,238,0.22)", borderRadius: 6, padding: "6px 8px", fontSize: 10.5 }}>
                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 3 }}>
                                  <span style={{ color: "var(--cyan)", fontWeight: 700 }}>
                                    09:30 AM LOCKED EOD ({pred.anchor_0930.time_ist})
                                  </span>
                                  <span className={`badge ${pred.anchor_0930.bias === "BULLISH" ? "badge-green" : pred.anchor_0930.bias === "BEARISH" ? "badge-red" : "badge-muted"}`} style={{ fontSize: 8.5 }}>
                                    {pred.anchor_0930.bias} · {pred.anchor_0930.confidence}%
                                  </span>
                                </div>
                                <div className="mono" style={{ display: "flex", justifyContent: "space-between", color: "var(--text-secondary)", fontSize: 10.5 }}>
                                  <span>End: <strong style={{ color: "var(--text-primary)" }}>{pred.anchor_0930.predicted_close}</strong></span>
                                  <span>H: <strong className="pos">{pred.anchor_0930.predicted_day_high}</strong></span>
                                  <span>L: <strong className="neg">{pred.anchor_0930.predicted_day_low}</strong></span>
                                </div>
                                {pred.backtest_audit?.days_audited > 0 && (
                                  <div style={{ fontSize: 9.5, color: "var(--text-muted)", marginTop: 3 }}>
                                    Walk-Forward Audit ({pred.backtest_audit.days_audited}d): Dir {pred.backtest_audit.dir_acc_pct}% · Close MAE {pred.backtest_audit.close_mae_pct}% · Range Hit {pred.backtest_audit.range_capture_pct}%
                                  </div>
                                )}
                              </div>
                            )}

                            {pred.smoke_alert && (
                              <div
                                style={{
                                  background: pred.smoke_alert.crash_smoke_pct >= 45 ? "rgba(239,68,68,0.08)" : pred.smoke_alert.surge_smoke_pct >= 45 ? "rgba(16,185,129,0.08)" : "var(--bg-panel)",
                                  border: `1px solid ${pred.smoke_alert.crash_smoke_pct >= 45 ? "rgba(239,68,68,0.35)" : pred.smoke_alert.surge_smoke_pct >= 45 ? "rgba(16,185,129,0.35)" : "var(--border)"}`,
                                  borderRadius: 6,
                                  padding: "6px 8px",
                                  fontSize: 10.5,
                                }}
                              >
                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 2 }}>
                                  <span style={{ fontWeight: 700 }}>SMOKE DETECTOR ({pred.smoke_alert.status})</span>
                                  <span className="mono" style={{ fontSize: 10 }}>
                                    <span className="neg">Fall {pred.smoke_alert.crash_smoke_pct}%</span> · <span className="pos">Rise {pred.smoke_alert.surge_smoke_pct}%</span>
                                  </span>
                                </div>
                                <div style={{ fontSize: 10, color: "var(--text-secondary)" }}>{pred.smoke_alert.headline}</div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Entry / Stop Loss / Targets */}
                      <div className="metrics-grid">
                        <div className="metric-box">
                          <div className="metric-label">Entry Zone</div>
                          <div className="metric-val mono">{bp.entry}</div>
                        </div>
                        <div className="metric-box">
                          <div className="metric-label">Stop Loss ({bp.sl_pct}%)</div>
                          <div className="metric-val mono neg">{bp.stop_loss}</div>
                        </div>
                        <div className="metric-box">
                          <div className="metric-label">Target 1 (1:1.5)</div>
                          <div className="metric-val mono pos">{bp.target_1}</div>
                        </div>
                        <div className="metric-box">
                          <div className="metric-label">Target 2 (1:{bp.risk_reward})</div>
                          <div className="metric-val mono pos">{bp.target_2}</div>
                        </div>
                      </div>

                      <div style={{ fontSize: 11, color: "var(--text-secondary)", background: "var(--bg-root)", padding: "6px 9px", borderRadius: 6, border: "1px solid var(--border)" }}>
                        <strong>Trailing Rule:</strong> {bp.trailing_rule}
                      </div>

                      <div style={{ display: "grid", gridTemplateColumns: "1.4fr 1fr", gap: 6 }}>
                        <button
                          className={`btn ${bp.direction === "LONG" ? "btn-buy" : "btn-sell"}`}
                          style={{ padding: "9px 10px" }}
                          onClick={quickExecuteBlueprint}
                        >
                          <Zap size={14} /> Execute {bp.direction} (1% Risk)
                        </button>
                        <button
                          className="btn"
                          style={{ padding: "9px 10px" }}
                          onClick={async () => {
                            try {
                              await apiJson("/api/connectors/broadcast-signal", {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({
                                  symbol: stockData.symbol,
                                  action: bp.action,
                                  entry: bp.entry,
                                  stop_loss: bp.stop_loss,
                                  target_1: bp.target_1,
                                  target_2: bp.target_2,
                                  conviction: bp.conviction,
                                }),
                              });
                              alert("Signal broadcasted to configured Telegram / Webhook channels!");
                            } catch (err) {
                              alert(err.message);
                            }
                          }}
                        >
                          Broadcast Alert
                        </button>
                      </div>

                      {/* 6-Factor Top-Down Breakdown */}
                      <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                        <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase" }}>
                          6-Factor Top-Down Matrix
                        </div>
                        {bp.factors.map((f, idx) => (
                          <div
                            key={idx}
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              gap: 8,
                              padding: "5px 8px",
                              background: "var(--bg-root)",
                              borderRadius: 6,
                              border: "1px solid var(--border)",
                              fontSize: 11,
                            }}
                          >
                            <div>
                              <span style={{ fontWeight: 700 }}>{f.factor}: </span>
                              <span style={{ color: "var(--text-secondary)" }}>{f.detail}</span>
                            </div>
                            <span
                              className={`badge ${
                                f.status === "BULLISH" ? "badge-green" : f.status === "BEARISH" ? "badge-red" : "badge-muted"
                              }`}
                              style={{ fontSize: 9 }}
                            >
                              {f.status}
                            </span>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              </div>

              {/* AI Deep Insights, 6-Factor Attribution & Quantitative Benchmark */}
              <AiInsightsPanel
                insights={stockData?.ai_insights}
                currencySymbol={stockData?.currency === "USD" ? "$" : "₹"}
              />

              {/* Screener.in Live Fundamentals & Pro Intraday Tools (₹10K 5x MIS, Fib, Fees) */}
              <ScreenerToolsPanel
                symbol={stockData?.symbol || activeSymbol}
                screenerData={screenerData}
                tradingviewTa={stockData?.tradingview_ta || tvFallback}
                fiscalScorecard={fiscalData}
                tools={stockData?.tools}
              />
            </>
          )}

          {activeTab === "sectors" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading 15 Sectors…</div>}>
              <SectorHeatmap
                sectors={sectors}
                onSelectStock={handleSelectSymbol}
                onRefresh={() => loadOverviewAndSectors(true)}
              />
            </Suspense>
          )}

          {activeTab === "heatmaps" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading Heatmaps & Matrix…</div>}>
              <HeatmapsHub
                heatmapData={heatmapData}
                niftyBenchmark={overview?.benchmarks?.[0]}
                onSelectStock={handleSelectSymbol}
                onRefresh={() => loadOverviewAndSectors(true)}
              />
            </Suspense>
          )}

          {activeTab === "sharks" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading Big Sharks & Quants…</div>}>
              <SharksHub
                sharksData={sharksData}
                stockData={effectiveStockData}
                onSelectStock={handleSelectSymbol}
                onSelectStrategy={(id) => {
                  setSelectedStrategy(id);
                  setActiveTab("terminal");
                }}
                onRefresh={() => loadOverviewAndSectors(true)}
              />
            </Suspense>
          )}

          {activeTab === "connectors" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading Plugins & CI…</div>}>
              <ConnectorsHub
                connectorsData={connectorsData}
                onSelectStock={handleSelectSymbol}
                onRefresh={async () => setConnectorsData(await apiJson("/api/connectors"))}
                onSaveSettings={async (payload) => {
                  const updated = await apiJson("/api/connectors/settings", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                  });
                  setConnectorsData(updated);
                }}
                onTestAlert={async () => {
                  try {
                    await apiJson("/api/connectors/test-alert", { method: "POST" });
                    alert("Alert webhook dispatched!");
                  } catch (err) {
                    alert(err.message);
                  }
                }}
                onSimulateWebhook={async (payload) => {
                  await apiJson("/api/webhook/tradingview", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                  });
                  setConnectorsData(await apiJson("/api/connectors"));
                }}
              />
            </Suspense>
          )}

          {activeTab === "backtest" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading Backtester &amp; Walk-Forward Audit…</div>}>
              <BacktestPanel symbol={activeSymbol} />
            </Suspense>
          )}

          {activeTab === "scanner" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading Intraday Scanner…</div>}>
              <ScannerView
                items={scannerItems}
                filter={scannerFilter}
                loading={loadingScanner}
                onFilterChange={(f) => {
                  setScannerFilter(f);
                  loadScanner(f, false);
                }}
                onCustomScan={(custom) => loadScanner(scannerFilter, false, custom)}
                onRefresh={() => loadScanner(scannerFilter, true)}
                onSelectStock={handleSelectSymbol}
                onPlaceOrder={handlePlaceOrder}
              />
            </Suspense>
          )}

          {activeTab === "paper" && (
            <Suspense fallback={<div className="card" style={{ padding: 20 }}>Loading Paper Desk…</div>}>
              <PaperDesk
                portfolio={portfolio}
                benchmarks={overview?.benchmarks || []}
                commodities={(overview?.global || []).filter((g) => ["GC=F", "SI=F", "CL=F", "BZ=F"].includes(g.symbol))}
                onClosePosition={handleClosePosition}
                onResetPortfolio={handleResetPortfolio}
                onSelectStock={handleSelectSymbol}
                onPlaceOrder={handlePlaceOrder}
                onPortfolioUpdate={setPortfolio}
              />
            </Suspense>
          )}

          {activeTab === "news" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {/* RBI Repo Rate, Fed Policy & Macro Watch */}
              {macroPolicy && (
                <div className="card">
                  <div className="card-header" style={{ marginBottom: 8 }}>
                    <div className="card-title">
                      <Zap size={15} className="cyan" /> Central Bank Policy Watch — RBI Repo Rate, Fed Rate &amp; Macro
                    </div>
                  </div>
                  <div className="metrics-grid">
                    <div className="metric-box">
                      <div className="metric-label">RBI Repo Rate</div>
                      <div className="metric-val mono cyan">{macroPolicy.rbi_repo_rate}</div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{macroPolicy.rbi_stance}</div>
                    </div>
                    <div className="metric-box">
                      <div className="metric-label">US Fed Funds Rate</div>
                      <div className="metric-val mono">{macroPolicy.us_fed_funds}</div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)" }}>FOMC Target Band</div>
                    </div>
                    <div className="metric-box">
                      <div className="metric-label">US 10Y Bond Yield</div>
                      <div className="metric-val mono">{macroPolicy.us_10y_yield}</div>
                    </div>
                    <div className="metric-box">
                      <div className="metric-label">USD / INR Spot</div>
                      <div className="metric-val mono">{macroPolicy.usdinr}</div>
                    </div>
                  </div>
                </div>
              )}

              <div style={{ display: "grid", gridTemplateColumns: "1.4fr 1fr", gap: 12 }}>
              <div className="card">
                <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
                  <div className="card-title">
                    <Newspaper size={15} className="cyan" /> Live Market, Political &amp; RBI/Fed News ({activeSymbol})
                  </div>
                  <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                    {["ALL", "Market & Stock", "RBI & Fed Rates", "Political & Policy"].map((cat) => (
                      <button
                        key={cat}
                        className={`chip ${newsCatFilter === cat ? "active" : ""}`}
                        onClick={() => setNewsCatFilter(cat)}
                        style={{ fontSize: 10 }}
                      >
                        {cat}
                      </button>
                    ))}
                  </div>
                </div>
                {newsItems.length === 0 ? (
                  <div style={{ color: "var(--text-muted)", padding: 14 }}>No recent headlines returned for {activeSymbol}.</div>
                ) : (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    {newsItems
                      .filter((n) => newsCatFilter === "ALL" || n.category === newsCatFilter)
                      .map((n, i) => (
                      <a
                        key={i}
                        href={n.link}
                        target="_blank"
                        rel="noreferrer"
                        style={{
                          textDecoration: "none",
                          color: "inherit",
                          background: "var(--bg-root)",
                          border: "1px solid var(--border)",
                          borderRadius: 8,
                          padding: "10px 12px",
                          display: "flex",
                          justifyContent: "space-between",
                          gap: 10,
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
                          <SymbolLogo
                            domain={getNewsDomain(n.source)}
                            name={n.source || "News"}
                            size={26}
                            radius={6}
                          />
                          <div>
                            <div style={{ fontWeight: 600, fontSize: 13 }}>{n.title}</div>
                            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 3 }}>
                              {n.category ? `[${n.category}] · ` : ""}{n.source} · {n.published}
                            </div>
                          </div>
                        </div>
                        <span
                          className={`badge ${
                            n.sentiment === "BULLISH" ? "badge-green" : n.sentiment === "BEARISH" ? "badge-red" : "badge-muted"
                          }`}
                          style={{ height: "fit-content" }}
                        >
                          {n.sentiment}
                        </span>
                      </a>
                    ))}
                  </div>
                )}
              </div>

              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Globe size={15} className="cyan" /> Global Equities, Crypto & Commodities
                  </div>
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Asset</th>
                      <th>Price</th>
                      <th>Chg %</th>
                      <th>Analyze</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(overview?.global || []).map((g) => {
                      const isPos = g.pct_change >= 0;
                      return (
                        <tr key={g.symbol}>
                          <td>
                            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                              <SymbolLogo symbol={g.symbol} name={g.display_name} size={22} />
                              <div>
                                <div style={{ fontWeight: 700 }}>{g.symbol}</div>
                                <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{g.display_name}</div>
                              </div>
                            </div>
                          </td>
                          <td className="mono">${g.price.toLocaleString("en-US")}</td>
                          <td className={`mono ${isPos ? "pos" : "neg"}`}>
                            {isPos ? "+" : ""}{g.pct_change.toFixed(2)}%
                          </td>
                          <td>
                            <button className="btn btn-primary btn-sm" onClick={() => handleSelectSymbol(g.symbol)}>
                              Chart & AI
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              </div>
            </div>
          )}
        </main>

        {/* Right Sidebar: J.A.R.V.I.S. AI Co-Pilot & Order Ticket */}
        <JarvisCopilot
          activeSymbol={activeSymbol}
          stockData={effectiveStockData}
          portfolio={portfolio}
          onSelectStock={handleSelectSymbol}
          onPlaceOrder={handlePlaceOrder}
          onAskJarvis={handleAskJarvis}
          onOpenConnectors={() => setActiveTab("connectors")}
          mobileOpen={mobileAiOpen}
          onCloseMobile={() => setMobileAiOpen(false)}
        />

        {!mobileAiOpen && (
          <button
            type="button"
            className="mobile-ai-fab"
            onClick={() => setMobileAiOpen(true)}
            title="Open J.A.R.V.I.S. AI Assistant"
          >
            🤖 J.A.R.V.I.S. AI
          </button>
        )}
      </div>
    </div>
  );
}

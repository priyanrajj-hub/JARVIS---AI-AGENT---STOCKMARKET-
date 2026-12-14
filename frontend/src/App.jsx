import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  Briefcase,
  Building2,
  Flame,
  Layers,
  Newspaper,
  Plug,
  Radar,
  Search,
  Sparkles,
} from "lucide-react";
import ErrorBoundary from "./components/ErrorBoundary";
import JarvisCopilot from "./components/JarvisCopilot";
import SymbolLogo from "./components/SymbolLogo";
import TerminalPage from "./pages/TerminalPage";
import { apiJson } from "./hooks/useApi";
import { useLiveQuotes } from "./hooks/useLiveQuotes";

const SectorHeatmap = lazy(() => import("./components/SectorHeatmap"));
const ScannerView = lazy(() => import("./components/ScannerView"));
const PaperDesk = lazy(() => import("./components/PaperDesk"));
const HeatmapsHub = lazy(() => import("./components/HeatmapsHub"));
const ConnectorsHub = lazy(() => import("./components/ConnectorsHub"));
const SharksHub = lazy(() => import("./components/SharksHub"));
const BacktestPanel = lazy(() => import("./components/BacktestPanel"));
const NewsGlobalPage = lazy(() => import("./pages/NewsGlobalPage"));

const SYMBOL_PARAM_RE = /^[A-Za-z0-9^.=_-]{1,24}$/;

export default function App() {
  const [activeTab, setActiveTab] = useState("terminal");
  const [activeSymbol, setActiveSymbol] = useState(() => {
    if (typeof window !== "undefined") {
      const sym = new URLSearchParams(window.location.search).get("symbol")?.trim();
      if (sym && SYMBOL_PARAM_RE.test(sym)) return sym.toUpperCase();
    }
    return "RELIANCE.NS";
  });
  const [interval, setIntervalVal] = useState("5m");
  const [selectedStrategy, setSelectedStrategy] = useState("jarvis_youtube");
  const [istClock, setIstClock] = useState("");
  const [mobileAiOpen, setMobileAiOpen] = useState(false);

  const [searchQ, setSearchQ] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [showDropdown, setShowDropdown] = useState(false);

  const [overlays, setOverlays] = useState({
    vwap: true,
    ema: true,
    cpr: true,
    zones: true,
    forecast: true,
    levels: true,
    bb: false,
  });

  const searchInputRef = useRef(null);

  const {
    overview,
    sectors,
    scannerItems,
    scannerFilter,
    setScannerFilter,
    stockData,
    liveCandle,
    portfolio,
    setPortfolio,
    newsItems,
    macroPolicy,
    heatmapData,
    connectorsData,
    setConnectorsData,
    sharksData,
    screenerData,
    fiscalData,
    tvFallback,
    loadingStock,
    loadingScanner,
    errorMsg,
    overviewError,
    lastUpdatedIst,
    streamMode,
    loadOverviewAndSectors,
    loadSectors,
    loadHeatmaps,
    loadConnectors,
    loadSharks,
    loadScanner,
    loadStock,
  } = useLiveQuotes(activeSymbol, interval);

  useEffect(() => {
    if (activeTab === "sectors" && sectors.length === 0) loadSectors(false);
    else if (activeTab === "heatmaps" && !heatmapData) loadHeatmaps(false);
    else if (activeTab === "connectors" && !connectorsData) loadConnectors();
    else if (activeTab === "sharks" && !sharksData) loadSharks(false);
    else if (activeTab === "scanner" && scannerItems.length === 0) loadScanner(scannerFilter, false);
  }, [
    activeTab,
    sectors.length,
    heatmapData,
    connectorsData,
    sharksData,
    scannerItems.length,
    scannerFilter,
    loadSectors,
    loadHeatmaps,
    loadConnectors,
    loadSharks,
    loadScanner,
  ]);

  useEffect(() => {
    const onKey = (e) => {
      const tag = (e.target?.tagName || "").toLowerCase();
      if (e.key === "/" && tag !== "input" && tag !== "textarea") {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "Escape") {
        setShowDropdown(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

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

  useEffect(() => {
    const q = searchQ.trim();
    if (!q) {
      setSearchResults([]);
      return;
    }
    let cancelled = false;
    const t = window.setTimeout(async () => {
      try {
        const data = await apiJson(`/api/search?q=${encodeURIComponent(q)}`);
        if (!cancelled) {
          setSearchResults(data.results || []);
          setShowDropdown(true);
        }
      } catch {
        if (!cancelled) setSearchResults([]);
      }
    }, 240);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [searchQ]);

  const handleSelectSymbol = (sym) => {
    setActiveSymbol(sym);
    setActiveTab("terminal");
    setShowDropdown(false);
    setSearchQ("");
    if (typeof window !== "undefined" && window.history?.replaceState && SYMBOL_PARAM_RE.test(sym)) {
      const url = new URL(window.location.href);
      url.searchParams.set("symbol", sym);
      window.history.replaceState({}, "", url.toString());
    }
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

  const handleAskJarvis = async (message) =>
    apiJson("/api/jarvis/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, active_symbol: activeSymbol }),
    });

  const market = overview?.market;
  const feedDegraded = overview?.feed_health?.degraded || stockData?.feed_health?.degraded || Boolean(overviewError);
  const bp = stockData?.strategy_options?.strategies?.[selectedStrategy] || stockData?.blueprint;
  const effectiveStockData = stockData && bp ? { ...stockData, blueprint: bp } : stockData;
  const pred = stockData?.prediction;
  const snap = stockData?.snapshot;

  const quickExecuteBlueprint = async () => {
    if (!bp || !stockData) return;
    const riskAmt = (portfolio?.available_cash || 10000) * 0.01;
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
          <span>LIVE TRADING &amp; AI PREDICTOR</span>
        </div>

        <div className="ticker-strip">
          {(overview?.benchmarks || []).map((b) => {
            const isPos = b.pct_change >= 0;
            return (
              <button
                key={b.symbol}
                type="button"
                className="ticker-pill"
                onClick={() => handleSelectSymbol(b.symbol)}
                title={`Open ${b.display_name} live chart`}
              >
                <span style={{ fontWeight: 700, fontSize: 11, color: "var(--text-secondary)" }}>{b.short}</span>
                <span className="mono" style={{ fontWeight: 700 }}>{b.price.toLocaleString("en-IN")}</span>
                <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                  {isPos ? "▲ +" : "▼ "}{b.pct_change.toFixed(2)}%
                </span>
              </button>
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

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span className={`market-badge ${market?.is_open ? "live" : "closed"}`}>
            <span className="pulse-dot" />
            {market?.label || "CONNECTING LIVE FEED..."}
          </span>
          {feedDegraded && (
            <span className="badge badge-amber" style={{ fontSize: 9.5 }} title={overviewError || "Using fallback/delayed data source"}>
              Data delayed / fallback
            </span>
          )}
          {lastUpdatedIst && (
            <span className="mono" style={{ fontSize: 10, color: "var(--text-muted)" }} title="Last successful live refresh">
              Updated: {lastUpdatedIst}
            </span>
          )}
          <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>{istClock}</span>
          {portfolio && (
            <button type="button" className="btn btn-sm" onClick={() => setActiveTab("paper")}>
              <Briefcase size={12} className="cyan" />
              <span className="mono">₹{portfolio.total_equity.toLocaleString("en-IN")}</span>
              <span className={`mono ${portfolio.total_pnl >= 0 ? "pos" : "neg"}`}>
                ({portfolio.total_pnl >= 0 ? "+" : ""}₹{portfolio.total_pnl.toLocaleString("en-IN")})
              </span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setActiveTab("connectors")}
            title="Configure non-secret settings & view env var status"
          >
            <Plug size={12} className="cyan" /> API &amp; Keys
          </button>
        </div>
      </header>

      <nav className="nav-bar" aria-label="Primary sections">
        <div className="nav-tabs" role="tablist">
          {[
            ["terminal", BarChart3, "Terminal & AI Predictor"],
            ["sectors", Layers, "15 Sectors"],
            ["heatmaps", Flame, "Heatmaps & Matrix"],
            ["sharks", Building2, "Quant Engines & Flows"],
            ["backtest", Activity, "Backtest & Validation"],
            ["scanner", Radar, "Intraday Scanner"],
            ["paper", Briefcase, `Paper Desk (${portfolio?.open_positions?.length || 0})`],
            ["news", Newspaper, "News & Global"],
            ["connectors", Plug, "Plugins & CI"],
          ].map(([id, Icon, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={activeTab === id}
              className={`nav-tab ${activeTab === id ? "active" : ""}`}
              onClick={() => setActiveTab(id)}
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </div>

        <div className="search-wrap">
          <Search size={14} style={{ position: "absolute", left: 10, top: 8, color: "var(--text-muted)" }} />
          <input
            ref={searchInputRef}
            className="search-input"
            style={{ paddingRight: 28 }}
            placeholder="Search any NSE / US / Gold stock..."
            aria-label="Search market symbols"
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            onFocus={() => searchResults.length && setShowDropdown(true)}
            onBlur={() => setTimeout(() => setShowDropdown(false), 180)}
          />
          <span
            style={{
              position: "absolute",
              right: 8,
              top: 6,
              fontSize: 10,
              color: "var(--text-muted)",
              border: "1px solid var(--border)",
              borderRadius: 4,
              padding: "1px 5px",
              pointerEvents: "none",
            }}
          >
            /
          </span>
          {showDropdown && searchResults.length > 0 && (
            <div className="search-dropdown" role="listbox" aria-label="Symbol search results">
              {searchResults.map((item) => (
                <button
                  key={item.symbol}
                  type="button"
                  role="option"
                  aria-selected={item.symbol === activeSymbol}
                  className="search-item"
                  style={{ width: "100%", textAlign: "left", background: "transparent", border: "none", borderBottom: "1px solid rgba(30, 41, 59, 0.6)", color: "inherit" }}
                  onMouseDown={() => handleSelectSymbol(item.symbol)}
                  onClick={() => handleSelectSymbol(item.symbol)}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <SymbolLogo symbol={item.symbol} name={item.name} size={22} radius={6} />
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 13 }}>{item.symbol}</div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{item.name}</div>
                    </div>
                  </div>
                  <span className="badge badge-muted">{item.sector_name || item.sector}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </nav>

      <div className="workspace-grid">
        <main className="main-pane">
          {overview?.video_logic && (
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
                      type="button"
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
                        {isPos ? "▲ +" : "▼ "}{hw.pct_change.toFixed(2)}%
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <ErrorBoundary fallbackTitle="Workspace panel error">
            {activeTab === "terminal" && (
              <TerminalPage
                overview={overview}
                activeSymbol={activeSymbol}
                interval={interval}
                setIntervalVal={setIntervalVal}
                stockData={stockData}
                effectiveStockData={effectiveStockData}
                bp={bp}
                pred={pred}
                snap={snap}
                liveCandle={liveCandle}
                streamMode={streamMode}
                loadingStock={loadingStock}
                errorMsg={errorMsg}
                overlays={overlays}
                setOverlays={setOverlays}
                selectedStrategy={selectedStrategy}
                setSelectedStrategy={setSelectedStrategy}
                screenerData={screenerData}
                fiscalData={fiscalData}
                tvFallback={tvFallback}
                onSelectSymbol={handleSelectSymbol}
                onRefreshOverview={() => loadOverviewAndSectors(true)}
                onRefreshStock={() => loadStock(activeSymbol, interval, true)}
                onQuickExecute={quickExecuteBlueprint}
              />
            )}

            {activeTab === "sectors" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading 15 Sectors…</div>}>
                <SectorHeatmap
                  sectors={sectors}
                  onSelectStock={handleSelectSymbol}
                  onRefresh={() => loadSectors(true)}
                />
              </Suspense>
            )}

            {activeTab === "heatmaps" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Heatmaps &amp; Matrix…</div>}>
                <HeatmapsHub
                  heatmapData={heatmapData}
                  niftyBenchmark={overview?.benchmarks?.[0]}
                  onSelectStock={handleSelectSymbol}
                  onRefresh={() => loadHeatmaps(true)}
                />
              </Suspense>
            )}

            {activeTab === "sharks" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Quant Engines &amp; Flow Intel…</div>}>
                <SharksHub
                  sharksData={sharksData}
                  stockData={stockData}
                  onSelectStock={handleSelectSymbol}
                  onSelectStrategy={(id) => {
                    setSelectedStrategy(id);
                    setActiveTab("terminal");
                  }}
                  onRefresh={() => loadSharks(true)}
                />
              </Suspense>
            )}

            {activeTab === "backtest" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Backtester &amp; Validation…</div>}>
                <BacktestPanel symbol={activeSymbol} />
              </Suspense>
            )}

            {activeTab === "connectors" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Plugins &amp; CI…</div>}>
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

            {activeTab === "scanner" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Intraday Scanner…</div>}>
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
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Paper Desk…</div>}>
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
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading News &amp; Global Markets…</div>}>
                <NewsGlobalPage
                  activeSymbol={activeSymbol}
                  macroPolicy={macroPolicy}
                  newsItems={newsItems}
                  overview={overview}
                  onSelectSymbol={handleSelectSymbol}
                />
              </Suspense>
            )}
          </ErrorBoundary>
        </main>

        <ErrorBoundary fallbackTitle="Co-Pilot encountered an error">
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
        </ErrorBoundary>

        <button
          type="button"
          className="mobile-ai-fab"
          onClick={() => setMobileAiOpen(true)}
          aria-label="Open J.A.R.V.I.S. AI Copilot"
        >
          <Sparkles size={16} />
          <span>J.A.R.V.I.S. AI</span>
        </button>
      </div>
    </div>
  );
}

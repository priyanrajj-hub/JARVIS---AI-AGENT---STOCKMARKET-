import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  Bell,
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

function lazyWithRetry(importer) {
  return lazy(() =>
    importer().catch((err) => {
      const msg = String(err?.message || err || "");
      if (typeof window !== "undefined" && /dynamically imported module|loading chunk|module script failed/i.test(msg)) {
        const key = "jarvis_chunk_reload_at";
        const last = Number(sessionStorage.getItem(key) || "0");
        if (Date.now() - last > 15000) {
          sessionStorage.setItem(key, String(Date.now()));
          window.location.reload();
          return new Promise(() => {});
        }
      }
      throw err;
    })
  );
}

const SectorHeatmap = lazyWithRetry(() => import("./components/SectorHeatmap"));
const CircuitBounceAiPanel = lazyWithRetry(() => import("./components/CircuitBounceAiPanel"));
const ScannerView = lazyWithRetry(() => import("./components/ScannerView"));
const PaperDesk = lazyWithRetry(() => import("./components/PaperDesk"));
const HeatmapsHub = lazyWithRetry(() => import("./components/HeatmapsHub"));
const ConnectorsHub = lazyWithRetry(() => import("./components/ConnectorsHub"));
const SharksHub = lazyWithRetry(() => import("./components/SharksHub"));
const BacktestPanel = lazyWithRetry(() => import("./components/BacktestPanel"));
const NewsGlobalPage = lazyWithRetry(() => import("./pages/NewsGlobalPage"));
const AlertsHub = lazyWithRetry(() => import("./components/AlertsHub"));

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
  const [scannerRegion, setScannerRegion] = useState("ALL");
  const [hwMarket, setHwMarket] = useState(() => {
    if (typeof window !== "undefined") {
      const s = new URLSearchParams(window.location.search).get("symbol")?.trim()?.toUpperCase() || "";
      if (s && !s.endsWith(".NS") && !s.endsWith(".BO") && !s.startsWith("^") && !s.includes("=")) return "US";
    }
    return "IN";
  });
  const [usHeavyweights, setUsHeavyweights] = useState([]);
  const [usHeatmapData, setUsHeatmapData] = useState(null);
  const [usHeatmapLoading, setUsHeatmapLoading] = useState(false);

  // Stock Price Alerts (browser localStorage + backend SQLite sync)
  const [alerts, setAlerts] = useState(() => {
    try {
      const saved = localStorage.getItem("jarvis_price_alerts_v1");
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });
  const [checkingAlerts, setCheckingAlerts] = useState(false);
  const [alertToasts, setAlertToasts] = useState([]);
  const [quickAlertModal, setQuickAlertModal] = useState(null);
  const [quickAlertTarget, setQuickAlertTarget] = useState("");
  const [quickAlertCond, setQuickAlertCond] = useState("ABOVE");
  const [quickAlertNote, setQuickAlertNote] = useState("");
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [notifPermission, setNotifPermission] = useState(() => {
    if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
    return Notification.permission;
  });

  const [overlays, setOverlays] = useState({
    vwap: true,
    ema: false,
    cpr: false,
    zones: false,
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
    tickertapeData,
    usIntel,
    yahooFundamentals,
    fiscalData,
    tvFallback,
    loadingStock,
    loadingScanner,
    errorMsg,
    overviewError,
    lastUpdatedIst,
    tickLatencyMs,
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
    const isUs = activeSymbol && !activeSymbol.endsWith(".NS") && !activeSymbol.endsWith(".BO") && !activeSymbol.startsWith("^") && !activeSymbol.includes("=");
    if (isUs) setHwMarket("US");
    else if (activeSymbol.endsWith(".NS") || activeSymbol.endsWith(".BO")) setHwMarket("IN");
  }, [activeSymbol]);

  useEffect(() => {
    if (hwMarket === "US" && usHeavyweights.length === 0) {
      apiJson("/api/us/heavyweights")
        .then((d) => {
          if (Array.isArray(d?.items)) setUsHeavyweights(d.items);
        })
        .catch(() => {});
    }
  }, [hwMarket, usHeavyweights.length]);

  const loadUsHeatmaps = useCallback(async (force = false) => {
    setUsHeatmapLoading(true);
    try {
      const data = await apiJson(`/api/us/heatmaps?force=${force}`);
      if (data?.treemap) setUsHeatmapData(data);
    } catch {
      // ignore transient error
    } finally {
      setUsHeatmapLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === "sectors_in" && sectors.length === 0) loadSectors(false);
    else if (activeTab === "heatmaps_in" && !heatmapData) loadHeatmaps(false);
    else if (activeTab === "heatmaps_us" && !usHeatmapData) loadUsHeatmaps(false);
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
          if (document.activeElement === searchInputRef.current) {
            setShowDropdown(true);
          }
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

  useEffect(() => {
    setShowDropdown(false);
  }, [activeTab]);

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

  const alertsRef = React.useRef(alerts);
  useEffect(() => {
    alertsRef.current = alerts;
    try {
      localStorage.setItem("jarvis_price_alerts_v1", JSON.stringify(alerts));
    } catch {
      // ignore storage quota errors
    }
  }, [alerts]);

  const playAlertChime = useCallback(() => {
    if (!soundEnabled || typeof window === "undefined") return;
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      osc.frequency.setValueAtTime(1174, ctx.currentTime + 0.12);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.36);
    } catch {
      // ignore autoplay blocks
    }
  }, [soundEnabled]);

  const pushAlertToasts = useCallback(
    (triggered = []) => {
      if (!triggered.length) return;
      playAlertChime();
      setAlertToasts((prev) => [
        ...triggered.map((t) => ({
          uid: `${t.id}-${Date.now()}-${Math.random()}`,
          symbol: t.symbol,
          condition: t.condition,
          price: t.triggered_price ?? t.current_price,
          currency: t.currency,
          note: t.note,
        })),
        ...prev,
      ].slice(0, 4));
      if (typeof window !== "undefined" && "Notification" in window && Notification.permission === "granted") {
        triggered.forEach((t) => {
          const symC = t.currency === "USD" ? "$" : "₹";
          try {
            new Notification(`J.A.R.V.I.S. Alert: ${t.symbol}`, {
              body: `Hit ${symC}${Number(t.triggered_price ?? t.current_price).toFixed(2)} (${t.condition} ${symC}${Number(t.target_price || 0).toFixed(2)})`,
              icon: "/images/jarvis-emblem.webp",
            });
          } catch {
            // ignore notification errors
          }
        });
      }
    },
    [playAlertChime]
  );

  const checkAlertsNow = useCallback(async () => {
    setCheckingAlerts(true);
    try {
      const localList = alertsRef.current || [];
      let res = await apiJson("/api/alerts/check", { method: "POST" });
      // Serverless cold-start guard: if ephemeral /tmp recycled, re-sync client alerts before overwriting state.
      if (Array.isArray(res.alerts) && res.alerts.length === 0 && localList.length > 0) {
        await apiJson("/api/alerts/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ alerts: localList }),
        });
        res = await apiJson("/api/alerts/check", { method: "POST" });
      }
      if (Array.isArray(res.alerts) && (res.alerts.length > 0 || localList.length === 0)) {
        setAlerts(res.alerts);
      }
      if (res.newly_triggered?.length) pushAlertToasts(res.newly_triggered);
    } catch {
      // ignore transient errors
    } finally {
      setCheckingAlerts(false);
    }
  }, [pushAlertToasts]);

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const savedRaw = localStorage.getItem("jarvis_price_alerts_v1");
        const saved = savedRaw ? JSON.parse(savedRaw) : [];
        if (Array.isArray(saved) && saved.length > 0) {
          const synced = await apiJson("/api/alerts/sync", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ alerts: saved }),
          });
          if (mounted && Array.isArray(synced.alerts)) setAlerts(synced.alerts);
        } else {
          const list = await apiJson("/api/alerts");
          if (mounted && Array.isArray(list.alerts)) setAlerts(list.alerts);
        }
      } catch {
        // ignore offline errors
      }
    })();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") checkAlertsNow();
    }, 30000);
    return () => {
      mounted = false;
      window.clearInterval(id);
    };
  }, [checkAlertsNow]);

  const handleRequestNotifPermission = async () => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    try {
      setNotifPermission(await Notification.requestPermission());
    } catch {
      // ignore
    }
  };

  const handleCreateAlert = async (payload) => {
    const res = await apiJson("/api/alerts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (Array.isArray(res.alerts)) setAlerts(res.alerts);
    return res.alert;
  };

  const handleUpdateAlertStatus = async (id, status) => {
    try {
      const res = await apiJson(`/api/alerts/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (res.alert) {
        setAlerts((prev) => prev.map((a) => (a.id === id ? { ...a, ...res.alert } : a)));
      }
    } catch {
      // Serverless /tmp container recycle: update locally and re-sync.
      setAlerts((prev) => {
        const next = prev.map((a) => (a.id === id ? { ...a, status } : a));
        apiJson("/api/alerts/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ alerts: next }),
        }).catch(() => {});
        return next;
      });
    }
  };

  const handleDeleteAlert = async (id) => {
    setAlerts((prev) => prev.filter((a) => a.id !== id));
    try {
      await apiJson(`/api/alerts/${id}`, { method: "DELETE" });
    } catch {
      // Ignore 404 when a different ephemeral serverless container handles DELETE.
    }
  };

  const openQuickAlert = (symbol, price, currency = "INR", name = "") => {
    setQuickAlertModal({ symbol, price: Number(price || 0), currency, name });
    setQuickAlertCond("ABOVE");
    setQuickAlertTarget(price > 0 ? (Number(price) * 1.02).toFixed(2) : "");
    setQuickAlertNote("");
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
  const effectiveStockData = useMemo(
    () => (stockData && bp ? { ...stockData, blueprint: bp } : stockData),
    [stockData, bp]
  );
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
          background: "#090c11",
          borderBottom: "1px solid rgba(255, 255, 255, 0.06)",
          color: "#64748b",
          fontSize: 9.5,
          padding: "2px 12px",
          textAlign: "center",
          lineHeight: 1.3,
        }}
      >
        Educational &amp; paper-trading terminal · Not investment advice or SEBI-registered · Data may be delayed.
      </div>

      <header className="top-bar">
        <div className="brand">
          <img
            src="/images/jarvis-emblem.webp"
            alt="J.A.R.V.I.S."
            width={22}
            height={22}
            style={{ borderRadius: 6, objectFit: "cover", border: "1px solid rgba(34, 211, 238, 0.4)" }}
          />
          <span className="brand-badge">JARVIS</span>
          <span style={{ color: "#94a3b8", fontSize: 11, fontWeight: 700, letterSpacing: "0.04em" }}>AI TERMINAL</span>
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
                <span style={{ fontWeight: 700, fontSize: 10.5, color: "#94a3b8" }}>{b.short}</span>
                <span className="mono" style={{ fontWeight: 700 }}>{b.price.toLocaleString("en-IN")}</span>
                <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 10.5, fontWeight: 700 }}>
                  {isPos ? "+" : ""}{b.pct_change.toFixed(2)}%
                </span>
              </button>
            );
          })}
          {overview?.breadth && (
            <div className="ticker-pill" style={{ cursor: "default" }}>
              <span style={{ fontSize: 10, color: "#64748b" }}>A/D</span>
              <span className="mono pos" style={{ fontWeight: 700 }}>{overview.breadth.advances}↑</span>
              <span className="mono neg" style={{ fontWeight: 700 }}>{overview.breadth.declines}↓</span>
            </div>
          )}
        </div>

        <div className="top-bar-status">
          <span
            className={`market-badge ${market?.is_open ? "live" : "closed"}`}
            style={{ padding: "2px 8px", fontSize: 9.5 }}
            title={market?.label || "Feed status"}
          >
            <span className="pulse-dot" />
            {market?.is_open ? "LIVE" : "CLOSED"}
          </span>
          {feedDegraded && (
            <span className="badge badge-amber" style={{ fontSize: 9 }} title={overviewError || "Using fallback/delayed data source"}>
              Delayed
            </span>
          )}
          <span className="mono" style={{ fontSize: 10.5, color: "#64748b" }} title={lastUpdatedIst ? `Updated ${lastUpdatedIst}` : "IST Clock"}>
            {istClock}
          </span>
          {portfolio && (
            <button type="button" className="btn btn-sm" style={{ padding: "3px 8px", fontSize: 10.5, borderRadius: 6 }} onClick={() => setActiveTab("paper")}>
              <Briefcase size={11} className="cyan" />
              <span className="mono">₹{portfolio.total_equity.toLocaleString("en-IN")}</span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm"
            style={{ padding: "3px 8px", fontSize: 10.5, borderRadius: 6 }}
            onClick={() => setActiveTab("connectors")}
            title="Configure non-secret settings & view env var status"
          >
            <Plug size={11} className="cyan" /> Keys
          </button>
        </div>
      </header>

      <nav className="nav-bar" aria-label="Primary sections">
        <div className="nav-tabs" role="tablist">
          {[
            ["terminal", BarChart3, "Terminal"],
            ["bounce_ai", Sparkles, "Bounce AI"],
            ["sectors_in", Layers, "IN Sectors"],
            ["sectors_us", Layers, "US Sectors"],
            ["heatmaps_in", Flame, "IN Heatmap"],
            ["heatmaps_us", Flame, "US Heatmap"],
            ["sharks", Building2, "Quants"],
            ["backtest", Activity, "Backtest"],
            ["scanner", Radar, "Screener"],
            ["alerts", Bell, `Alerts (${alerts.filter((a) => a.status === "ACTIVE").length})`],
            ["paper", Briefcase, `Paper (${portfolio?.open_positions?.length || 0})`],
            ["news", Newspaper, "News"],
            ["connectors", Plug, "Plugins"],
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
          {activeTab === "terminal" && (overview?.video_logic ? (
            <div className="card compact-ticker-strip" style={{ minHeight: 36 }} title={hwMarket === "US" ? "Top 8 US mega-cap heavyweights by market cap" : overview.video_logic.regime_reason}>
              <div style={{ display: "inline-flex", gap: 3, flexShrink: 0 }}>
                <button type="button" className={`chip ${hwMarket === "IN" ? "active" : ""}`} style={{ padding: "1px 6px", fontSize: 9.5 }} onClick={() => setHwMarket("IN")}>IN</button>
                <button type="button" className={`chip ${hwMarket === "US" ? "active" : ""}`} style={{ padding: "1px 6px", fontSize: 9.5 }} onClick={() => setHwMarket("US")}>US</button>
              </div>
              {hwMarket === "IN" ? (
                <>
                  <span className={`badge ${overview.video_logic.is_sideways_conflict ? "badge-amber" : "badge-cyan"}`} style={{ fontSize: 9.5, flexShrink: 0 }}>
                    {overview.video_logic.market_regime}
                  </span>
                  <span className="badge badge-muted" style={{ fontSize: 9.5, flexShrink: 0 }}>
                    Nifty: {overview.video_logic.nifty_sentiment?.label}
                  </span>
                  <span style={{ width: 1, height: 14, background: "var(--border-accent)", flexShrink: 0, margin: "0 2px" }} />
                  {(overview.video_logic.heavyweights || []).map((hw) => {
                    const isPos = hw.pct_change >= 0;
                    return (
                      <button
                        key={hw.symbol}
                        type="button"
                        className={`chip ${hw.symbol === activeSymbol ? "active" : ""}`}
                        onClick={() => handleSelectSymbol(hw.symbol)}
                        style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "2px 7px", fontSize: 10.5, flexShrink: 0 }}
                        title={`${hw.name} (${hw.nifty_weight}% Nifty Weight) — ${hw.sentiment}`}
                      >
                        <SymbolLogo symbol={hw.symbol} name={hw.name} size={14} radius={3} />
                        <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>{hw.short}</span>
                        <span style={{ color: "var(--text-muted)", fontSize: 9.5 }}>{hw.nifty_weight}%</span>
                        <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                          {isPos ? "+" : ""}{hw.pct_change.toFixed(2)}%
                        </span>
                      </button>
                    );
                  })}
                </>
              ) : (
                <>
                  <span className="badge badge-cyan" style={{ fontSize: 9.5, flexShrink: 0 }}>
                    US MEGA-CAPS
                  </span>
                  <span style={{ width: 1, height: 14, background: "var(--border-accent)", flexShrink: 0, margin: "0 2px" }} />
                  {usHeavyweights.length === 0 ? (
                    <span style={{ fontSize: 10.5, color: "var(--text-muted)" }}>Loading US mega-caps…</span>
                  ) : (
                    usHeavyweights.map((hw) => {
                      const isPos = hw.pct_change >= 0;
                      return (
                        <button
                          key={hw.symbol}
                          type="button"
                          className={`chip ${hw.symbol === activeSymbol ? "active" : ""}`}
                          onClick={() => handleSelectSymbol(hw.symbol)}
                          style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "2px 7px", fontSize: 10.5, flexShrink: 0 }}
                          title={`${hw.name} (${hw.weight_pct}% of Top-8 · $${hw.market_cap_t}T)`}
                        >
                          <SymbolLogo symbol={hw.symbol} name={hw.name} size={14} radius={3} />
                          <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>{hw.short}</span>
                          <span style={{ color: "var(--text-muted)", fontSize: 9.5 }}>{hw.weight_pct}%</span>
                          <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                            {isPos ? "+" : ""}{hw.pct_change.toFixed(2)}%
                          </span>
                        </button>
                      );
                    })
                  )}
                </>
              )}
            </div>
          ) : (
            <div className="card skeleton-box" style={{ minHeight: 36, padding: "6px 12px", opacity: 0.4 }} aria-hidden="true" />
          ))}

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
                tickLatencyMs={tickLatencyMs}
                streamMode={streamMode}
                loadingStock={loadingStock}
                errorMsg={errorMsg}
                overlays={overlays}
                setOverlays={setOverlays}
                selectedStrategy={selectedStrategy}
                setSelectedStrategy={setSelectedStrategy}
                screenerData={screenerData}
                tickertapeData={tickertapeData}
                usIntel={usIntel}
                yahooFundamentals={yahooFundamentals}
                fiscalData={fiscalData}
                tvFallback={tvFallback}
                onSelectSymbol={handleSelectSymbol}
                onRefreshOverview={() => loadOverviewAndSectors(true)}
                onRefreshStock={() => loadStock(activeSymbol, interval, true)}
                onQuickExecute={quickExecuteBlueprint}
                onQuickAlert={openQuickAlert}
                onCreateAlert={handleCreateAlert}
                onOpenUsScreener={() => {
                  setScannerRegion("US");
                  setActiveTab("scanner");
                }}
                onOpenRadar={() => setActiveTab("scanner")}
                onOpenBounceAi={() => setActiveTab("bounce_ai")}
              />
            )}

            {activeTab === "bounce_ai" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Early Bounce &amp; Circuit-Watch AI…</div>}>
                <CircuitBounceAiPanel
                  onSelectStock={handleSelectSymbol}
                  onQuickAlert={openQuickAlert}
                  onPlaceOrder={handlePlaceOrder}
                />
              </Suspense>
            )}

            {activeTab === "sectors_in" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading India 15 NSE Sectors…</div>}>
                <SectorHeatmap
                  key="sectors-in"
                  sectors={sectors}
                  lockedRegion="IN"
                  onSelectStock={handleSelectSymbol}
                  onRefresh={() => loadSectors(true)}
                />
              </Suspense>
            )}

            {activeTab === "sectors_us" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading US GICS Sectors…</div>}>
                <SectorHeatmap
                  key="sectors-us"
                  sectors={sectors}
                  lockedRegion="US"
                  onSelectStock={handleSelectSymbol}
                  onRefresh={() => loadSectors(true)}
                />
              </Suspense>
            )}

            {activeTab === "heatmaps_in" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading India NSE Heatmap…</div>}>
                <HeatmapsHub
                  key="heatmap-in"
                  region="IN"
                  heatmapData={heatmapData}
                  niftyBenchmark={overview?.benchmarks?.[0]}
                  onSelectStock={handleSelectSymbol}
                  onRefresh={() => loadHeatmaps(true)}
                />
              </Suspense>
            )}

            {activeTab === "heatmaps_us" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading US Market Heatmap…</div>}>
                {usHeatmapLoading && !usHeatmapData ? (
                  <div className="skeleton-box card" style={{ height: 420, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
                    Building US GICS market-cap treemap across 258 equities…
                  </div>
                ) : (
                  <HeatmapsHub
                    key="heatmap-us"
                    region="US"
                    heatmapData={usHeatmapData}
                    niftyBenchmark={overview?.us_indices?.[0]}
                    onSelectStock={handleSelectSymbol}
                    onRefresh={() => loadUsHeatmaps(true)}
                  />
                )}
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
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading P/E &amp; US Screener…</div>}>
                <ScannerView
                  items={scannerItems}
                  filter={scannerFilter}
                  loading={loadingScanner}
                  initialRegion={scannerRegion}
                  onFilterChange={(f) => {
                    setScannerFilter(f);
                    loadScanner(f, false);
                  }}
                  onCustomScan={(custom) => loadScanner(scannerFilter, false, custom)}
                  onRefresh={() => loadScanner(scannerFilter, true)}
                  onSelectStock={handleSelectSymbol}
                  onPlaceOrder={handlePlaceOrder}
                  onQuickAlert={openQuickAlert}
                />
              </Suspense>
            )}

            {activeTab === "alerts" && (
              <Suspense fallback={<div className="skeleton-box card" style={{ padding: 20 }}>Loading Price Alerts…</div>}>
                <AlertsHub
                  alerts={alerts}
                  activeSymbol={stockData?.symbol || activeSymbol}
                  activePrice={stockData?.price || 0}
                  activeCurrency={stockData?.currency || "INR"}
                  notifPermission={notifPermission}
                  soundEnabled={soundEnabled}
                  checking={checkingAlerts}
                  onToggleSound={() => setSoundEnabled((v) => !v)}
                  onRequestNotifPermission={handleRequestNotifPermission}
                  onCreateAlert={handleCreateAlert}
                  onUpdateStatus={handleUpdateAlertStatus}
                  onDeleteAlert={handleDeleteAlert}
                  onCheckNow={checkAlertsNow}
                  onSelectStock={handleSelectSymbol}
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

      {alertToasts.length > 0 && (
        <div className="toast-stack" role="status" aria-live="polite">
          {alertToasts.map((t) => {
            const symC = t.currency === "USD" ? "$" : "₹";
            return (
              <div key={t.uid} className="alert-toast">
                <div>
                  <div style={{ fontWeight: 800, fontSize: 12, color: "var(--amber)" }}>
                    ALERT HIT · {t.symbol}
                  </div>
                  <div className="mono" style={{ fontSize: 11 }}>
                    {symC}{Number(t.price || 0).toFixed(2)} ({t.condition}){t.note ? ` — ${t.note}` : ""}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label="Dismiss alert toast"
                  onClick={() => setAlertToasts((prev) => prev.filter((x) => x.uid !== t.uid))}
                >
                  ×
                </button>
              </div>
            );
          })}
        </div>
      )}

      {quickAlertModal && (
        <div className="modal-backdrop" onClick={() => setQuickAlertModal(null)}>
          <form
            className="card modal-card"
            onClick={(e) => e.stopPropagation()}
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await handleCreateAlert({
                  symbol: quickAlertModal.symbol,
                  name: quickAlertModal.name,
                  currency: quickAlertModal.currency,
                  condition: quickAlertCond,
                  target_price: Number(quickAlertTarget),
                  baseline_price: quickAlertModal.price || undefined,
                  note: quickAlertNote,
                  notify_browser: true,
                });
                setQuickAlertModal(null);
                setActiveTab("alerts");
              } catch (err) {
                alert(err.message);
              }
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <div style={{ fontWeight: 800, fontSize: 14, display: "flex", alignItems: "center", gap: 6 }}>
                <Bell size={15} className="amber" /> Set Alert — {quickAlertModal.symbol}
              </div>
              <button type="button" className="btn btn-sm" onClick={() => setQuickAlertModal(null)}>Close</button>
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 10 }}>
              Current LTP: <strong className="mono">{quickAlertModal.currency === "USD" ? "$" : "₹"}{quickAlertModal.price}</strong>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginBottom: 8 }}>
              <div>
                <label htmlFor="qa-cond" className="metric-label">Condition</label>
                <select id="qa-cond" className="input-field" style={{ width: "100%" }} value={quickAlertCond} onChange={(e) => setQuickAlertCond(e.target.value)}>
                  <option value="ABOVE">Price Above (≥)</option>
                  <option value="BELOW">Price Below (≤)</option>
                  <option value="CROSS">Crosses Target</option>
                </select>
              </div>
              <div>
                <label htmlFor="qa-tgt" className="metric-label">Target Price</label>
                <input id="qa-tgt" type="number" step="0.01" min="0.01" className="input-field mono" style={{ width: "100%" }} value={quickAlertTarget} onChange={(e) => setQuickAlertTarget(e.target.value)} required />
              </div>
            </div>
            <div style={{ display: "flex", gap: 5, marginBottom: 10 }}>
              {[-5, -2, 2, 5].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  className="chip"
                  style={{ fontSize: 10 }}
                  onClick={() => {
                    setQuickAlertCond(pct >= 0 ? "ABOVE" : "BELOW");
                    if (quickAlertModal.price > 0) {
                      setQuickAlertTarget((quickAlertModal.price * (1 + pct / 100)).toFixed(2));
                    }
                  }}
                >
                  {pct > 0 ? `+${pct}%` : `${pct}%`}
                </button>
              ))}
            </div>
            <input
              className="input-field"
              style={{ width: "100%", marginBottom: 10 }}
              placeholder="Optional note (e.g. Breakout entry, Stop warning)"
              value={quickAlertNote}
              onChange={(e) => setQuickAlertNote(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" style={{ width: "100%" }}>
              Save Price Alert
            </button>
          </form>
        </div>
      )}
    </div>
  );
}

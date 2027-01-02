import { useCallback, useEffect, useRef, useState } from "react";
import { apiJson } from "./useApi";

const IS_VERCEL_HOST =
  typeof window !== "undefined" &&
  window.location.hostname.toLowerCase().endsWith(".vercel.app");

export function useLiveQuotes(activeSymbol, interval) {
  const [overview, setOverview] = useState(null);
  const [sectors, setSectors] = useState([]);
  const [scannerItems, setScannerItems] = useState([]);
  const [scannerFilter, setScannerFilter] = useState("all");
  const [stockData, setStockData] = useState(null);
  const [liveCandle, setLiveCandle] = useState(null);
  const [portfolio, setPortfolio] = useState(null);
  const [newsItems, setNewsItems] = useState([]);
  const [macroPolicy, setMacroPolicy] = useState(null);
  const [heatmapData, setHeatmapData] = useState(null);
  const [connectorsData, setConnectorsData] = useState(null);
  const [sharksData, setSharksData] = useState(null);
  const [screenerData, setScreenerData] = useState(null);
  const [tickertapeData, setTickertapeData] = useState(null);
  const [usIntel, setUsIntel] = useState(null);
  const [yahooFundamentals, setYahooFundamentals] = useState(null);
  const [fiscalData, setFiscalData] = useState(null);
  const [tvFallback, setTvFallback] = useState(null);

  const [loadingOverview, setLoadingOverview] = useState(false);
  const [loadingStock, setLoadingStock] = useState(false);
  const [loadingScanner, setLoadingScanner] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [overviewError, setOverviewError] = useState("");
  const [lastUpdatedIst, setLastUpdatedIst] = useState("");
  const [tickLatencyMs, setTickLatencyMs] = useState(null);
  const [streamMode, setStreamMode] = useState(IS_VERCEL_HOST ? "poll" : "connecting");

  const wsRef = useRef(null);
  const wsUnsupportedRef = useRef(IS_VERCEL_HOST);
  const pollInFlightRef = useRef(false);
  const marketOpenRef = useRef(false);
  const stockReqIdRef = useRef(0);
  const metaReqIdRef = useRef(0);
  const lastMetaSymRef = useRef("");
  const retryTimerRef = useRef(null);

  useEffect(() => {
    marketOpenRef.current = Boolean(overview?.market?.is_open);
  }, [overview?.market?.is_open]);

  const _stampNow = () => {
    setLastUpdatedIst(
      new Date().toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }) + " IST"
    );
  };

  const loadSectors = useCallback(async (force = false) => {
    try {
      const sec = await apiJson(`/api/sectors?force=${force}`);
      setSectors(sec.sectors || []);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadHeatmaps = useCallback(async (force = false) => {
    try {
      const hm = await apiJson(`/api/heatmaps?force=${force}`);
      if (hm) setHeatmapData(hm);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadConnectors = useCallback(async () => {
    try {
      const conn = await apiJson("/api/connectors");
      if (conn) setConnectorsData(conn);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadSharks = useCallback(async (force = false) => {
    try {
      const sh = await apiJson(`/api/sharks?force=${force}`);
      if (sh) setSharksData(sh);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadOverviewAndSectors = useCallback(async (force = false, includeSecondary = false) => {
    setLoadingOverview(true);
    setOverviewError("");
    try {
      const [ov, port] = await Promise.all([
        apiJson(`/api/market/overview?force=${force}`),
        apiJson("/api/paper/portfolio"),
      ]);
      setOverview(ov);
      setPortfolio(port);
      _stampNow();

      if (includeSecondary) {
        const [sec, hm, conn, sh] = await Promise.allSettled([
          apiJson(`/api/sectors?force=${force}`),
          apiJson(`/api/heatmaps?force=${force}`),
          apiJson("/api/connectors"),
          apiJson(`/api/sharks?force=${force}`),
        ]);
        if (sec.status === "fulfilled" && sec.value) setSectors(sec.value.sectors || []);
        if (hm.status === "fulfilled" && hm.value) setHeatmapData(hm.value);
        if (conn.status === "fulfilled" && conn.value) setConnectorsData(conn.value);
        if (sh.status === "fulfilled" && sh.value) setSharksData(sh.value);
      }
    } catch (err) {
      setOverviewError(err.message || "Market overview feed unavailable");
    } finally {
      setLoadingOverview(false);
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
    } catch {
      // ignore scanner transient error
    } finally {
      setLoadingScanner(false);
    }
  }, []);

  const loadStockMeta = useCallback(async (sym) => {
    const metaId = ++metaReqIdRef.current;
    lastMetaSymRef.current = sym;
    const [newsRes, scRes] = await Promise.allSettled([
      apiJson(`/api/news/macro?symbol=${encodeURIComponent(sym)}`),
      apiJson(`/api/screener/${encodeURIComponent(sym)}`),
    ]);
    if (metaId !== metaReqIdRef.current) return;
    if (newsRes.status === "fulfilled") {
      setNewsItems(newsRes.value.items || []);
      if (newsRes.value.policy_watch) setMacroPolicy(newsRes.value.policy_watch);
    }
    if (scRes.status === "fulfilled" && scRes.value) {
      setScreenerData(scRes.value.screener || null);
      setTickertapeData(scRes.value.tickertape || null);
      setUsIntel(scRes.value.us_intel || null);
      setYahooFundamentals(scRes.value.yahoo_fundamentals || null);
      setFiscalData(scRes.value.fiscal_scorecard || null);
      setTvFallback(scRes.value.tradingview_ta || null);
    }
  }, []);

  const loadStock = useCallback(async (sym, intv, force = false, silentRetry = true) => {
    const reqId = ++stockReqIdRef.current;
    if (retryTimerRef.current !== null) {
      window.clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    setLoadingStock(true);
    setErrorMsg("");
    setLiveCandle(null);
    if (force || lastMetaSymRef.current !== sym) {
      loadStockMeta(sym);
    }
    try {
      const detail = await apiJson(`/api/stock/${encodeURIComponent(sym)}?interval=${intv}&force=${force}`);
      if (reqId !== stockReqIdRef.current) return;
      setStockData(detail);
      _stampNow();
    } catch (err) {
      if (reqId !== stockReqIdRef.current) return;
      if (silentRetry) {
        retryTimerRef.current = window.setTimeout(() => {
          if (reqId === stockReqIdRef.current) {
            loadStock(sym, intv, true, false);
          }
        }, 1200);
      } else {
        setErrorMsg(err?.message || "Failed to load live feed");
      }
    } finally {
      if (reqId === stockReqIdRef.current) setLoadingStock(false);
    }
  }, [loadStockMeta]);

  useEffect(() => {
    loadOverviewAndSectors(false, false);
    return () => {
      if (retryTimerRef.current !== null) {
        window.clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
    };
  }, [loadOverviewAndSectors]);

  useEffect(() => {
    loadStock(activeSymbol, interval, false);
  }, [activeSymbol, interval, loadStock]);

  useEffect(() => {
    let closedByHook = false;
    let pollTimer = null;
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    let ws = null;

    const startPollingFallback = () => {
      if (closedByHook || pollTimer !== null) return;
      setStreamMode("poll");
      const ms = marketOpenRef.current ? 15000 : 35000;
      pollTimer = window.setInterval(async () => {
        if (closedByHook || pollInFlightRef.current || document.visibilityState === "hidden") return;
        pollInFlightRef.current = true;
        try {
          const [stk, ov] = await Promise.all([
            apiJson(`/api/stock/${encodeURIComponent(activeSymbol)}?interval=${interval}&force=false`).catch(() => null),
            apiJson("/api/market/overview?force=false").catch(() => null),
          ]);
          if (!closedByHook && stk) {
            setStockData(stk);
            setErrorMsg("");
            const candles = stk.series?.candles || [];
            if (candles.length) setLiveCandle(candles[candles.length - 1]);
            _stampNow();
          }
          if (!closedByHook && ov) setOverview(ov);
        } finally {
          pollInFlightRef.current = false;
        }
      }, ms);
    };

    if (wsUnsupportedRef.current) {
      startPollingFallback();
    } else {
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const wsUrl = `${proto}://${window.location.host}/ws/live/${encodeURIComponent(activeSymbol)}?interval=${interval}`;
      try {
        ws = new WebSocket(wsUrl);
        wsRef.current = ws;
        ws.onopen = () => {
          if (!closedByHook) setStreamMode("ws");
        };
        ws.onerror = () => {
          wsUnsupportedRef.current = true;
          startPollingFallback();
        };
        ws.onclose = () => {
          if (!closedByHook && !wsRef.current) return;
          startPollingFallback();
        };
        ws.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === "tick") {
              setLiveCandle(msg.latest_candle);
              if (typeof msg.tick_latency_ms === "number") setTickLatencyMs(msg.tick_latency_ms);
              _stampNow();
              setStockData((prev) =>
                prev && prev.symbol === msg.symbol
                  ? {
                      ...prev,
                      price: msg.price,
                      change: msg.change,
                      pct_change: msg.pct_change,
                      last_trade_ist: msg.last_trade_ist,
                      extended_hours: msg.extended_hours || prev.extended_hours,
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
              if (msg.portfolio) setPortfolio(msg.portfolio);
            }
          } catch {
            // ignore parse errors
          }
        };
      } catch {
        wsUnsupportedRef.current = true;
        startPollingFallback();
      }
    }

    return () => {
      closedByHook = true;
      if (pollTimer !== null) window.clearInterval(pollTimer);
      if (ws) {
        wsRef.current = null;
        ws.close();
      }
    };
  }, [activeSymbol, interval]);

  return {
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
    loadingOverview,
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
  };
}

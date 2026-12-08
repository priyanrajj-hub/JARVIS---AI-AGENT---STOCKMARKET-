import { useCallback, useEffect, useRef, useState } from "react";
import { apiJson } from "./useApi";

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
  const [fiscalData, setFiscalData] = useState(null);
  const [tvFallback, setTvFallback] = useState(null);

  const [loadingOverview, setLoadingOverview] = useState(false);
  const [loadingStock, setLoadingStock] = useState(false);
  const [loadingScanner, setLoadingScanner] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [overviewError, setOverviewError] = useState("");
  const [lastUpdatedIst, setLastUpdatedIst] = useState("");
  const [streamMode, setStreamMode] = useState("connecting");

  const wsRef = useRef(null);
  const pollInFlightRef = useRef(false);
  const marketOpenRef = useRef(false);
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

  const loadOverviewAndSectors = useCallback(async (force = false) => {
    setLoadingOverview(true);
    setOverviewError("");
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
      _stampNow();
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

  const loadStock = useCallback(async (sym, intv, force = false, silentRetry = true) => {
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
        _stampNow();
      } else {
        setErrorMsg(detailRes.reason?.message || "Failed to load live feed");
        if (silentRetry) {
          window.setTimeout(() => {
            loadStock(sym, intv, true, false);
          }, 1800);
        }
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

  useEffect(() => {
    let closedByHook = false;
    let pollTimer = null;
    if (wsRef.current) wsRef.current.close();
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${proto}://${window.location.host}/ws/live/${encodeURIComponent(activeSymbol)}?interval=${interval}`;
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

    try {
      ws = new WebSocket(wsUrl);
      wsRef.current = ws;
      ws.onopen = () => {
        if (!closedByHook) setStreamMode("ws");
      };
      ws.onerror = () => startPollingFallback();
      ws.onclose = () => startPollingFallback();
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "tick") {
            setLiveCandle(msg.latest_candle);
            _stampNow();
            setStockData((prev) =>
              prev && prev.symbol === msg.symbol
                ? { ...prev, price: msg.price, change: msg.change, pct_change: msg.pct_change, last_trade_ist: msg.last_trade_ist }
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
      startPollingFallback();
    }

    return () => {
      closedByHook = true;
      if (pollTimer !== null) window.clearInterval(pollTimer);
      ws?.close();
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
    fiscalData,
    tvFallback,
    loadingOverview,
    loadingStock,
    loadingScanner,
    errorMsg,
    overviewError,
    lastUpdatedIst,
    streamMode,
    loadOverviewAndSectors,
    loadScanner,
    loadStock,
  };
}

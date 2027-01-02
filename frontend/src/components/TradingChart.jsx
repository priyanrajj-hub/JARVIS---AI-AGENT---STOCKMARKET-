import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createChart, CrosshairMode } from "lightweight-charts";
import {
  Maximize2,
  Minus,
  MousePointer2,
  MoveUpRight,
  Ruler,
  SlidersHorizontal,
  Square,
  Trash2,
  TrendingUp,
  Undo2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

const DRAW_TOOLS = [
  { id: "cursor", label: "Crosshair / Pan", Icon: MousePointer2 },
  { id: "trendline", label: "Trendline (2 clicks)", Icon: TrendingUp },
  { id: "ray", label: "Projection Ray (2 clicks)", Icon: MoveUpRight },
  { id: "hline", label: "Horizontal Line (1 click)", Icon: Minus },
  { id: "fib", label: "Fib Retracement (2 clicks)", Icon: SlidersHorizontal },
  { id: "rect", label: "Supply/Demand Zone (2 clicks)", Icon: Square },
  { id: "measure", label: "Price Range Measure (2 clicks)", Icon: Ruler },
];

const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
const FIB_COLORS = ["#787b86", "#f23645", "#ff9800", "#089981", "#2962ff", "#9c27b0", "#787b86"];

function storageKey(sym) {
  return `jarvis_tv_drawings_v1:${String(sym || "DEFAULT").toUpperCase()}`;
}

export function buildTradingViewUrl(symbol = "", exchange = "") {
  const s = String(symbol || "").toUpperCase().trim();
  const special = {
    "^NSEI": "NSE:NIFTY",
    "^BSESN": "BSE:SENSEX",
    "^NSEBANK": "NSE:BANKNIFTY",
    "^CNXIT": "NSE:CNXIT",
    "^INDIAVIX": "NSE:INDIAVIX",
    "^GSPC": "SP:SPX",
    "^IXIC": "NASDAQ:IXIC",
    "^NDX": "NASDAQ:NDX",
    "^DJI": "DJ:DJI",
    "^RUT": "TVC:RUT",
    "GC=F": "COMEX:GC1!",
    "SI=F": "COMEX:SI1!",
    "CL=F": "NYMEX:CL1!",
    "BZ=F": "ICEEUR:BRN1!",
    "USDINR=X": "FX_IDC:USDINR",
    "BTC-USD": "BITSTAMP:BTCUSD",
    "ETH-USD": "BITSTAMP:ETHUSD",
    "SOL-USD": "COINBASE:SOLUSD",
  };
  let tvSym = special[s];
  if (!tvSym) {
    if (s.endsWith(".NS")) tvSym = `NSE:${s.slice(0, -3).replace("&", "_")}`;
    else if (s.endsWith(".BO")) tvSym = `BSE:${s.slice(0, -3).replace("&", "_")}`;
    else {
      const ex = String(exchange || "").toUpperCase();
      if (ex.includes("NYSE")) tvSym = `NYSE:${s}`;
      else if (ex.includes("NASDAQ") || ex.includes("NMS") || ex.includes("NGS")) tvSym = `NASDAQ:${s}`;
      else tvSym = s;
    }
  }
  return `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}`;
}

export default function TradingChart({ stockData, overlays, liveCandle, tickLatencyMs }) {
  const containerRef = useRef(null);
  const svgRef = useRef(null);
  const chartRef = useRef(null);
  const candleSeriesRef = useRef(null);
  const barStepRef = useRef(300);
  const userViewportRef = useRef(null);
  const viewportKeyRef = useRef("");
  const restoringRef = useRef(false);

  const [showExtHrs, setShowExtHrs] = useState(true);
  const [tool, setTool] = useState("cursor");
  const [drawings, setDrawings] = useState([]);
  const [draft, setDraft] = useState(null);
  const [, setRedrawTick] = useState(0);

  const symbol = stockData?.symbol || "";

  // Load saved drawings per symbol
  useEffect(() => {
    if (!symbol) return;
    try {
      const raw = localStorage.getItem(storageKey(symbol));
      setDrawings(raw ? JSON.parse(raw) : []);
    } catch {
      setDrawings([]);
    }
    setDraft(null);
  }, [symbol]);

  const persistDrawings = useCallback(
    (next) => {
      setDrawings(next);
      if (symbol) {
        try {
          localStorage.setItem(storageKey(symbol), JSON.stringify(next));
        } catch {
          // ignore quota error
        }
      }
    },
    [symbol]
  );

  // Cancel active drawing draft or revert to cursor on Escape
  useEffect(() => {
    const onEsc = (e) => {
      if (e.key === "Escape") {
        setDraft(null);
        setTool("cursor");
      }
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, []);

  // Filter extended-hours candles cleanly when Ext Hrs toggle is OFF
  const visibleCandles = useMemo(() => {
    const all = stockData?.series?.candles || [];
    if (showExtHrs) return all;
    const reg = all.filter((c) => !c.session || c.session === "REG");
    return reg.length ? reg : all;
  }, [stockData?.series?.candles, showExtHrs]);

  const visibleVolumes = useMemo(() => {
    const allowed = new Set(visibleCandles.map((c) => c.time));
    return (stockData?.series?.volumes || []).filter((v) => allowed.has(v.time));
  }, [stockData?.series?.volumes, visibleCandles]);

  // Estimate candle bar step in seconds for future-projection coordinate mapping
  useEffect(() => {
    if (visibleCandles.length >= 2) {
      const diffs = [];
      for (let i = Math.max(1, visibleCandles.length - 15); i < visibleCandles.length; i++) {
        const d = visibleCandles[i].time - visibleCandles[i - 1].time;
        if (d > 0 && d < 86400 * 5) diffs.push(d);
      }
      if (diffs.length) {
        diffs.sort((a, b) => a - b);
        barStepRef.current = diffs[Math.floor(diffs.length / 2)];
      }
    }
  }, [visibleCandles]);

  const seriesData = stockData?.series;
  const predData = stockData?.prediction;
  const snapData = stockData?.snapshot;
  const bpData = stockData?.blueprint;
  const chartInterval = stockData?.interval || "5m";

  // Build TradingView-style lightweight-charts instance (preserves user zoom/pan across ticks & toggles)
  useEffect(() => {
    if (!containerRef.current || !visibleCandles.length) return;
    const tf = chartInterval;
    const isDailyBar = tf === "1d" || tf === "3mo" || tf === "6mo" || tf === "1y";
    const isRangeView = tf === "1mo" || tf === "3mo" || tf === "6mo" || tf === "1y";
    const viewKey = `${symbol}|${tf}`;
    const isSameView = viewportKeyRef.current === viewKey;
    const savedRange = isSameView ? userViewportRef.current : null;

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height: 455,
      layout: {
        background: { color: "#131722" },
        textColor: "#d1d4dc",
        fontSize: 11,
        fontFamily: "-apple-system, BlinkMacSystemFont, 'Inter', 'Segoe UI', sans-serif",
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: "rgba(42, 46, 57, 0.52)" },
        horzLines: { color: "rgba(42, 46, 57, 0.52)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#758696", width: 1, style: 2, labelBackgroundColor: "#2a2e39" },
        horzLine: { color: "#758696", width: 1, style: 2, labelBackgroundColor: "#2a2e39" },
      },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: true },
      handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: { time: true, price: true } },
      rightPriceScale: {
        borderColor: "#2a2e39",
        scaleMargins: { top: 0.08, bottom: 0.2 },
      },
      timeScale: {
        borderColor: "#2a2e39",
        timeVisible: !isDailyBar,
        secondsVisible: false,
        rightOffset: 16,
        barSpacing: isRangeView ? 6 : 8,
        minBarSpacing: 1.5,
      },
      localization: {
        timeFormatter: (timestamp) => {
          const d = new Date(timestamp * 1000);
          return d.toLocaleString(
            "en-IN",
            isDailyBar
              ? { timeZone: "Asia/Kolkata", year: "numeric", month: "short", day: "numeric" }
              : { timeZone: "Asia/Kolkata", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }
          );
        },
      },
    });

    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#26a69a",
      downColor: "#ef5350",
      borderUpColor: "#26a69a",
      borderDownColor: "#ef5350",
      wickUpColor: "#26a69a",
      wickDownColor: "#ef5350",
    });
    candleSeries.setData(visibleCandles);
    candleSeriesRef.current = candleSeries;

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
      lastValueVisible: false,
      priceLineVisible: false,
    });
    volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
    volumeSeries.setData(visibleVolumes);

    const allowedTimes = new Set(visibleCandles.map((c) => c.time));
    const filterLine = (arr) => (arr || []).filter((p) => allowedTimes.has(p.time));

    if (overlays.vwap) {
      const vwapS = chart.addLineSeries({
        color: "#f59e0b",
        lineWidth: 1.5,
        priceLineVisible: false,
        lastValueVisible: true,
        title: "VWAP",
      });
      vwapS.setData(filterLine(seriesData?.vwap));
    }

    if (overlays.ema) {
      const e9 = chart.addLineSeries({
        color: "#2962ff",
        lineWidth: 1,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "EMA9",
      });
      e9.setData(filterLine(seriesData?.ema9));

      const e21 = chart.addLineSeries({
        color: "#ab47bc",
        lineWidth: 1,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "EMA21",
      });
      e21.setData(filterLine(seriesData?.ema21));
    }

    if (overlays.bb) {
      const bbU = chart.addLineSeries({
        color: "rgba(120, 123, 134, 0.5)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
      });
      bbU.setData(filterLine(seriesData?.bb_upper));
      const bbL = chart.addLineSeries({
        color: "rgba(120, 123, 134, 0.5)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
      });
      bbL.setData(filterLine(seriesData?.bb_lower));
    }

    // AI Trajectory Cone (clean minimal axis — only median projects a single tag)
    if (overlays.forecast && predData?.cone?.length) {
      const cone = predData.cone;
      const bias = predData.bias || "NEUTRAL";
      const projColor = bias === "BULLISH" ? "#26a69a" : bias === "BEARISH" ? "#ef5350" : "#2962ff";

      const upperS = chart.addLineSeries({
        color: "rgba(38, 166, 154, 0.42)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
      });
      upperS.setData(cone.map((c) => ({ time: c.time, value: c.upper })));

      const medS = chart.addLineSeries({
        color: projColor,
        lineWidth: 2,
        lineStyle: 0,
        lastValueVisible: true,
        priceLineVisible: false,
        title: "Proj",
      });
      medS.setData(cone.map((c) => ({ time: c.time, value: c.median })));
      if (cone.length >= 2) {
        const endVal = cone[cone.length - 1].median;
        try {
          medS.setMarkers([
            { time: cone[0].time, position: "aboveBar", color: "#d1d4dc", shape: "circle", text: "" },
            {
              time: cone[cone.length - 1].time,
              position: bias === "BEARISH" ? "belowBar" : "aboveBar",
              color: projColor,
              shape: bias === "BEARISH" ? "arrowDown" : "arrowUp",
              text: `${endVal}`,
            },
          ]);
        } catch {
          // ignore marker edge case
        }
      }

      const lowerS = chart.addLineSeries({
        color: "rgba(239, 83, 80, 0.42)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
      });
      lowerS.setData(cone.map((c) => ({ time: c.time, value: c.lower })));
    }

    // CPR + PDH/PDL — subtle lines without flooding right axis
    const cpr = snapData?.cpr;
    if (overlays.cpr && cpr?.pivot) {
      candleSeries.createPriceLine({ price: cpr.tc, color: "rgba(41,98,255,0.45)", lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "TC" });
      candleSeries.createPriceLine({ price: cpr.pivot, color: "rgba(41,98,255,0.75)", lineWidth: 1, lineStyle: 0, axisLabelVisible: true, title: "P" });
      candleSeries.createPriceLine({ price: cpr.bc, color: "rgba(41,98,255,0.45)", lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "BC" });
      if (cpr.pdh) candleSeries.createPriceLine({ price: cpr.pdh, color: "rgba(245,158,11,0.45)", lineWidth: 1, lineStyle: 3, axisLabelVisible: false, title: "PDH" });
      if (cpr.pdl) candleSeries.createPriceLine({ price: cpr.pdl, color: "rgba(245,158,11,0.45)", lineWidth: 1, lineStyle: 3, axisLabelVisible: false, title: "PDL" });
    }

    // Support & Resistance Zones (clean quiet lines)
    const srZones = snapData?.sr_zones;
    if (overlays.zones && srZones) {
      (srZones.support || []).forEach((z, idx) => {
        candleSeries.createPriceLine({ price: z.high, color: "rgba(38,166,154,0.6)", lineWidth: 1, lineStyle: 1, axisLabelVisible: false, title: `S${idx + 1}` });
      });
      (srZones.resistance || []).forEach((z, idx) => {
        candleSeries.createPriceLine({ price: z.low, color: "rgba(239,83,80,0.6)", lineWidth: 1, lineStyle: 1, axisLabelVisible: false, title: `R${idx + 1}` });
      });
    }

    // Trade Plan SL / T1 / T2
    const bp = bpData;
    if (overlays.levels && bp) {
      candleSeries.createPriceLine({ price: bp.stop_loss, color: "#ef5350", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "SL" });
      candleSeries.createPriceLine({ price: bp.target_1, color: "rgba(38,166,154,0.8)", lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "T1" });
      candleSeries.createPriceLine({ price: bp.target_2, color: "#26a69a", lineWidth: 1, lineStyle: 0, axisLabelVisible: true, title: "T2" });
    }

    const totalBars = visibleCandles.length;
    const futureBars = overlays.forecast && predData?.cone?.length ? predData.cone.length : 0;
    restoringRef.current = true;
    if (savedRange && Number.isFinite(savedRange.from) && Number.isFinite(savedRange.to)) {
      chart.timeScale().setVisibleLogicalRange(savedRange);
    } else if (isRangeView && totalBars > 0) {
      const r = { from: 0, to: totalBars + futureBars + 3 };
      chart.timeScale().setVisibleLogicalRange(r);
      userViewportRef.current = r;
    } else if (totalBars > 0) {
      const r = { from: Math.max(0, totalBars - 88), to: totalBars + futureBars + 6 };
      chart.timeScale().setVisibleLogicalRange(r);
      userViewportRef.current = r;
    } else {
      chart.timeScale().fitContent();
    }
    viewportKeyRef.current = viewKey;
    restoringRef.current = false;

    // Keep SVG annotation overlay locked to chart pan/zoom AND remember user viewport
    const bumpRedraw = () => setRedrawTick((t) => t + 1);
    const onLogicalRange = (rng) => {
      if (!restoringRef.current && rng && Number.isFinite(rng.from) && Number.isFinite(rng.to)) {
        userViewportRef.current = { from: rng.from, to: rng.to };
      }
      bumpRedraw();
    };
    chart.timeScale().subscribeVisibleTimeRangeChange(bumpRedraw);
    chart.timeScale().subscribeVisibleLogicalRangeChange(onLogicalRange);

    const handleResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
        bumpRedraw();
      }
    };
    window.addEventListener("resize", handleResize);
    let ro = null;
    if (typeof ResizeObserver !== "undefined" && containerRef.current) {
      ro = new ResizeObserver(handleResize);
      ro.observe(containerRef.current);
    }

    return () => {
      window.removeEventListener("resize", handleResize);
      ro?.disconnect();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
    };
  }, [visibleCandles, visibleVolumes, seriesData, predData, snapData, bpData, symbol, chartInterval, overlays]);

  // Smooth live tick candle update without rebuilding chart
  useEffect(() => {
    if (liveCandle && candleSeriesRef.current) {
      if (!showExtHrs && liveCandle.session && liveCandle.session !== "REG") return;
      try {
        candleSeriesRef.current.update(liveCandle);
      } catch {
        // Ignore out-of-order candle across symbol/interval change
      }
    }
  }, [liveCandle, showExtHrs]);

  // Coordinate conversion between pixel (x,y) <-> data (time, price), supporting future whitespace
  const pxToData = useCallback(
    (x, y) => {
      const chart = chartRef.current;
      const series = candleSeriesRef.current;
      if (!chart || !series || !visibleCandles.length) return null;
      const price = series.coordinateToPrice(y);
      if (price == null || !Number.isFinite(price)) return null;
      let t = chart.timeScale().coordinateToTime(x);
      if (t == null) {
        const log = chart.timeScale().coordinateToLogical(x);
        if (log == null) return null;
        const lastIdx = visibleCandles.length - 1;
        const lastT = visibleCandles[lastIdx].time;
        t = Math.round(lastT + (log - lastIdx) * barStepRef.current);
      }
      return { time: Number(t), price: Number(price) };
    },
    [visibleCandles]
  );

  const dataToPx = useCallback(
    (pt) => {
      const chart = chartRef.current;
      const series = candleSeriesRef.current;
      if (!chart || !series || !pt || !visibleCandles.length) return null;
      const y = series.priceToCoordinate(pt.price);
      if (y == null) return null;
      let x = chart.timeScale().timeToCoordinate(pt.time);
      if (x == null) {
        const lastIdx = visibleCandles.length - 1;
        const lastT = visibleCandles[lastIdx].time;
        const step = Math.max(1, barStepRef.current);
        const estLog = lastIdx + (pt.time - lastT) / step;
        x = chart.timeScale().logicalToCoordinate(estLog);
      }
      if (x == null) return null;
      return { x: Number(x), y: Number(y) };
    },
    [visibleCandles]
  );

  const handleCanvasClick = (e) => {
    if (tool === "cursor" || !svgRef.current) return;
    const rect = svgRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const pt = pxToData(x, y);
    if (!pt) return;

    if (tool === "hline") {
      persistDrawings([...drawings, { id: Date.now(), type: "hline", p1: pt }]);
      setTool("cursor");
      return;
    }

    if (!draft) {
      setDraft({ type: tool, p1: pt, p2: pt });
    } else {
      persistDrawings([...drawings, { id: Date.now(), type: tool, p1: draft.p1, p2: pt }]);
      setDraft(null);
      setTool("cursor");
    }
  };

  const handleCanvasMove = (e) => {
    if (!draft || !svgRef.current) return;
    const rect = svgRef.current.getBoundingClientRect();
    const pt = pxToData(e.clientX - rect.left, e.clientY - rect.top);
    if (pt) setDraft((d) => (d ? { ...d, p2: pt } : null));
  };

  const handleZoom = (factor) => {
    const chart = chartRef.current;
    if (!chart) return;
    const vr = chart.timeScale().getVisibleLogicalRange();
    if (!vr) return;
    const mid = (vr.from + vr.to) / 2;
    const half = Math.max(8, ((vr.to - vr.from) / 2) * factor);
    const next = { from: mid - half, to: mid + half };
    userViewportRef.current = next;
    chart.timeScale().setVisibleLogicalRange(next);
  };

  const renderShape = (d, isDraft = false) => {
    const a = dataToPx(d.p1);
    const b = d.p2 ? dataToPx(d.p2) : null;
    if (!a) return null;
    const svgW = svgRef.current?.clientWidth || 1000;
    const priceAxisW = 68;
    const rightX = Math.max(0, svgW - priceAxisW);
    const currSym = stockData?.currency === "USD" ? "$" : "₹";
    const key = isDraft ? "draft" : String(d.id);

    if (d.type === "hline") {
      return (
        <g key={key}>
          <line x1={0} y1={a.y} x2={rightX} y2={a.y} stroke="#2962ff" strokeWidth="1.4" strokeDasharray="5 3" />
          <rect x={rightX - 56} y={a.y - 9} width={54} height={17} rx={3} fill="#2962ff" />
          <text x={rightX - 29} y={a.y + 3} textAnchor="middle" fill="#fff" fontSize="9.5" fontWeight="700" fontFamily="monospace">
            {d.p1.price.toFixed(2)}
          </text>
        </g>
      );
    }

    if (!b) return null;

    if (d.type === "trendline" || d.type === "ray") {
      let x2 = b.x;
      let y2 = b.y;
      if (d.type === "ray" && Math.abs(b.x - a.x) > 1) {
        const slope = (b.y - a.y) / (b.x - a.x);
        const dir = b.x > a.x ? 1 : -1;
        x2 = dir > 0 ? rightX : 0;
        y2 = a.y + slope * (x2 - a.x);
      }
      return (
        <g key={key}>
          <line x1={a.x} y1={a.y} x2={x2} y2={y2} stroke="#f59e0b" strokeWidth="1.8" strokeDasharray={isDraft ? "4 3" : undefined} />
          <circle cx={a.x} cy={a.y} r="3.5" fill="#131722" stroke="#f59e0b" strokeWidth="1.5" />
          <circle cx={b.x} cy={b.y} r="3.5" fill="#131722" stroke="#f59e0b" strokeWidth="1.5" />
        </g>
      );
    }

    if (d.type === "rect") {
      const rx = Math.min(a.x, b.x);
      const ry = Math.min(a.y, b.y);
      const rw = Math.max(2, Math.abs(b.x - a.x));
      const rh = Math.max(2, Math.abs(b.y - a.y));
      return (
        <g key={key}>
          <rect x={rx} y={ry} width={rw} height={rh} fill="rgba(41, 98, 255, 0.14)" stroke="#2962ff" strokeWidth="1.2" />
        </g>
      );
    }

    if (d.type === "fib") {
      const lx = Math.min(a.x, b.x);
      const rx = Math.max(a.x, b.x, lx + 80);
      const diff = d.p2.price - d.p1.price;
      return (
        <g key={key}>
          {FIB_LEVELS.map((lv, idx) => {
            const pv = d.p1.price + diff * lv;
            const py = dataToPx({ time: d.p1.time, price: pv })?.y;
            if (py == null) return null;
            return (
              <g key={lv}>
                <line x1={lx} y1={py} x2={Math.min(rx, rightX)} y2={py} stroke={FIB_COLORS[idx]} strokeWidth="1" strokeDasharray="3 2" opacity="0.88" />
                <text x={lx + 4} y={py - 3} fill={FIB_COLORS[idx]} fontSize="9.5" fontWeight="600" fontFamily="monospace">
                  {(lv * 100).toFixed(1)}% ({currSym}{pv.toFixed(2)})
                </text>
              </g>
            );
          })}
        </g>
      );
    }

    if (d.type === "measure") {
      const rx = Math.min(a.x, b.x);
      const ry = Math.min(a.y, b.y);
      const rw = Math.max(2, Math.abs(b.x - a.x));
      const rh = Math.max(2, Math.abs(b.y - a.y));
      const diff = d.p2.price - d.p1.price;
      const pct = d.p1.price ? (diff / d.p1.price) * 100 : 0;
      const bars = Math.round(Math.abs(d.p2.time - d.p1.time) / Math.max(1, barStepRef.current));
      const up = diff >= 0;
      const col = up ? "#26a69a" : "#ef5350";
      return (
        <g key={key}>
          <rect x={rx} y={ry} width={rw} height={rh} fill={up ? "rgba(38,166,154,0.16)" : "rgba(239,83,80,0.16)"} stroke={col} strokeWidth="1.2" strokeDasharray="4 2" />
          <rect x={rx + rw / 2 - 58} y={up ? ry - 24 : ry + rh + 4} width={116} height={20} rx={3} fill={col} />
          <text x={rx + rw / 2} y={(up ? ry - 24 : ry + rh + 4) + 13} textAnchor="middle" fill="#fff" fontSize="9.5" fontWeight="700" fontFamily="monospace">
            {diff >= 0 ? "+" : ""}{diff.toFixed(2)} ({pct >= 0 ? "+" : ""}{pct.toFixed(2)}%) · {bars}b
          </text>
        </g>
      );
    }

    return null;
  };

  const pred = stockData?.prediction;
  const currSym = stockData?.currency === "USD" ? "$" : "₹";
  const ext = stockData?.extended_hours || {};
  const preMkt = ext.pre_market;
  const postMkt = ext.post_market;
  const tf = stockData?.interval || "5m";
  const isRangeChart = tf === "1mo" || tf === "3mo" || tf === "6mo" || tf === "1y";

  let periodStats = null;
  if (isRangeChart && visibleCandles.length >= 2) {
    const firstOpen = visibleCandles[0].open;
    const lastClose = visibleCandles[visibleCandles.length - 1].close;
    const pHigh = Math.max(...visibleCandles.map((c) => c.high));
    const pLow = Math.min(...visibleCandles.map((c) => c.low));
    const pDiff = lastClose - firstOpen;
    const pPct = firstOpen ? (pDiff / firstOpen) * 100 : 0;
    periodStats = { label: tf.toUpperCase(), bars: visibleCandles.length, diff: pDiff, pct: pPct, high: pHigh, low: pLow };
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 0, border: "1px solid #2a2e39", borderRadius: 6, overflow: "hidden", background: "#131722" }}>
      {periodStats && (
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "5px 10px", background: "#181c27", borderBottom: "1px solid #2a2e39", fontSize: 11 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span style={{ color: "#787b86", fontWeight: 700, fontSize: 10 }}>{periodStats.label}</span>
            <span className="mono" style={{ color: periodStats.pct >= 0 ? "#26a69a" : "#ef5350", fontWeight: 700 }}>
              {periodStats.pct >= 0 ? "+" : ""}{periodStats.diff.toFixed(2)} ({periodStats.pct >= 0 ? "+" : ""}{periodStats.pct.toFixed(2)}%)
            </span>
          </div>
          <div className="mono" style={{ color: "#9598a1", fontSize: 10.5 }}>
            H {currSym}{periodStats.high.toFixed(2)} · L {currSym}{periodStats.low.toFixed(2)} · {periodStats.bars} bars
          </div>
        </div>
      )}

      {/* Main TradingView Split: Left Vertical Drawing Tools + Chart Canvas */}
      <div style={{ display: "flex", position: "relative", minHeight: 455 }}>
        {/* Left Vertical Drawing Toolbar */}
        <div
          role="toolbar"
          aria-label="Chart drawing tools"
          style={{
            width: 36,
            flexShrink: 0,
            background: "#131722",
            borderRight: "1px solid #2a2e39",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            padding: "6px 0",
            gap: 3,
          }}
        >
          {DRAW_TOOLS.map(({ id, label, Icon }) => {
            const active = tool === id;
            return (
              <button
                key={id}
                type="button"
                title={label}
                aria-label={label}
                onClick={() => {
                  setTool(id);
                  setDraft(null);
                }}
                style={{
                  width: 26,
                  height: 26,
                  border: "none",
                  borderRadius: 4,
                  background: active ? "rgba(41, 98, 255, 0.22)" : "transparent",
                  color: active ? "#60a5fa" : "#9598a1",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  cursor: "pointer",
                }}
              >
                <Icon size={14} />
              </button>
            );
          })}
          <div style={{ width: 20, height: 1, background: "#2a2e39", margin: "4px 0" }} />
          <button
            type="button"
            title="Undo last drawing"
            aria-label="Undo last drawing"
            disabled={!drawings.length}
            onClick={() => persistDrawings(drawings.slice(0, -1))}
            style={{ width: 26, height: 26, border: "none", borderRadius: 4, background: "transparent", color: drawings.length ? "#9598a1" : "#3f4451", display: "flex", alignItems: "center", justifyContent: "center", cursor: drawings.length ? "pointer" : "default" }}
          >
            <Undo2 size={13} />
          </button>
          <button
            type="button"
            title="Clear all drawings"
            aria-label="Clear all drawings"
            disabled={!drawings.length}
            onClick={() => persistDrawings([])}
            style={{ width: 26, height: 26, border: "none", borderRadius: 4, background: "transparent", color: drawings.length ? "#ef5350" : "#3f4451", display: "flex", alignItems: "center", justifyContent: "center", cursor: drawings.length ? "pointer" : "default" }}
          >
            <Trash2 size={13} />
          </button>
        </div>

        {/* Chart Canvas + Synced SVG Annotation Layer */}
        <div style={{ flex: 1, minWidth: 0, position: "relative", height: 455 }}>
          <div ref={containerRef} style={{ width: "100%", height: 455 }} />
          <svg
            ref={svgRef}
            onClick={handleCanvasClick}
            onMouseMove={handleCanvasMove}
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: 455,
              pointerEvents: tool === "cursor" ? "none" : "auto",
              cursor: tool === "cursor" ? "crosshair" : "crosshair",
              zIndex: 5,
            }}
          >
            {drawings.map((d) => renderShape(d, false))}
            {draft && renderShape(draft, true)}
          </svg>

          {/* Subtle active drawing hint */}
          {tool !== "cursor" && (
            <div style={{ position: "absolute", top: 8, left: 10, zIndex: 8, background: "rgba(19,23,34,0.9)", border: "1px solid #2a2e39", borderRadius: 4, padding: "2px 7px", fontSize: 10, color: "#d1d4dc", pointerEvents: "none" }}>
              {tool === "hline" ? "Click price level to place horizontal line" : draft ? "Click second point to finish" : `Click first point for ${tool}`} · Esc to cancel
            </div>
          )}

          {/* Compact Legend (Ext Hrs dot colors) */}
          {(ext.pre_bars_total > 0 || ext.post_bars_total > 0) && showExtHrs && (
            <div style={{ position: "absolute", top: 8, right: 78, zIndex: 7, display: "flex", gap: 8, fontSize: 9.5, color: "#9598a1", background: "rgba(19,23,34,0.82)", padding: "2px 7px", borderRadius: 4, border: "1px solid #2a2e39" }}>
              {ext.pre_bars_total > 0 && <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}><i style={{ width: 6, height: 6, borderRadius: "50%", background: "#f59e0b", display: "inline-block" }} />Pre</span>}
              {ext.post_bars_total > 0 && <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}><i style={{ width: 6, height: 6, borderRadius: "50%", background: "#818cf8", display: "inline-block" }} />Post</span>}
            </div>
          )}
        </div>
      </div>

      {/* TradingView-style Bottom Utility Bar: Zoom, Fit, Ext Hrs, Pre/Post & Latency */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, padding: "5px 10px", background: "#181c27", borderTop: "1px solid #2a2e39", fontSize: 10.5 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
          <button type="button" className="chip" style={{ padding: "2px 6px", fontSize: 10, borderColor: "#2a2e39" }} onClick={() => handleZoom(1.3)} title="Zoom out" aria-label="Zoom out"><ZoomOut size={12} /></button>
          <button type="button" className="chip" style={{ padding: "2px 6px", fontSize: 10, borderColor: "#2a2e39" }} onClick={() => handleZoom(0.75)} title="Zoom in" aria-label="Zoom in"><ZoomIn size={12} /></button>
          <button type="button" className="chip" style={{ padding: "2px 7px", fontSize: 10, borderColor: "#2a2e39" }} onClick={() => chartRef.current?.timeScale().fitContent()} title="Fit all bars"><Maximize2 size={10} /> Fit</button>
          <button type="button" className="chip" style={{ padding: "2px 7px", fontSize: 10, borderColor: "#2a2e39" }} onClick={() => chartRef.current?.timeScale().scrollToRealTime()} title="Scroll to latest">Latest</button>
          <button type="button" className={`chip ${showExtHrs ? "active" : ""}`} style={{ padding: "2px 7px", fontSize: 10 }} onClick={() => setShowExtHrs((v) => !v)} title="Show Pre-market & After-hours bars">Ext Hrs</button>
          <span style={{ color: "#787b86", fontSize: 9.5, marginLeft: 4 }}>
            {drawings.length > 0 ? `${drawings.length} drawing${drawings.length === 1 ? "" : "s"} saved` : "Wheel to zoom · Drag to pan"}
          </span>
        </div>

        <div className="mono" style={{ display: "flex", alignItems: "center", gap: 10, color: "#9598a1", fontSize: 10 }}>
          {preMkt && (
            <span>
              Pre <strong style={{ color: preMkt.pct_change >= 0 ? "#26a69a" : "#ef5350" }}>{currSym}{preMkt.price} ({preMkt.pct_change >= 0 ? "+" : ""}{preMkt.pct_change}%)</strong>
            </span>
          )}
          {postMkt && (
            <span>
              Post <strong style={{ color: postMkt.pct_change >= 0 ? "#26a69a" : "#ef5350" }}>{currSym}{postMkt.price} ({postMkt.pct_change >= 0 ? "+" : ""}{postMkt.pct_change}%)</strong>
            </span>
          )}
          <span title="Free public feed polling latency; connect Zerodha Kite/Polygon for exchange L1 WebSocket">
            RTT {Math.round(tickLatencyMs ?? stockData?.fetch_latency_ms ?? 0)}ms
          </span>
          <a
            href={buildTradingViewUrl(symbol, stockData?.exchange)}
            target="_blank"
            rel="noreferrer"
            style={{ color: "#60a5fa", textDecoration: "none", fontWeight: 600 }}
            title={`Open ${symbol} on TradingView`}
          >
            TV {symbol.replace(".NS", "").replace(".BO", "")} ↗
          </a>
        </div>
      </div>

      {/* Clean Flat TradingView-Style Forecast Strip (Single Row on Desktop) */}
      {pred?.horizons?.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: `1.25fr repeat(${pred.horizons.length}, 1fr)${pred.predicted_close ? " 1.25fr" : ""}`, background: "#131722", borderTop: "1px solid #2a2e39", overflowX: "auto" }}>
          <div style={{ padding: "7px 10px", borderRight: "1px solid #2a2e39", display: "flex", flexDirection: "column", justifyContent: "center", minWidth: 112 }}>
            <div style={{ fontSize: 9, color: "#787b86", fontWeight: 600, letterSpacing: "0.03em", whiteSpace: "nowrap" }}>PROJECTION</div>
            <div className="mono" style={{ fontSize: 12, fontWeight: 700, color: pred.bias === "BULLISH" ? "#26a69a" : pred.bias === "BEARISH" ? "#ef5350" : "#d1d4dc", marginTop: 1, whiteSpace: "nowrap" }}>
              {pred.bias === "BULLISH" ? "▲" : pred.bias === "BEARISH" ? "▼" : "◆"} {pred.bias} {pred.expected_move_pct >= 0 ? "+" : ""}{pred.expected_move_pct}%
            </div>
          </div>
          {pred.horizons.map((h) => (
            <div key={h.label} style={{ padding: "7px 9px", borderRight: "1px solid #2a2e39", minWidth: 96 }}>
              <div style={{ fontSize: 9, color: "#787b86", whiteSpace: "nowrap" }}>{h.label} ({h.pct >= 0 ? "+" : ""}{h.pct}%)</div>
              <div className="mono" style={{ fontSize: 12, fontWeight: 700, color: "#d1d4dc" }}>{currSym}{h.price}</div>
              <div className="mono" style={{ fontSize: 9, color: "#787b86", whiteSpace: "nowrap" }}>{currSym}{h.low}–{currSym}{h.high}</div>
            </div>
          ))}
          {pred.predicted_close && (
            <div style={{ padding: "7px 10px", background: "rgba(41,98,255,0.06)", minWidth: 118 }}>
              <div style={{ fontSize: 9, color: "#787b86", whiteSpace: "nowrap" }}>
                {pred.session_closed ? "Next 60m" : "Session End"}
              </div>
              <div className="mono" style={{ fontSize: 12, fontWeight: 700, color: "#60a5fa" }}>{currSym}{pred.predicted_close}</div>
              <div className="mono" style={{ fontSize: 9, color: "#787b86", whiteSpace: "nowrap" }}>H {currSym}{pred.predicted_day_high} · L {currSym}{pred.predicted_day_low}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

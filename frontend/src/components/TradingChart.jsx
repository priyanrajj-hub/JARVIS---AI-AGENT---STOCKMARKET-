import React, { useEffect, useRef } from "react";
import { createChart, CrosshairMode } from "lightweight-charts";

export default function TradingChart({ stockData, overlays, liveCandle }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const candleSeriesRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current || !stockData?.series?.candles?.length) return;
    const tf = stockData?.interval || "5m";
    const isDailyBar = tf === "1d" || tf === "3mo" || tf === "6mo" || tf === "1y";
    const isRangeView = tf === "1mo" || tf === "3mo" || tf === "6mo" || tf === "1y";

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height: 410,
      layout: {
        background: { color: "#080d17" },
        textColor: "#94a3b8",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(30, 41, 59, 0.45)" },
        horzLines: { color: "rgba(30, 41, 59, 0.45)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor: "#1e293b",
      },
      timeScale: {
        borderColor: "#1e293b",
        timeVisible: !isDailyBar,
        secondsVisible: false,
        rightOffset: 10,
      },
      localization: {
        timeFormatter: (timestamp) => {
          const d = new Date(timestamp * 1000);
          return d.toLocaleString(
            "en-IN",
            isDailyBar
              ? {
                  timeZone: "Asia/Kolkata",
                  year: "numeric",
                  month: "short",
                  day: "numeric",
                }
              : {
                  timeZone: "Asia/Kolkata",
                  month: "short",
                  day: "numeric",
                  hour: "2-digit",
                  minute: "2-digit",
                  hour12: false,
                }
          );
        },
      },
    });

    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderUpColor: "#10b981",
      borderDownColor: "#ef4444",
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
    });
    candleSeries.setData(stockData.series.candles);
    candleSeriesRef.current = candleSeries;

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });
    volumeSeries.setData(stockData.series.volumes);

    if (overlays.vwap) {
      const vwapS = chart.addLineSeries({
        color: "#f59e0b",
        lineWidth: 2,
        title: "VWAP",
      });
      vwapS.setData(stockData.series.vwap);
    }

    if (overlays.ema) {
      const e9 = chart.addLineSeries({
        color: "#06b6d4",
        lineWidth: 1,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "EMA9",
      });
      e9.setData(stockData.series.ema9);

      const e21 = chart.addLineSeries({
        color: "#a855f7",
        lineWidth: 1,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "EMA21",
      });
      e21.setData(stockData.series.ema21);
    }

    if (overlays.bb) {
      const bbU = chart.addLineSeries({
        color: "rgba(148, 163, 184, 0.45)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "BB+",
      });
      bbU.setData(stockData.series.bb_upper);
      const bbL = chart.addLineSeries({
        color: "rgba(148, 163, 184, 0.45)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "BB-",
      });
      bbL.setData(stockData.series.bb_lower);
    }

    // AI Forecast Cone (Median + Upper/Lower bounds)
    if (overlays.forecast && stockData.prediction?.cone?.length) {
      const cone = stockData.prediction.cone;
      const bias = stockData.prediction.bias || "NEUTRAL";
      const projColor = bias === "BULLISH" ? "#34d399" : bias === "BEARISH" ? "#f87171" : "#22d3ee";

      const upperS = chart.addLineSeries({
        color: "rgba(52, 211, 153, 0.55)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "AI High",
      });
      upperS.setData(cone.map((c) => ({ time: c.time, value: c.upper })));

      const medS = chart.addLineSeries({
        color: projColor,
        lineWidth: 3,
        lineStyle: 0,
        title: "AI Next",
      });
      medS.setData(cone.map((c) => ({ time: c.time, value: c.median })));
      if (cone.length >= 2) {
        const endVal = cone[cone.length - 1].median;
        const endArrow = bias === "BEARISH" ? "↓" : bias === "BULLISH" ? "↑" : "→";
        try {
          medS.setMarkers([
            {
              time: cone[0].time,
              position: "aboveBar",
              color: "#fbbf24",
              shape: "circle",
              text: "NOW",
            },
            {
              time: cone[cone.length - 1].time,
              position: bias === "BEARISH" ? "belowBar" : "aboveBar",
              color: projColor,
              shape: bias === "BEARISH" ? "arrowDown" : "arrowUp",
              text: `${endArrow} ${endVal}`,
            },
          ]);
        } catch {
          // ignore marker order edge cases
        }
      }

      const lowerS = chart.addLineSeries({
        color: "rgba(248, 113, 113, 0.55)",
        lineWidth: 1,
        lineStyle: 2,
        lastValueVisible: false,
        priceLineVisible: false,
        title: "AI Low",
      });
      lowerS.setData(cone.map((c) => ({ time: c.time, value: c.lower })));

      if (stockData.prediction?.predicted_day_high) {
        candleSeries.createPriceLine({
          price: stockData.prediction.predicted_day_high,
          color: "#34d399",
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: false,
          title: "AI Day High",
        });
      }
      if (stockData.prediction?.predicted_close) {
        candleSeries.createPriceLine({
          price: stockData.prediction.predicted_close,
          color: "#22d3ee",
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: false,
          title: stockData.prediction?.session_closed ? "AI Next 60m" : "AI End",
        });
      }
      if (stockData.prediction?.predicted_day_low) {
        candleSeries.createPriceLine({
          price: stockData.prediction.predicted_day_low,
          color: "#f87171",
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: false,
          title: "AI Day Low",
        });
      }
    }

    // CPR + PDH/PDL Horizontal Levels
    const cpr = stockData.snapshot?.cpr;
    if (overlays.cpr && cpr?.pivot) {
      candleSeries.createPriceLine({
        price: cpr.tc,
        color: "#38bdf8",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: "CPR TC",
      });
      candleSeries.createPriceLine({
        price: cpr.pivot,
        color: "#60a5fa",
        lineWidth: 1,
        lineStyle: 0,
        axisLabelVisible: true,
        title: "PIVOT",
      });
      candleSeries.createPriceLine({
        price: cpr.bc,
        color: "#38bdf8",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: "CPR BC",
      });
      candleSeries.createPriceLine({
        price: cpr.pdh,
        color: "#fbbf24",
        lineWidth: 1,
        lineStyle: 3,
        axisLabelVisible: false,
        title: "PDH",
      });
      candleSeries.createPriceLine({
        price: cpr.pdl,
        color: "#fbbf24",
        lineWidth: 1,
        lineStyle: 3,
        axisLabelVisible: false,
        title: "PDL",
      });
    }

    // Support & Resistance Zones (Zone bands, not thin lines)
    const srZones = stockData.snapshot?.sr_zones;
    if (overlays.zones && srZones) {
      (srZones.support || []).forEach((z, idx) => {
        candleSeries.createPriceLine({
          price: z.low,
          color: "rgba(16, 185, 129, 0.55)",
          lineWidth: 1,
          lineStyle: 1,
          axisLabelVisible: false,
          title: `SUP${idx + 1} LOW`,
        });
        candleSeries.createPriceLine({
          price: z.high,
          color: "rgba(16, 185, 129, 0.85)",
          lineWidth: 1,
          lineStyle: 1,
          axisLabelVisible: idx === 0,
          title: `SUP${idx + 1} ZONE`,
        });
      });
      (srZones.resistance || []).forEach((z, idx) => {
        candleSeries.createPriceLine({
          price: z.low,
          color: "rgba(239, 68, 68, 0.85)",
          lineWidth: 1,
          lineStyle: 1,
          axisLabelVisible: idx === 0,
          title: `RES${idx + 1} ZONE`,
        });
        candleSeries.createPriceLine({
          price: z.high,
          color: "rgba(239, 68, 68, 0.55)",
          lineWidth: 1,
          lineStyle: 1,
          axisLabelVisible: false,
          title: `RES${idx + 1} HIGH`,
        });
      });
    }

    // Trade Plan Levels (Entry, SL, T1, T2)
    const bp = stockData.blueprint;
    if (overlays.levels && bp) {
      candleSeries.createPriceLine({
        price: bp.stop_loss,
        color: "#ef4444",
        lineWidth: 2,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `SL ${bp.stop_loss}`,
      });
      candleSeries.createPriceLine({
        price: bp.target_1,
        color: "#10b981",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `T1 ${bp.target_1}`,
      });
      candleSeries.createPriceLine({
        price: bp.target_2,
        color: "#34d399",
        lineWidth: 2,
        lineStyle: 0,
        axisLabelVisible: true,
        title: `T2 ${bp.target_2}`,
      });
    }

    const totalBars = stockData.series.candles.length;
    const futureBars = overlays.forecast && stockData.prediction?.cone?.length ? stockData.prediction.cone.length : 0;
    if (isRangeView && totalBars > 0) {
      chart.timeScale().setVisibleLogicalRange({
        from: 0,
        to: totalBars + futureBars + 3,
      });
    } else if (totalBars > 0 && futureBars > 0) {
      chart.timeScale().setVisibleLogicalRange({
        from: Math.max(0, totalBars - 80),
        to: totalBars + futureBars + 4,
      });
    } else {
      chart.timeScale().fitContent();
    }

    const handleResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", handleResize);
    let resizeObserver = null;
    if (typeof ResizeObserver !== "undefined" && containerRef.current) {
      resizeObserver = new ResizeObserver(handleResize);
      resizeObserver.observe(containerRef.current);
    }
    return () => {
      window.removeEventListener("resize", handleResize);
      resizeObserver?.disconnect();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
    };
  }, [stockData, overlays]);

  // Apply live tick candle update smoothly without rebuilding chart
  useEffect(() => {
    if (liveCandle && candleSeriesRef.current) {
      try {
        candleSeriesRef.current.update(liveCandle);
      } catch {
        // Ignore out-of-order candle update across symbol/interval switch
      }
    }
  }, [liveCandle]);

  const pred = stockData?.prediction;
  const currSym = stockData?.currency === "USD" ? "$" : "₹";
  const candles = stockData?.series?.candles || [];
  const tf = stockData?.interval || "5m";
  const isRangeChart = tf === "1mo" || tf === "3mo" || tf === "6mo" || tf === "1y";
  let periodStats = null;
  if (isRangeChart && candles.length >= 2) {
    const firstOpen = candles[0].open;
    const lastClose = candles[candles.length - 1].close;
    const pHigh = Math.max(...candles.map((c) => c.high));
    const pLow = Math.min(...candles.map((c) => c.low));
    const pDiff = lastClose - firstOpen;
    const pPct = firstOpen ? (pDiff / firstOpen) * 100 : 0;
    periodStats = {
      label: tf.toUpperCase(),
      bars: candles.length,
      diff: pDiff,
      pct: pPct,
      high: pHigh,
      low: pLow,
    };
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {periodStats && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 8,
            padding: "5px 10px",
            background: "var(--bg-root)",
            border: "1px solid var(--border)",
            borderRadius: 7,
            fontSize: 11,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span className="badge badge-cyan">{periodStats.label} RANGE</span>
            <span className={`mono ${periodStats.pct >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 800 }}>
              {periodStats.pct >= 0 ? "▲ +" : "▼ "}
              {periodStats.diff.toFixed(2)} ({periodStats.pct >= 0 ? "+" : ""}
              {periodStats.pct.toFixed(2)}%)
            </span>
          </div>
          <div className="mono" style={{ color: "var(--text-muted)", fontSize: 10.5 }}>
            High {currSym}{periodStats.high.toFixed(2)} · Low {currSym}{periodStats.low.toFixed(2)} · {periodStats.bars} bars
          </div>
        </div>
      )}
      <div
        ref={containerRef}
        style={{ width: "100%", height: 410, borderRadius: 8, overflow: "hidden" }}
      />
      {pred?.horizons?.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
            gap: 8,
            background: "var(--bg-root)",
            border: "1px solid rgba(34,211,238,0.28)",
            borderRadius: 8,
            padding: "8px 10px",
          }}
        >
          <div style={{ display: "flex", flexDirection: "column", justifyContent: "center" }}>
            <div style={{ fontSize: 9.5, color: "var(--cyan)", fontWeight: 800 }}>NEXT MOVE PROJECTION</div>
            <div style={{ fontSize: 13, fontWeight: 800, color: pred.bias === "BULLISH" ? "var(--green)" : pred.bias === "BEARISH" ? "var(--red)" : "var(--cyan)" }}>
              {pred.bias === "BULLISH" ? "▲" : pred.bias === "BEARISH" ? "▼" : "◆"} {pred.bias} ({pred.expected_move_pct >= 0 ? "+" : ""}{pred.expected_move_pct}%)
            </div>
          </div>
          {pred.horizons.map((h) => (
            <div key={h.label} style={{ background: "var(--bg-panel)", borderRadius: 6, padding: "5px 8px", border: "1px solid var(--border)" }}>
              <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>{h.label} Target ({h.pct >= 0 ? "+" : ""}{h.pct}%)</div>
              <div className="mono" style={{ fontSize: 12.5, fontWeight: 700 }}>{currSym}{h.price}</div>
              <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>Band: {currSym}{h.low} – {currSym}{h.high}</div>
            </div>
          ))}
          {pred.predicted_close && (
            <div style={{ background: "rgba(34,211,238,0.08)", borderRadius: 6, padding: "5px 8px", border: "1px solid rgba(34,211,238,0.35)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 4 }}>
                <span style={{ fontSize: 9.5, color: "var(--cyan)", fontWeight: 700 }}>Where Market Ends</span>
                {pred.anchor_0930?.predicted_close && (
                  <span className="mono" style={{ fontSize: 8.5, color: "var(--text-muted)" }}>
                    09:30 Lock: {currSym}{pred.anchor_0930.predicted_close}
                  </span>
                )}
              </div>
              <div className="mono cyan" style={{ fontSize: 13, fontWeight: 800 }}>{currSym}{pred.predicted_close}</div>
              <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>H {currSym}{pred.predicted_day_high} · L {currSym}{pred.predicted_day_low}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

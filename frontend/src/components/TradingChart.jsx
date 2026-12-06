import React, { useEffect, useRef } from "react";
import { createChart, CrosshairMode } from "lightweight-charts";

export default function TradingChart({ stockData, overlays, liveCandle }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const candleSeriesRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current || !stockData?.series?.candles?.length) return;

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
        timeVisible: true,
        secondsVisible: false,
      },
      localization: {
        timeFormatter: (timestamp) => {
          const d = new Date(timestamp * 1000);
          return d.toLocaleString("en-IN", {
            timeZone: "Asia/Kolkata",
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
          });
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
        title: "EMA9",
      });
      e9.setData(stockData.series.ema9);

      const e21 = chart.addLineSeries({
        color: "#a855f7",
        lineWidth: 1,
        title: "EMA21",
      });
      e21.setData(stockData.series.ema21);
    }

    if (overlays.bb) {
      const bbU = chart.addLineSeries({
        color: "rgba(148, 163, 184, 0.45)",
        lineWidth: 1,
        lineStyle: 2,
        title: "BB+",
      });
      bbU.setData(stockData.series.bb_upper);
      const bbL = chart.addLineSeries({
        color: "rgba(148, 163, 184, 0.45)",
        lineWidth: 1,
        lineStyle: 2,
        title: "BB-",
      });
      bbL.setData(stockData.series.bb_lower);
    }

    // AI Forecast Cone (Median + Upper/Lower bounds)
    if (overlays.forecast && stockData.prediction?.cone?.length) {
      const cone = stockData.prediction.cone;
      const upperS = chart.addLineSeries({
        color: "rgba(6, 182, 212, 0.45)",
        lineWidth: 1,
        lineStyle: 2,
        title: "AI High",
      });
      upperS.setData(cone.map((c) => ({ time: c.time, value: c.upper })));

      const medS = chart.addLineSeries({
        color: "#22d3ee",
        lineWidth: 2,
        lineStyle: 0,
        title: "AI Forecast",
      });
      medS.setData(cone.map((c) => ({ time: c.time, value: c.median })));

      const lowerS = chart.addLineSeries({
        color: "rgba(6, 182, 212, 0.45)",
        lineWidth: 1,
        lineStyle: 2,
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
          lineWidth: 2,
          lineStyle: 1,
          axisLabelVisible: true,
          title: "AI End Target",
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

    chart.timeScale().fitContent();

    const handleResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", handleResize);
    return () => {
      window.removeEventListener("resize", handleResize);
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

  return (
    <div
      ref={containerRef}
      style={{ width: "100%", height: 410, borderRadius: 8, overflow: "hidden" }}
    />
  );
}

import React from "react";
import { Activity, Bell, Brain, RefreshCw, Sparkles, TrendingDown, TrendingUp, Zap } from "lucide-react";
import LiveHomePulse from "../components/LiveHomePulse";
import WorldIndicesPanel from "../components/WorldIndicesPanel";
import AccumulationRadarPanel from "../components/AccumulationRadarPanel";
import EarlyWarningBanner from "../components/EarlyWarningBanner";
import SymbolLogo from "../components/SymbolLogo";
import SectorImage from "../components/SectorImage";
import TradingChart, { buildTradingViewUrl } from "../components/TradingChart";
import KeyLevelsLadder from "../components/KeyLevelsLadder";
import AiInsightsPanel from "../components/AiInsightsPanel";
import MarketAnalyzerPanel from "../components/MarketAnalyzerPanel";
import ScreenerToolsPanel from "../components/ScreenerToolsPanel";
import { apiJson } from "../hooks/useApi";

const INTRADAY_INTERVALS = [
  { id: "1m", label: "1m", title: "1 Minute Candles" },
  { id: "5m", label: "5m", title: "5 Minute Candles" },
  { id: "15m", label: "15m", title: "15 Minute Candles" },
  { id: "1h", label: "1h", title: "1 Hour Candles" },
];
const RANGE_INTERVALS = [
  { id: "1d", label: "1D", title: "Daily Candles (2Y History)" },
  { id: "1mo", label: "1MO", title: "1 Month (Hourly)" },
  { id: "3mo", label: "3MO", title: "3 Months (Daily)" },
  { id: "6mo", label: "6MO", title: "6 Months (Daily)" },
  { id: "1y", label: "1Y", title: "1 Year (Daily)" },
];

export default function TerminalPage({
  overview,
  activeSymbol,
  interval,
  setIntervalVal,
  stockData,
  effectiveStockData,
  bp,
  pred,
  snap,
  liveCandle,
  tickLatencyMs,
  streamMode,
  loadingStock,
  errorMsg,
  overlays,
  setOverlays,
  selectedStrategy,
  setSelectedStrategy,
  screenerData,
  tickertapeData,
  usIntel,
  yahooFundamentals,
  fiscalData,
  tvFallback,
  onSelectSymbol,
  onRefreshOverview,
  onRefreshStock,
  onQuickExecute,
  onQuickAlert,
  onCreateAlert,
  onOpenUsScreener,
  onOpenRadar,
  onOpenBounceAi,
}) {
  return (
    <>
      <LiveHomePulse
        benchmarks={overview?.benchmarks || []}
        usIndices={overview?.us_indices || []}
        usMarket={overview?.us_market}
        goldLive={overview?.gold_live}
        silverLive={overview?.silver_live}
        fearGreed={overview?.fear_greed}
        breadth={overview?.breadth}
        activeSymbol={activeSymbol}
        onSelectSymbol={onSelectSymbol}
        onRefresh={onRefreshOverview}
        onOpenUsScreener={onOpenUsScreener}
      />

      <WorldIndicesPanel compact onSelectSymbol={onSelectSymbol} />

      <AccumulationRadarPanel
        compact
        onSelectStock={onSelectSymbol}
        onQuickAlert={onQuickAlert}
        onOpenFull={onOpenBounceAi || onOpenRadar}
      />

      <EarlyWarningBanner />

      <div className="card" style={{ padding: "10px 14px", minHeight: 62 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
              <SymbolLogo symbol={stockData?.symbol || activeSymbol} name={stockData?.name} size={34} radius={8} />
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                  <h1 style={{ fontSize: 18, fontWeight: 800, margin: 0, lineHeight: 1.2 }}>{stockData?.symbol || activeSymbol}</h1>
                  {stockData?.sector_name && (
                    <span className="badge badge-cyan" style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                      <SectorImage sectorName={stockData.sector_name} size={15} radius={4} />
                      {stockData.sector_name}
                      {stockData.sector_rank ? ` · Rank #${stockData.sector_rank}/${stockData.sector_total || 15}` : ""}
                    </span>
                  )}
                  <span className="badge badge-muted">{stockData?.exchange || (activeSymbol && !activeSymbol.endsWith(".NS") && !activeSymbol.endsWith(".BO") && !activeSymbol.startsWith("^") ? "US" : "NSE")}</span>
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
                <span className={`mono ${stockData.pct_change >= 0 ? "pos" : "neg"}`} style={{ fontSize: 14, fontWeight: 700 }}>
                  {stockData.pct_change >= 0 ? "▲ +" : "▼ "}
                  {stockData.change.toFixed(2)} ({stockData.pct_change >= 0 ? "+" : ""}
                  {stockData.pct_change.toFixed(2)}%)
                </span>
              </div>
            )}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
            {INTRADAY_INTERVALS.map((iv) => (
              <button
                key={iv.id}
                type="button"
                className={`chip ${interval === iv.id ? "active" : ""}`}
                onClick={() => setIntervalVal(iv.id)}
                title={iv.title}
                aria-label={`Select ${iv.title}`}
              >
                {iv.label}
              </button>
            ))}
            <span style={{ width: 1, height: 14, background: "var(--border-accent)", margin: "0 2px" }} aria-hidden="true" />
            {RANGE_INTERVALS.map((iv) => (
              <button
                key={iv.id}
                type="button"
                className={`chip ${interval === iv.id ? "active" : ""}`}
                onClick={() => setIntervalVal(iv.id)}
                title={iv.title}
                aria-label={`Select ${iv.title}`}
              >
                {iv.label}
              </button>
            ))}
            {onQuickAlert && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onQuickAlert(stockData?.symbol || activeSymbol, stockData?.price || 0, stockData?.currency || "INR", stockData?.name || "")}
                aria-label="Set stock price alert"
                title="Set stock price alert"
              >
                <Bell size={12} className="amber" /> Alert
              </button>
            )}
            <button
              type="button"
              className="btn btn-sm"
              onClick={onRefreshStock}
              disabled={loadingStock}
              aria-label="Sync Live stock data"
            >
              <RefreshCw size={12} /> Sync Live
            </button>
          </div>
        </div>
      </div>

      {errorMsg && (
        <div role="alert" className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          Error loading live feed: {errorMsg}
        </div>
      )}

      <div className="terminal-top-grid">
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 8, background: "#0f131a", borderColor: "#2a2e39", padding: "10px 12px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <Activity size={13} style={{ color: "#26a69a" }} />
              <span style={{ fontSize: 12.5, fontWeight: 700, color: "#d1d4dc" }}>
                Chart &amp; Price Projection
              </span>
              <span className="mono" style={{ fontSize: 10, color: streamMode === "ws" ? "#26a69a" : "#f59e0b", background: "#181c27", border: "1px solid #2a2e39", borderRadius: 4, padding: "1px 6px" }}>
                {streamMode === "ws" ? `LIVE WS · 1s` : `POLL`}
                {tickLatencyMs != null ? ` · ${Math.round(tickLatencyMs)}ms` : ""}
              </span>
              <a
                href={buildTradingViewUrl(stockData?.symbol || activeSymbol, stockData?.exchange)}
                target="_blank"
                rel="noreferrer"
                className="chip"
                style={{ fontSize: 10, textDecoration: "none", padding: "2px 7px", borderColor: "#2a2e39", color: "#60a5fa" }}
                title={`Open ${stockData?.symbol || activeSymbol} directly on TradingView`}
              >
                Open in TradingView ↗
              </a>
            </div>
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              {[
                ["vwap", "VWAP"],
                ["ema", "EMA 9/21"],
                ["cpr", "CPR"],
                ["zones", "S/R"],
                ["forecast", "Projection"],
                ["levels", "SL/Tgt"],
                ["bb", "BB"],
              ].map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`chip ${overlays[key] ? "active" : ""}`}
                  style={{ fontSize: 10, padding: "2px 7px" }}
                  onClick={() => setOverlays((o) => ({ ...o, [key]: !o[key] }))}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {loadingStock && !stockData ? (
            <div className="skeleton-box" style={{ height: 455, display: "flex", alignItems: "center", justifyContent: "center", color: "#9598a1" }}>
              Loading candles...
            </div>
          ) : !stockData ? (
            <div style={{ height: 320, display: "flex", alignItems: "center", justifyContent: "center", color: "#787b86" }}>
              No chart series available for {activeSymbol}. Try Sync Live.
            </div>
          ) : (
            <TradingChart stockData={effectiveStockData} overlays={overlays} liveCandle={liveCandle} tickLatencyMs={tickLatencyMs} />
          )}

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
                <div className="metric-val mono">{snap.cpr?.width_label || "—"}</div>
              </div>
              <div className="metric-box">
                <div className="metric-label">30m ORB Status</div>
                <div className="metric-val" style={{ fontSize: 10.5, lineHeight: 1.25 }}>
                  {snap.orb?.status ? String(snap.orb.status).replaceAll("_", " ") : "—"}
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
                <span key={i} className={`badge ${p.bias === "BULLISH" ? "badge-green" : p.bias === "BEARISH" ? "badge-red" : "badge-amber"}`}>
                  {p.name}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <div className="card-title">
              <Brain size={15} className="cyan" /> AI Prediction &amp; Trade Plan
            </div>
            {bp && (
              <span className={`badge ${bp.regime === "TRENDING" ? "badge-cyan" : "badge-amber"}`}>{bp.regime}</span>
            )}
          </div>

          {stockData?.strategy_options?.catalog && (
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              {stockData.strategy_options.catalog.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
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

          {stockData?.strategy_options?.strategies && (() => {
            const strats = Object.values(stockData.strategy_options.strategies);
            const longs = strats.filter((s) => s.direction === "LONG").length;
            const shorts = strats.filter((s) => s.direction === "SHORT").length;
            const neutrals = strats.length - longs - shorts;
            const total = Math.max(1, strats.length);
            return (
              <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 7, padding: "6px 9px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, marginBottom: 4 }}>
                  <span style={{ color: "var(--text-secondary)", fontWeight: 700 }}>5-ENGINE CONSENSUS</span>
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

          {bp && pred ? (
            <>
              <div
                style={{
                  padding: "12px 14px",
                  borderRadius: 8,
                  background: bp.action.includes("BUY") ? "var(--green-soft)" : bp.action.includes("SELL") ? "var(--red-soft)" : "var(--amber-soft)",
                  border: `1px solid ${bp.action.includes("BUY") ? "rgba(16,185,129,0.4)" : bp.action.includes("SELL") ? "rgba(239,68,68,0.4)" : "rgba(245,158,11,0.4)"}`,
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <div>
                  <div style={{ fontSize: 10, color: "var(--text-secondary)", fontWeight: 700 }}>TOP-DOWN SIGNAL VERDICT</div>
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
                    Beats Random-Walk MAE: {pred.validation?.beats_baseline ? "YES" : "NO"}
                  </span>
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 6 }}>
                  {pred.horizons.map((h) => (
                    <div key={h.label} style={{ background: "var(--bg-panel)", padding: "7px 8px", borderRadius: 6, border: "1px solid var(--border)" }}>
                      <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{h.label} Forecast</div>
                      <div className="mono" style={{ fontWeight: 700, fontSize: 13 }}>{h.price}</div>
                      <div className={`mono ${h.pct >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                        {h.pct >= 0 ? "▲ +" : "▼ "}{h.pct}%
                      </div>
                    </div>
                  ))}
                </div>
                {pred.predicted_close && (
                  <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: 6 }}>
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 6 }}>
                      <div style={{ background: "var(--bg-panel)", padding: "6px 8px", borderRadius: 6, border: "1px solid var(--border)" }}>
                        <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>AI Today High</div>
                        <div className="mono pos" style={{ fontWeight: 700, fontSize: 12 }}>{pred.predicted_day_high}</div>
                      </div>
                      <div style={{ background: "var(--bg-panel)", padding: "6px 8px", borderRadius: 6, border: "1px solid rgba(56,189,248,0.4)" }}>
                        <div style={{ fontSize: 9.5, color: "var(--cyan)", fontWeight: 700 }}>
                          {pred.session_closed ? "Next 60m Target" : "Where Market Ends"}
                        </div>
                        <div className="mono" style={{ fontWeight: 800, fontSize: 12.5 }}>
                          {pred.predicted_close}{" "}
                          <span className={pred.predicted_close_pct >= 0 ? "pos" : "neg"} style={{ fontSize: 10 }}>
                            ({pred.predicted_close_pct >= 0 ? "+" : ""}{pred.predicted_close_pct}%)
                          </span>
                        </div>
                      </div>
                      <div style={{ background: "var(--bg-panel)", padding: "6px 8px", borderRadius: 6, border: "1px solid var(--border)" }}>
                        <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>AI Today Low</div>
                        <div className="mono neg" style={{ fontWeight: 700, fontSize: 12 }}>{pred.predicted_day_low}</div>
                      </div>
                    </div>

                    {pred.movement_summary && (
                      <div style={{ background: "rgba(6,182,212,0.06)", border: "1px solid rgba(6,182,212,0.25)", borderRadius: 6, padding: "6px 8px", fontSize: 10.5 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                          <span style={{ fontWeight: 700, color: "var(--cyan)" }}>
                            AI Direction Probability ({pred.movement_summary.confidence_band} CONF.)
                          </span>
                          <span className="mono">
                            <strong className="pos">UP {pred.movement_summary.up_probability_pct}%</strong>
                            {" · "}
                            <strong className="neg">DN {pred.movement_summary.down_probability_pct}%</strong>
                          </span>
                        </div>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 9.5, color: "var(--text-muted)", marginTop: 3 }}>
                          <span>Model Agreement: <strong className="mono">{pred.movement_summary.model_agreement_pct}%</strong> ({pred.movement_summary.sub_models_count} models)</span>
                          <span>WF MAE: <strong className="mono">{pred.validation?.mean_mae_pct ?? pred.walk_forward_mae_pct}%</strong> vs 0%: <strong className="mono">{pred.zero_drift_mae_pct ?? pred.validation?.baselines?.zero_drift_mae_pct ?? "—"}%</strong></span>
                        </div>
                      </div>
                    )}

                    {(pred.verdict_alignment || pred.feature_drivers?.length > 0 || pred.model_votes?.length > 0) && (
                      <div
                        style={{
                          background: "var(--bg-panel)",
                          border: "1px solid rgba(148,163,184,0.22)",
                          borderRadius: 7,
                          padding: "8px 9px",
                          display: "flex",
                          flexDirection: "column",
                          gap: 7,
                          fontSize: 10.5,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                          <span style={{ fontWeight: 800, color: "var(--text-primary)", fontSize: 10.5, letterSpacing: "0.02em" }}>
                            WHY AI PREDICTS {pred.predicted_close} ({pred.predicted_close_pct >= 0 ? "+" : ""}{pred.predicted_close_pct}%)
                          </span>
                          <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                            <span className="badge badge-cyan" style={{ fontSize: 8.5 }}>
                              {pred.session_closed ? "NEXT 60M" : "LIVE EOD"}
                            </span>
                            {pred.shrink_factor != null && pred.shrink_factor < 0.99 && (
                              <span
                                className="badge badge-amber"
                                style={{ fontSize: 8.5 }}
                                title="Empirical-Bayes damping toward 0% when out-of-sample MAE is near/above zero-drift"
                              >
                                Damped {Math.round(pred.shrink_factor * 100)}%
                              </span>
                            )}
                            {pred.verdict_alignment?.status && (
                              <span
                                className={`badge ${pred.verdict_alignment.status === "ALIGNED" ? "badge-green" : pred.verdict_alignment.status === "CONFLICT" ? "badge-amber" : "badge-muted"}`}
                                style={{ fontSize: 8.5 }}
                              >
                                {pred.verdict_alignment.status}
                              </span>
                            )}
                          </div>
                        </div>

                        {pred.verdict_alignment?.message && (
                          <div
                            style={{
                              fontSize: 10,
                              lineHeight: 1.4,
                              color: "var(--text-secondary)",
                              padding: "5px 7px",
                              borderRadius: 5,
                              background: pred.verdict_alignment.status === "CONFLICT" ? "rgba(245,158,11,0.08)" : pred.verdict_alignment.status === "ALIGNED" ? "rgba(16,185,129,0.07)" : "var(--bg-root)",
                              border: `1px solid ${pred.verdict_alignment.status === "CONFLICT" ? "rgba(245,158,11,0.3)" : pred.verdict_alignment.status === "ALIGNED" ? "rgba(16,185,129,0.28)" : "var(--border)"}`,
                            }}
                          >
                            {pred.verdict_alignment.message}
                          </div>
                        )}

                        {pred.feature_drivers?.length > 0 && (() => {
                          const maxAbs = Math.max(0.02, ...pred.feature_drivers.map((d) => Math.abs(d.impact_pct || 0)));
                          return (
                            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 9.5, color: "var(--text-muted)", fontWeight: 700 }}>
                                <span>TOP LIVE FEATURE DRIVERS (EXACT MODEL ATTRIBUTION)</span>
                                <span>% Impact</span>
                              </div>
                              {pred.feature_drivers.slice(0, 6).map((d) => {
                                const isPos = d.impact_pct >= 0;
                                const wPct = Math.max(6, Math.min(100, Math.round((Math.abs(d.impact_pct) / maxAbs) * 100)));
                                return (
                                  <div key={d.feature} style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.55fr) 74px 48px", gap: 6, alignItems: "center", fontSize: 9.5 }}>
                                    <div style={{ minWidth: 0 }}>
                                      <div style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", color: "var(--text-primary)", fontWeight: 600 }}>
                                        {d.label} <span className="mono" style={{ color: "var(--text-muted)", fontWeight: 400 }}>({d.reading})</span>
                                      </div>
                                    </div>
                                    <div style={{ height: 5, background: "rgba(148,163,184,0.14)", borderRadius: 99, overflow: "hidden" }}>
                                      <div
                                        style={{
                                          width: `${wPct}%`,
                                          height: "100%",
                                          borderRadius: 99,
                                          background: isPos ? "#34d399" : "#f87171",
                                        }}
                                      />
                                    </div>
                                    <span className={`mono ${isPos ? "pos" : "neg"}`} style={{ textAlign: "right", fontWeight: 700 }}>
                                      {isPos ? "+" : ""}{d.impact_pct.toFixed(2)}%
                                    </span>
                                  </div>
                                );
                              })}
                            </div>
                          );
                        })()}

                        {pred.model_votes?.length > 0 && (
                          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 5 }}>
                            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 9.5, color: "var(--text-muted)", fontWeight: 700, marginBottom: 4 }}>
                              <span>{pred.model_votes.length}-MODEL VOTE BREAKDOWN</span>
                              <span className="mono">
                                Skill vs 0%: <strong className={pred.skill_vs_zero_pct >= 0 ? "pos" : "neg"}>{pred.skill_vs_zero_pct >= 0 ? "+" : ""}{pred.skill_vs_zero_pct}%</strong>
                              </span>
                            </div>
                            <div style={{ overflowX: "auto" }}>
                              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 9.5 }}>
                                <thead>
                                  <tr style={{ color: "var(--text-muted)", textAlign: "left", borderBottom: "1px solid var(--border)" }}>
                                    <th style={{ padding: "2px 4px 3px 0" }}>Model</th>
                                    <th style={{ padding: "2px 4px 3px 0", textAlign: "right" }}>Target</th>
                                    <th style={{ padding: "2px 4px 3px 0", textAlign: "right" }}>Move</th>
                                    <th style={{ padding: "2px 4px 3px 0", textAlign: "right" }}>Wt</th>
                                    <th style={{ padding: "2px 4px 3px 0", textAlign: "right" }}>MAE</th>
                                    <th style={{ padding: "2px 0 3px 0", textAlign: "right" }}>Dir%</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {pred.model_votes.map((mv) => (
                                    <tr key={mv.id} style={{ borderBottom: "1px solid rgba(30,41,59,0.45)", opacity: mv.weight_pct < 1 ? 0.52 : 1 }}>
                                      <td style={{ padding: "2px 4px 2px 0", fontWeight: 600, whiteSpace: "nowrap" }}>
                                        {mv.label}
                                      </td>
                                      <td className="mono" style={{ padding: "2px 4px 2px 0", textAlign: "right" }}>{mv.target_price}</td>
                                      <td className={`mono ${mv.pred_pct > 0.05 ? "pos" : mv.pred_pct < -0.05 ? "neg" : ""}`} style={{ padding: "2px 4px 2px 0", textAlign: "right", fontWeight: 700 }}>
                                        {mv.pred_pct >= 0 ? "+" : ""}{mv.pred_pct.toFixed(2)}%
                                      </td>
                                      <td className="mono" style={{ padding: "2px 4px 2px 0", textAlign: "right", color: "var(--text-muted)" }}>{mv.weight_pct.toFixed(0)}%</td>
                                      <td className="mono" style={{ padding: "2px 4px 2px 0", textAlign: "right", color: mv.beats_zero_drift ? "var(--green)" : "var(--text-secondary)" }}>
                                        {mv.val_mae_pct.toFixed(2)}%
                                      </td>
                                      <td className="mono" style={{ padding: "2px 0 2px 0", textAlign: "right", color: mv.dir_acc_pct >= 55 ? "var(--green)" : "var(--text-muted)" }}>
                                        {mv.dir_acc_pct.toFixed(0)}%
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {pred.anchor_0930 && (
                      <div style={{ background: "var(--bg-panel)", border: "1px solid rgba(34,211,238,0.28)", borderRadius: 6, padding: "6px 8px", fontSize: 10.5 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 3 }}>
                          <span style={{ color: "var(--cyan)", fontWeight: 700 }}>
                            09:30 AM LOCKED EOD ({pred.anchor_0930.time_ist})
                          </span>
                          <span className={`badge ${pred.anchor_0930.bias === "BULLISH" ? "badge-green" : "badge-red"}`} style={{ fontSize: 9 }}>
                            {pred.anchor_0930.bias} {pred.anchor_0930.confidence}%
                          </span>
                        </div>
                        <div className="mono" style={{ display: "flex", justifyContent: "space-between", color: "var(--text-secondary)" }}>
                          <span>End: <strong style={{ color: "var(--text-primary)" }}>{pred.anchor_0930.predicted_close}</strong></span>
                          <span>H: <strong className="pos">{pred.anchor_0930.predicted_day_high}</strong></span>
                          <span>L: <strong className="neg">{pred.anchor_0930.predicted_day_low}</strong></span>
                        </div>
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
                  type="button"
                  className={`btn ${bp.direction === "LONG" ? "btn-buy" : "btn-sell"}`}
                  style={{ padding: "9px 10px" }}
                  onClick={onQuickExecute}
                >
                  <Zap size={14} /> Execute {bp.direction} (1% Risk)
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "9px 10px" }}
                  onClick={async () => {
                    if (onCreateAlert) {
                      try {
                        await onCreateAlert({
                          symbol: stockData.symbol,
                          name: stockData.name,
                          currency: stockData.currency,
                          condition: bp.direction === "LONG" ? "ABOVE" : "BELOW",
                          target_price: bp.target_1,
                          baseline_price: stockData.price,
                          note: `AI Blueprint Target 1 (${bp.action})`,
                          notify_browser: true,
                        });
                        await onCreateAlert({
                          symbol: stockData.symbol,
                          name: stockData.name,
                          currency: stockData.currency,
                          condition: bp.direction === "LONG" ? "BELOW" : "ABOVE",
                          target_price: bp.stop_loss,
                          baseline_price: stockData.price,
                          note: `AI Blueprint Stop-Loss (${bp.action})`,
                          notify_browser: true,
                        });
                        alert(`Created Target 1 & Stop-Loss price alerts for ${stockData.symbol}.`);
                      } catch (err) {
                        alert(err.message);
                      }
                      return;
                    }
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
                  Alert AI Levels
                </button>
              </div>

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
                    <span className={`badge ${f.status === "BULLISH" ? "badge-green" : f.status === "BEARISH" ? "badge-red" : "badge-muted"}`} style={{ fontSize: 9 }}>
                      {f.status}
                    </span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="skeleton-box" style={{ height: 220, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
              Computing prediction &amp; trade levels...
            </div>
          )}
        </div>
      </div>

      <MarketAnalyzerPanel
        symbol={stockData?.symbol || activeSymbol}
        interval={interval}
        onCreateAlert={onCreateAlert}
      />

      <AiInsightsPanel insights={stockData?.ai_insights} currencySymbol={stockData?.currency === "USD" ? "$" : "₹"} />

      <ScreenerToolsPanel
        symbol={stockData?.symbol || activeSymbol}
        screenerData={screenerData}
        tickertapeData={tickertapeData}
        usIntel={usIntel}
        yahooFundamentals={yahooFundamentals}
        tradingviewTa={stockData?.tradingview_ta || tvFallback}
        fiscalScorecard={fiscalData}
        tools={stockData?.tools}
        onSelectSymbol={onSelectSymbol}
      />
    </>
  );
}

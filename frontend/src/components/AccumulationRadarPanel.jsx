import React, { useCallback, useEffect, useState } from "react";
import { Bell, Flame, Layers, RefreshCw, ShieldAlert, TrendingDown, TrendingUp } from "lucide-react";
import { apiJson } from "../hooks/useApi";
import Sparkline from "./Sparkline";
import SymbolLogo from "./SymbolLogo";

function curr(c) {
  return c === "USD" ? "$" : "₹";
}

function setupBadgeClass(setup = "") {
  if (setup.includes("CAPITULATION")) return "badge-green";
  if (setup.includes("ETF")) return "badge-cyan";
  if (setup.includes("52W LOW")) return "badge-amber";
  if (setup.includes("DEEP VALUE")) return "badge-purple";
  return "badge-muted";
}

function ColumnCard({ title, subtitle, icon: Icon, accent, items = [], onSelectStock, onQuickAlert, mode }) {
  return (
    <div
      className="card"
      style={{
        padding: "10px 11px",
        display: "flex",
        flexDirection: "column",
        gap: 7,
        borderColor: "var(--border)",
        minWidth: 0,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 6 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5, fontWeight: 800, color: accent }}>
            <Icon size={13} />
            <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{title}</span>
          </div>
          <div style={{ fontSize: 9.5, color: "var(--text-muted)", marginTop: 1 }}>{subtitle}</div>
        </div>
        <span className="badge badge-muted mono" style={{ fontSize: 9.5, flexShrink: 0 }}>{items.length}</span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 5, maxHeight: 390, overflowY: "auto", paddingRight: 2 }}>
        {items.length === 0 ? (
          <div style={{ fontSize: 10.5, color: "var(--text-muted)", padding: "10px 0" }}>No matches right now.</div>
        ) : (
          items.map((it) => {
            const c = curr(it.currency);
            const isPos = (it.pct_change || 0) >= 0;
            const reb = mode === "bounce" ? it.rebound_3d_pct : it.rebound_from_low_pct;
            return (
              <div
                key={`${mode}-${it.symbol}`}
                onClick={() => onSelectStock?.(it.symbol)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && onSelectStock?.(it.symbol)}
                style={{
                  background: "var(--bg-root)",
                  border: "1px solid var(--border)",
                  borderRadius: 7,
                  padding: "6px 8px",
                  cursor: "pointer",
                  display: "flex",
                  flexDirection: "column",
                  gap: 3,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                    <SymbolLogo symbol={it.symbol} name={it.name} size={20} radius={5} />
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                        <strong style={{ fontSize: 11.5, color: "var(--text-primary)", whiteSpace: "nowrap" }}>
                          {it.symbol.replace(".NS", "")}
                        </strong>
                        <span className={`badge ${it.region === "US" ? "badge-cyan" : "badge-muted"}`} style={{ fontSize: 7.5, padding: "1px 4px" }}>
                          {it.asset_type === "ETF" ? `${it.region === "US" ? "US" : "IN"} ETF` : it.region === "US" ? "US" : "IN"}
                        </span>
                      </div>
                      <div style={{ fontSize: 9.2, color: "var(--text-muted)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 145 }}>
                        {it.name}
                      </div>
                    </div>
                  </div>
                  <div style={{ textAlign: "right", flexShrink: 0 }}>
                    <div className="mono" style={{ fontSize: 11.5, fontWeight: 800 }}>
                      {c}{it.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                    </div>
                    <div className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 9.5, fontWeight: 700 }}>
                      {isPos ? "+" : ""}{Number(it.pct_change).toFixed(2)}%
                    </div>
                  </div>
                </div>

                {/* Key metric strip */}
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 4, fontSize: 9.5 }}>
                  <span className="mono" style={{ color: "var(--text-secondary)" }}>
                    {mode === "bounce" ? (
                      <>
                        Low <strong>{c}{it.washout_low_3d}</strong> → <strong className={reb >= 0 ? "pos" : "neg"}>+{reb}%</strong>
                      </>
                    ) : (
                      <>
                        52W Low <strong>{c}{it.low_52w}</strong> (<span className="amber">+{it.pct_from_52w_low}%</span>)
                      </>
                    )}
                  </span>
                  <span className={`badge ${setupBadgeClass(it.setup_type)}`} style={{ fontSize: 7.5, padding: "1px 4px" }}>
                    {it.bounce_score}
                  </span>
                </div>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 5, fontSize: 9 }}>
                  <span className="mono" style={{ color: "var(--text-muted)" }}>
                    Tgt <strong className="pos">{c}{it.rebound_target}</strong> · SL <strong className="neg">{c}{it.invalidation_sl}</strong>
                    {it.vol_climax >= 1.5 ? ` · ${it.vol_climax}xV` : ""}
                  </span>
                  {onQuickAlert && (
                    <button
                      type="button"
                      className="chip"
                      style={{ padding: "1px 5px", fontSize: 8.5, display: "inline-flex", alignItems: "center", gap: 2 }}
                      aria-label={`Alert ${it.symbol}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onQuickAlert(it.symbol, it.price, it.currency, it.name);
                      }}
                    >
                      <Bell size={9} className="amber" />
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

export default function AccumulationRadarPanel({ onSelectStock, onQuickAlert, compact = false, onOpenFull }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [expanded, setExpanded] = useState(!compact);
  const [activeBucket, setActiveBucket] = useState("BOUNCE"); // BOUNCE | IN_LOW | US_LOW | ETF_LOW

  const load = useCallback(async (force = false) => {
    setLoading(true);
    setErr("");
    try {
      const res = await apiJson(`/api/screener/accumulation?force=${force}`);
      if (res) setData(res);
    } catch (e) {
      setErr(e?.message || "Failed to load 52W low & bounce radar");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(false);
  }, [load]);

  const tableRows =
    activeBucket === "BOUNCE"
      ? data?.short_term_bounces || []
      : activeBucket === "IN_LOW"
      ? data?.india_low_stocks || []
      : activeBucket === "US_LOW"
      ? data?.us_low_stocks || []
      : data?.low_etfs || [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Header Bar */}
      <div className="card" style={{ padding: compact && !expanded ? "8px 12px" : "10px 14px", display: "flex", flexDirection: "column", gap: 8 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <div>
            <div className="card-title">
              <TrendingDown size={15} className="amber" />
              52-Week Low Accumulation &amp; Short-Term Washout Bounce Radar
            </div>
            {!compact && (
              <div style={{ fontSize: 10.5, color: "var(--text-muted)", marginTop: 2 }}>
                Scans {data?.counts?.scanned_total ?? "440+"} live India NSE, US NYSE/NASDAQ stocks &amp; ETFs (including Cupid, Patanjali, Nifty/Bank/Mid150/Gold/Silver/US sector ETFs) for real washout rebounds &amp; 52W-low dips.
              </div>
            )}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            {data?.updated_ist && !compact && (
              <span className="mono" style={{ fontSize: 10, color: "var(--text-muted)" }}>{data.updated_ist}</span>
            )}
            <button type="button" className="btn btn-sm" onClick={() => load(true)} disabled={loading}>
              <RefreshCw size={12} /> {loading ? "Scanning..." : "Rescan"}
            </button>
            {compact && (
              <button type="button" className="btn btn-sm" onClick={() => setExpanded((v) => !v)}>
                {expanded ? "Hide" : "Show 4 Columns"}
              </button>
            )}
            {compact && onOpenFull && (
              <button type="button" className="btn btn-primary btn-sm" onClick={onOpenFull}>
                Open Full Radar →
              </button>
            )}
          </div>
        </div>

        {/* Compact Terminal preview strip showing top hits across all 4 buckets */}
        {compact && !expanded && data && (
          <div style={{ display: "flex", gap: 6, overflowX: "auto", paddingBottom: 2, alignItems: "center" }}>
            {[
              ...(data.short_term_bounces || []).slice(0, 2).map((x) => ({ ...x, _tag: "BOUNCE" })),
              ...(data.india_low_stocks || []).slice(0, 2).map((x) => ({ ...x, _tag: "IN LOW" })),
              ...(data.us_low_stocks || []).slice(0, 2).map((x) => ({ ...x, _tag: "US LOW" })),
              ...(data.low_etfs || []).slice(0, 2).map((x) => ({ ...x, _tag: "ETF LOW" })),
            ].map((it) => {
              const c = curr(it.currency);
              return (
                <button
                  key={`cp-${it._tag}-${it.symbol}`}
                  type="button"
                  className="chip"
                  onClick={() => onSelectStock?.(it.symbol)}
                  style={{ display: "inline-flex", alignItems: "center", gap: 5, padding: "3px 8px", fontSize: 10.2, flexShrink: 0 }}
                  title={`${it._tag}: ${it.name} · Low ${c}${it.washout_low_3d} -> ${c}${it.price}`}
                >
                  <SymbolLogo symbol={it.symbol} name={it.name} size={14} radius={3} />
                  <span style={{ fontSize: 8.5, color: it._tag === "BOUNCE" ? "var(--green)" : "var(--amber)", fontWeight: 800 }}>{it._tag}</span>
                  <strong style={{ color: "var(--text-primary)" }}>{it.symbol.replace(".NS", "")}</strong>
                  <span className="mono pos">
                    +{it._tag === "BOUNCE" ? it.rebound_3d_pct : it.pct_from_52w_low}%
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {err && (
        <div role="alert" className="card" style={{ color: "var(--red)", fontSize: 11 }}>{err}</div>
      )}

      {!data && loading && !compact ? (
        <div className="skeleton-box card" style={{ height: 240, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
          Fetching 1-month daily OHLCV across India &amp; US 52W-low stocks and ETFs…
        </div>
      ) : expanded && data ? (
        <>
          {/* 4 Dedicated Special Columns Side-by-Side */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(250px, 1fr))", gap: 10 }}>
            <ColumnCard
              title="Short-Term Bounce (2–5D)"
              subtitle="Cupid / Patanjali washout rebound setups"
              icon={Flame}
              accent="#34d399"
              items={data?.short_term_bounces || []}
              onSelectStock={onSelectStock}
              onQuickAlert={onQuickAlert}
              mode="bounce"
            />
            <ColumnCard
              title="India 52W Low Accumulate"
              subtitle="NSE stocks near 52W low w/ support"
              icon={TrendingDown}
              accent="#fbbf24"
              items={data?.india_low_stocks || []}
              onSelectStock={onSelectStock}
              onQuickAlert={onQuickAlert}
              mode="low52"
            />
            <ColumnCard
              title="US 52W Low Accumulate"
              subtitle="NYSE/NASDAQ dips near 52W low"
              icon={TrendingUp}
              accent="#22d3ee"
              items={data?.us_low_stocks || []}
              onSelectStock={onSelectStock}
              onQuickAlert={onQuickAlert}
              mode="low52"
            />
            <ColumnCard
              title="52W Low ETFs (IN & US)"
              subtitle="Diversified sector/index ETF dips"
              icon={Layers}
              accent="#a78bfa"
              items={data?.low_etfs || []}
              onSelectStock={onSelectStock}
              onQuickAlert={onQuickAlert}
              mode="low52"
            />
          </div>

          {/* Detailed Ranked Table with Exact Low -> Now Bounce, Vol Climax, Target & SL */}
          <div className="card">
            <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
              <div className="card-title">
                Detailed Setup Matrix — Entry, Washout Low, Target &amp; Risk
              </div>
              <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                {[
                  ["BOUNCE", `Short-Term Bounce (${data?.counts?.short_term_bounces ?? 0})`],
                  ["IN_LOW", `IN 52W Low (${data?.counts?.india_low_stocks ?? 0})`],
                  ["US_LOW", `US 52W Low (${data?.counts?.us_low_stocks ?? 0})`],
                  ["ETF_LOW", `52W Low ETFs (${data?.low_etfs?.length ?? 0})`],
                ].map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className={`chip ${activeBucket === id ? "active" : ""}`}
                    onClick={() => setActiveBucket(id)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ overflowX: "auto" }}>
              <table className="data-table compact">
                <thead>
                  <tr>
                    <th>Asset</th>
                    <th>Price / 1D</th>
                    <th>3D–5D Low → Now</th>
                    <th>2D / 5D %</th>
                    <th>52W Low / DD</th>
                    <th>Vol Climax</th>
                    <th>Trend</th>
                    <th>Target / SL (R:R)</th>
                    <th>Setup &amp; Live Reasons</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {tableRows.map((it) => {
                    const c = curr(it.currency);
                    const isPos = (it.pct_change || 0) >= 0;
                    return (
                      <tr key={`tbl-${it.symbol}`}>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                            <SymbolLogo symbol={it.symbol} name={it.name} size={22} radius={5} />
                            <div>
                              <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                                <strong style={{ color: "var(--cyan)", cursor: "pointer" }} onClick={() => onSelectStock?.(it.symbol)}>
                                  {it.symbol}
                                </strong>
                                <span className={`badge ${it.asset_type === "ETF" ? "badge-purple" : it.region === "US" ? "badge-cyan" : "badge-muted"}`} style={{ fontSize: 7.5 }}>
                                  {it.asset_type === "ETF" ? `${it.region === "US" ? "US" : "IN"} ETF` : it.region}
                                </span>
                              </div>
                              <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>{it.name} · {it.sector}</div>
                            </div>
                          </div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap" }}>
                          <div style={{ fontWeight: 700 }}>{c}{it.price.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
                          <div className={isPos ? "pos" : "neg"} style={{ fontSize: 9.5 }}>
                            {isPos ? "+" : ""}{Number(it.pct_change).toFixed(2)}%
                          </div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap" }}>
                          <div>
                            <span style={{ color: "var(--text-muted)" }}>{c}{it.washout_low}</span> → <strong>{c}{it.price}</strong>
                          </div>
                          <div style={{ fontSize: 9.5 }}>
                            <span className="pos">+{it.rebound_from_low_pct}%</span>
                            <span style={{ color: "var(--text-muted)" }}> ({it.washout_date})</span>
                          </div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap", fontSize: 10 }}>
                          <div className={it.change_2d_pct >= 0 ? "pos" : "neg"}>2D {it.change_2d_pct >= 0 ? "+" : ""}{it.change_2d_pct}%</div>
                          <div className={it.change_5d_pct >= 0 ? "pos" : "neg"}>5D {it.change_5d_pct >= 0 ? "+" : ""}{it.change_5d_pct}%</div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap", fontSize: 10 }}>
                          <div>{c}{it.low_52w} <span className="amber">(+{it.pct_from_52w_low}%)</span></div>
                          <div style={{ color: "var(--text-muted)" }}>DD {it.drawdown_52w_pct}%</div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap", fontSize: 10 }}>
                          <div className={(it.vol_climax || 0) >= 2.0 ? "cyan" : ""} style={{ fontWeight: 700 }}>
                            {it.vol_climax != null ? `${it.vol_climax}x` : "—"}
                          </div>
                          <div style={{ color: "var(--text-muted)" }}>Cls {it.close_pos_pct}%</div>
                        </td>
                        <td>
                          <Sparkline data={it.sparkline} positive={it.change_2d_pct >= 0} width={52} height={18} />
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap", fontSize: 10 }}>
                          <div className="pos">T: {c}{it.rebound_target} (+{it.upside_pct}%)</div>
                          <div className="neg">SL: {c}{it.invalidation_sl} · {it.rr_ratio}R</div>
                        </td>
                        <td style={{ maxWidth: 210 }}>
                          <div style={{ display: "flex", gap: 4, alignItems: "center", flexWrap: "wrap" }}>
                            <span className={`badge ${setupBadgeClass(it.setup_type)}`} style={{ fontSize: 8 }}>
                              {it.setup_type} ({it.bounce_score})
                            </span>
                          </div>
                          <div style={{ fontSize: 9.2, color: "var(--text-secondary)", marginTop: 2 }}>
                            {(it.reasons || []).join(" · ")}
                          </div>
                          <div style={{ fontSize: 8.8, color: it.risk_flag.includes("HIGH VOL") || it.risk_flag.includes("KNIFE") ? "var(--amber)" : "var(--text-muted)", marginTop: 1 }}>
                            {it.risk_flag}
                          </div>
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: 4 }}>
                            <button type="button" className="btn btn-primary btn-sm" onClick={() => onSelectStock?.(it.symbol)}>Chart</button>
                            {onQuickAlert && (
                              <button
                                type="button"
                                className="btn btn-sm"
                                aria-label={`Set alert for ${it.symbol}`}
                                onClick={() => onQuickAlert(it.symbol, it.price, it.currency, it.name)}
                              >
                                <Bell size={11} className="amber" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {tableRows.length === 0 && (
                    <tr>
                      <td colSpan={10} style={{ textAlign: "center", color: "var(--text-muted)", padding: 14 }}>
                        No candidates match this bucket right now.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div style={{ marginTop: 8, fontSize: 9.5, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
              <ShieldAlert size={11} className="amber" />
              <span>{data?.note}</span>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

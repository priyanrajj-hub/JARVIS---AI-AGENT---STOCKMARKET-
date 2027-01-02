import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronUp, Globe, RefreshCw, Search, TrendingDown, TrendingUp } from "lucide-react";
import { apiJson } from "../hooks/useApi";
import Sparkline from "./Sparkline";

const QUICK_PEEK_SYMBOLS = [
  "^NSEI",
  "^BSESN",
  "^GSPC",
  "^IXIC",
  "^FTSE",
  "^GDAXI",
  "^N225",
  "^HSI",
  "000001.SS",
  "^KS11",
  "^AXJO",
  "VT",
];

function fmtPrice(val, currency = "") {
  if (val == null || Number.isNaN(Number(val))) return "—";
  const num = Number(val);
  if (currency === "INR") return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  if (currency === "USD") return `$${num.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return num.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export default function WorldIndicesPanel({
  onSelectSymbol,
  compact = false,
  defaultExpanded = false,
  initialRegion = "All",
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [expanded, setExpanded] = useState(!compact || defaultExpanded);
  const [region, setRegion] = useState(initialRegion);
  const [sortBy, setSortBy] = useState("pct_desc");
  const [query, setQuery] = useState("");

  const loadWorld = useCallback(async (force = false) => {
    setLoading(true);
    setErr("");
    try {
      const res = await apiJson(`/api/market/world-indices?force=${force}`);
      if (res) setData(res);
    } catch (e) {
      setErr(e?.message || "Failed to load world indices");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWorld(false);
  }, [loadWorld]);

  const exchangeCounts = data?.exchange_counts || [];
  const summary = data?.summary || {};
  const regions = data?.regions || ["All", "India", "Americas", "Europe", "Asia-Pacific", "Index Funds"];

  const filteredItems = useMemo(() => {
    if (!data) return [];
    const base =
      region === "Index Funds"
        ? data.index_funds || []
        : region === "All"
        ? [...(data.indices || []), ...(data.index_funds || [])]
        : (data.indices || []).filter((x) => x.region === region);

    const q = query.trim().toLowerCase();
    const matched = q
      ? base.filter(
          (x) =>
            x.name.toLowerCase().includes(q) ||
            x.country.toLowerCase().includes(q) ||
            x.symbol.toLowerCase().includes(q) ||
            (x.exchange || "").toLowerCase().includes(q) ||
            (x.etf_label || "").toLowerCase().includes(q)
        )
      : base;

    const sorted = [...matched];
    if (sortBy === "pct_desc") sorted.sort((a, b) => (b.pct_change || 0) - (a.pct_change || 0));
    else if (sortBy === "pct_asc") sorted.sort((a, b) => (a.pct_change || 0) - (b.pct_change || 0));
    else if (sortBy === "country") sorted.sort((a, b) => a.country.localeCompare(b.country) || a.name.localeCompare(b.name));
    else if (sortBy === "companies") sorted.sort((a, b) => (b.companies_num || 0) - (a.companies_num || 0));
    return sorted;
  }, [data, region, sortBy, query]);

  const quickPeek = useMemo(() => {
    if (!data) return [];
    const all = [...(data.indices || []), ...(data.index_funds || [])];
    const bySym = new Map(all.map((x) => [x.symbol, x]));
    return QUICK_PEEK_SYMBOLS.map((s) => bySym.get(s)).filter(Boolean);
  }, [data]);

  return (
    <section
      className="card"
      aria-label="Index of World Today"
      style={{
        padding: compact && !expanded ? "9px 12px" : "12px 14px",
        display: "flex",
        flexDirection: "column",
        gap: 9,
      }}
    >
      {/* Header Row */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", minWidth: 0 }}>
          <Globe size={15} className="cyan" />
          <span style={{ fontSize: 12, fontWeight: 800, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--text-primary)" }}>
            Index of World Today
          </span>
          <span className="badge badge-muted" style={{ fontSize: 9.5 }}>
            {summary.total_indices || 30} Indices · {summary.total_funds || 15} Funds
          </span>
          {summary.open_count != null && (
            <span className={`badge ${summary.open_count > 0 ? "badge-green" : "badge-muted"}`} style={{ fontSize: 9.5 }}>
              {summary.open_count} Open Now
            </span>
          )}
          {(summary.advances != null || summary.declines != null) && (
            <span className="mono" style={{ fontSize: 10.5, display: "inline-flex", gap: 5 }}>
              <span className="pos">{summary.advances ?? 0}↑</span>
              <span className="neg">{summary.declines ?? 0}↓</span>
            </span>
          )}
          {summary.best && (
            <button
              type="button"
              className="chip"
              onClick={() => onSelectSymbol?.(summary.best.symbol)}
              style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 10, padding: "2px 6px" }}
              title={`Best today: ${summary.best.name} (${summary.best.country})`}
            >
              <TrendingUp size={10} className="pos" />
              <img src={summary.best.flag_src} alt={summary.best.iso2} width={14} height={10} style={{ borderRadius: 2, objectFit: "cover" }} />
              <span>{summary.best.name}</span>
              <span className="mono pos">+{summary.best.pct_change.toFixed(2)}%</span>
            </button>
          )}
          {summary.worst && (
            <button
              type="button"
              className="chip"
              onClick={() => onSelectSymbol?.(summary.worst.symbol)}
              style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 10, padding: "2px 6px" }}
              title={`Weakest today: ${summary.worst.name} (${summary.worst.country})`}
            >
              <TrendingDown size={10} className="neg" />
              <img src={summary.worst.flag_src} alt={summary.worst.iso2} width={14} height={10} style={{ borderRadius: 2, objectFit: "cover" }} />
              <span>{summary.worst.name}</span>
              <span className="mono neg">{summary.worst.pct_change.toFixed(2)}%</span>
            </button>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 5, flexShrink: 0 }}>
          {data?.updated_ist && (
            <span className="mono" style={{ fontSize: 10, color: "var(--text-muted)" }}>
              {data.updated_ist}
            </span>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => loadWorld(true)}
            disabled={loading}
            aria-label="Refresh world indices"
            title="Refresh global indices & funds"
          >
            <RefreshCw size={11} /> {loading ? "Syncing..." : "Refresh"}
          </button>
          {compact && (
            <button
              type="button"
              className={`btn btn-sm ${expanded ? "" : "btn-primary"}`}
              onClick={() => setExpanded((v) => !v)}
              aria-expanded={expanded}
            >
              {expanded ? (
                <>
                  Hide <ChevronUp size={12} />
                </>
              ) : (
                <>
                  All Countries &amp; Funds <ChevronDown size={12} />
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {/* Exchange Listed Company Counts Strip (NSE, BSE, S&P 500, NASDAQ, DOW) */}
      {exchangeCounts.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))",
            gap: 6,
          }}
        >
          {exchangeCounts.map((ex) => (
            <button
              key={ex.id}
              type="button"
              onClick={() => onSelectSymbol?.(ex.symbol)}
              title={ex.detail}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                textAlign: "left",
                padding: "6px 9px",
                borderRadius: 8,
                background: "var(--bg-root)",
                border: "1px solid var(--border)",
                cursor: "pointer",
                color: "inherit",
              }}
            >
              <img
                src={ex.emblem}
                alt={ex.name}
                width={26}
                height={26}
                style={{ borderRadius: 6, objectFit: "cover", flexShrink: 0, border: "1px solid rgba(148,163,184,0.22)" }}
              />
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 4 }}>
                  <span style={{ fontWeight: 700, fontSize: 11, whiteSpace: "nowrap", display: "inline-flex", alignItems: "center", gap: 4 }}>
                    <img src={`/logos/flags/${ex.iso2}.svg`} alt={ex.iso2} width={13} height={9} style={{ borderRadius: 1, objectFit: "cover" }} />
                    {ex.name}
                  </span>
                  <span className="mono cyan" style={{ fontSize: 11, fontWeight: 800, whiteSpace: "nowrap" }}>
                    {ex.listed_companies}
                  </span>
                </div>
                <div style={{ fontSize: 9.5, color: "var(--text-muted)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                  {ex.id === "NSE"
                    ? `NIFTY 50 · ${ex.tracked_in_app} live in app`
                    : ex.id === "BSE"
                    ? `SENSEX 30 · ~4,900+ active`
                    : ex.id === "SP500"
                    ? `503 stock lines · ${ex.tracked_in_app} US in app`
                    : ex.id === "NASDAQ"
                    ? `NDX 100 · Composite ~3,350+`
                    : `30 blue-chip leaders`}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}

      {err && (
        <div role="alert" style={{ fontSize: 11, color: "var(--red)" }}>
          {err}
        </div>
      )}

      {/* Compact collapsed quick-peek strip */}
      {compact && !expanded && quickPeek.length > 0 && (
        <div
          style={{
            display: "flex",
            gap: 6,
            overflowX: "auto",
            paddingBottom: 2,
            alignItems: "center",
          }}
        >
          {quickPeek.map((item) => {
            const isPos = (item.pct_change || 0) >= 0;
            return (
              <button
                key={item.symbol}
                type="button"
                className="chip"
                onClick={() => onSelectSymbol?.(item.symbol)}
                title={`${item.country} · ${item.name} (${item.companies_label} cos)`}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                  padding: "3px 8px",
                  fontSize: 10.5,
                  flexShrink: 0,
                }}
              >
                <img src={item.flag_src} alt={item.country} width={15} height={11} style={{ borderRadius: 2, objectFit: "cover" }} />
                <strong style={{ color: "var(--text-primary)" }}>{item.name}</strong>
                <span className={`mono ${isPos ? "pos" : "neg"}`}>
                  {isPos ? "+" : ""}
                  {Number(item.pct_change).toFixed(2)}%
                </span>
              </button>
            );
          })}
        </div>
      )}

      {/* Full interactive World Indices & Index Funds Table */}
      {expanded && (
        <>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
              {regions.map((r) => (
                <button
                  key={r}
                  type="button"
                  className={`chip ${region === r ? "active" : ""}`}
                  onClick={() => setRegion(r)}
                >
                  {r}
                </button>
              ))}
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <div style={{ position: "relative" }}>
                <Search size={12} style={{ position: "absolute", left: 7, top: 7, color: "var(--text-muted)" }} />
                <input
                  className="input-field"
                  style={{ width: 175, paddingLeft: 24, fontSize: 11, paddingTop: 4, paddingBottom: 4 }}
                  placeholder="Country, index, or ETF..."
                  aria-label="Filter world indices"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
              <select
                className="input-field"
                style={{ width: 138, fontSize: 11, padding: "4px 6px" }}
                aria-label="Sort world indices"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
              >
                <option value="pct_desc">Top Gainers First</option>
                <option value="pct_asc">Top Losers First</option>
                <option value="companies">Most Companies</option>
                <option value="country">Country A–Z</option>
              </select>
            </div>
          </div>

          {!data && loading ? (
            <div className="skeleton-box" style={{ height: 180, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-muted)" }}>
              Loading global indices &amp; index funds across 23 markets…
            </div>
          ) : (
            <div style={{ overflowX: "auto", maxHeight: 420, overflowY: "auto" }}>
              <table className="data-table compact">
                <thead style={{ position: "sticky", top: 0, background: "var(--bg-panel)", zIndex: 1 }}>
                  <tr>
                    <th>Country</th>
                    <th>Index / Fund</th>
                    <th>Companies</th>
                    <th>Level</th>
                    <th>Today %</th>
                    <th>5D Trend</th>
                    <th>Session</th>
                    <th>Index Fund (ETF)</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredItems.map((item) => {
                    const isPos = (item.pct_change || 0) >= 0;
                    return (
                      <tr key={item.symbol}>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 6, whiteSpace: "nowrap" }}>
                            <img
                              src={item.flag_src}
                              alt={item.country}
                              width={18}
                              height={13}
                              style={{ borderRadius: 2, objectFit: "cover", border: "1px solid rgba(148,163,184,0.25)", flexShrink: 0 }}
                            />
                            <span style={{ fontWeight: 600 }}>{item.country}</span>
                          </div>
                        </td>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                            {item.icon_src && (
                              <img
                                src={item.icon_src}
                                alt={item.name}
                                width={20}
                                height={20}
                                style={{
                                  borderRadius: 5,
                                  objectFit: item.icon_src.endsWith("nippon.png") ? "contain" : "cover",
                                  background: item.icon_src.endsWith("nippon.png") ? "#f8fafc" : "transparent",
                                  padding: item.icon_src.endsWith("nippon.png") ? 1 : 0,
                                  border: "1px solid rgba(148,163,184,0.22)",
                                  flexShrink: 0,
                                }}
                              />
                            )}
                            <div>
                              <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                                <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>{item.name}</span>
                                {item.is_etf && <span className="badge badge-purple" style={{ fontSize: 8.5, padding: "1px 4px" }}>ETF</span>}
                              </div>
                              <div style={{ fontSize: 9.5, color: "var(--text-muted)" }}>
                                {item.symbol} · {item.exchange}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="mono" style={{ whiteSpace: "nowrap", color: "var(--text-secondary)" }}>
                          {item.companies_label}
                        </td>
                        <td className="mono" style={{ fontWeight: 700, whiteSpace: "nowrap" }}>
                          {fmtPrice(item.price, item.currency)}
                        </td>
                        <td className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontWeight: 700, whiteSpace: "nowrap" }}>
                          {isPos ? "▲ +" : "▼ "}
                          {Number(item.pct_change).toFixed(2)}%
                        </td>
                        <td>
                          <Sparkline data={item.sparkline} positive={isPos} width={54} height={18} />
                        </td>
                        <td>
                          <span className={`badge ${item.is_open ? "badge-green" : "badge-muted"}`} style={{ fontSize: 8.5 }}>
                            {item.is_open ? "OPEN" : "CLOSED"}
                          </span>
                        </td>
                        <td>
                          {item.etf_symbol ? (
                            <button
                              type="button"
                              className="chip"
                              style={{ fontSize: 9.5, padding: "2px 6px" }}
                              onClick={() => onSelectSymbol?.(item.etf_symbol)}
                              title={`Open ${item.etf_symbol} index fund chart`}
                            >
                              {item.etf_label || item.etf_symbol}
                            </button>
                          ) : item.is_etf ? (
                            <span style={{ fontSize: 9.5, color: "var(--cyan)" }}>Direct Fund</span>
                          ) : (
                            <span style={{ fontSize: 9.5, color: "var(--text-muted)" }}>—</span>
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => onSelectSymbol?.(item.symbol)}
                          >
                            Chart
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {filteredItems.length === 0 && (
                    <tr>
                      <td colSpan={9} style={{ textAlign: "center", color: "var(--text-muted)", padding: 14 }}>
                        No indices or funds match “{query}”.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          <div style={{ fontSize: 9.5, color: "var(--text-muted)", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
            <span>
              Listed company counts are approximate exchange totals (India unique NSE+BSE ~5,900+ · S&amp;P 500 = 500 cos / 503 stock lines).
            </span>
            <span>60s cached Yahoo daily close-to-close spark quotes · Click any index or ETF to load AI forecast.</span>
          </div>
        </>
      )}
    </section>
  );
}

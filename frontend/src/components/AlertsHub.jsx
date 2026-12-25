import React, { useMemo, useState } from "react";
import { Bell, BellRing, CheckCircle2, Pause, Play, RefreshCw, RotateCcw, Trash2, Volume2, VolumeX } from "lucide-react";
import SymbolLogo from "./SymbolLogo";

const CONDITIONS = [
  { id: "ABOVE", label: "Price Above (≥)" },
  { id: "BELOW", label: "Price Below (≤)" },
  { id: "CROSS", label: "Crosses Target" },
  { id: "PCT_UP", label: "% Move Up (≥)" },
  { id: "PCT_DOWN", label: "% Move Down (≤)" },
];

export default function AlertsHub({
  alerts = [],
  activeSymbol = "RELIANCE.NS",
  activePrice = 0,
  activeCurrency = "INR",
  notifPermission = "default",
  soundEnabled = true,
  onToggleSound,
  onRequestNotifPermission,
  onCreateAlert,
  onUpdateStatus,
  onDeleteAlert,
  onCheckNow,
  onSelectStock,
  checking = false,
}) {
  const [symbol, setSymbol] = useState(activeSymbol);
  const [condition, setCondition] = useState("ABOVE");
  const [targetPrice, setTargetPrice] = useState(
    activePrice > 0 ? String((activePrice * 1.02).toFixed(2)) : ""
  );
  const [pctThreshold, setPctThreshold] = useState("2.0");
  const [note, setNote] = useState("");
  const [notifyWebhook, setNotifyWebhook] = useState(false);
  const [repeatMode, setRepeatMode] = useState(false);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState("");

  const currSym = useMemo(() => {
    const s = (symbol || "").toUpperCase();
    return s.endsWith(".NS") || s.endsWith(".BO") || s.startsWith("^NSE") || s === "^BSESN"
      ? "₹"
      : activeSymbol.toUpperCase() === s && activeCurrency === "INR"
      ? "₹"
      : "$";
  }, [symbol, activeSymbol, activeCurrency]);

  const applyPreset = (pct) => {
    const base = symbol.toUpperCase() === activeSymbol.toUpperCase() && activePrice > 0 ? activePrice : Number(targetPrice) || 0;
    if (condition === "PCT_UP" || condition === "PCT_DOWN") {
      setCondition(pct >= 0 ? "PCT_UP" : "PCT_DOWN");
      setPctThreshold(String(Math.abs(pct)));
      return;
    }
    setCondition(pct >= 0 ? "ABOVE" : "BELOW");
    if (base > 0) setTargetPrice((base * (1 + pct / 100)).toFixed(2));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setFeedback("");
    setSubmitting(true);
    try {
      const payload = {
        symbol: symbol.trim().toUpperCase(),
        condition,
        note: note.trim(),
        notify_webhook: notifyWebhook,
        notify_browser: true,
        repeat_mode: repeatMode,
      };
      if (condition === "PCT_UP" || condition === "PCT_DOWN") {
        payload.pct_threshold = Number(pctThreshold);
        if (symbol.toUpperCase() === activeSymbol.toUpperCase() && activePrice > 0) {
          payload.baseline_price = activePrice;
        }
      } else {
        payload.target_price = Number(targetPrice);
      }
      await onCreateAlert?.(payload);
      setNote("");
      setFeedback(`Alert saved for ${payload.symbol} (${condition}).`);
    } catch (err) {
      setFeedback(`Error: ${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const counts = {
    ALL: alerts.length,
    ACTIVE: alerts.filter((a) => a.status === "ACTIVE").length,
    TRIGGERED: alerts.filter((a) => a.status === "TRIGGERED").length,
    PAUSED: alerts.filter((a) => a.status === "PAUSED").length,
  };

  const filtered = alerts.filter((a) => statusFilter === "ALL" || a.status === statusFilter);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Notification Controls Bar */}
      <div className="card" style={{ padding: "12px 14px", display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <BellRing size={18} className="cyan" />
          <div>
            <div style={{ fontWeight: 800, fontSize: 14 }}>Stock Price Alerts &amp; Live Watchdog</div>
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
              Monitors ANY NSE or US stock every 30s — triggers toast, chime, Browser Notification &amp; optional Discord/Telegram webhook.
            </div>
          </div>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <button
            type="button"
            className={`btn btn-sm ${notifPermission === "granted" ? "" : "btn-primary"}`}
            onClick={onRequestNotifPermission}
            disabled={notifPermission === "granted" || notifPermission === "unsupported"}
          >
            <Bell size={12} />
            {notifPermission === "granted"
              ? "Browser Push ON"
              : notifPermission === "denied"
              ? "Push Blocked (Allow in Browser)"
              : notifPermission === "unsupported"
              ? "Push Unavailable"
              : "Enable Browser Alerts"}
          </button>
          <button type="button" className="btn btn-sm" onClick={onToggleSound} aria-label="Toggle alert sound">
            {soundEnabled ? <Volume2 size={12} className="cyan" /> : <VolumeX size={12} />}
            {soundEnabled ? "Chime ON" : "Muted"}
          </button>
          <button type="button" className="btn btn-sm" onClick={onCheckNow} disabled={checking}>
            <RefreshCw size={12} /> {checking ? "Checking..." : "Check Prices Now"}
          </button>
        </div>
      </div>

      {/* Create Alert Form */}
      <form className="card" onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div className="card-title">Create New Price Alert</div>
          <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
            {[-5, -2, 2, 5, 10].map((pct) => (
              <button key={pct} type="button" className="chip" style={{ fontSize: 10 }} onClick={() => applyPreset(pct)}>
                {pct > 0 ? `+${pct}%` : `${pct}%`}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 8, alignItems: "end" }}>
          <div>
            <label htmlFor="alert-symbol" className="metric-label">Symbol (NSE / US)</label>
            <input
              id="alert-symbol"
              className="input-field mono"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              placeholder="e.g. NVDA, AAPL, RELIANCE.NS"
              required
            />
          </div>
          <div>
            <label htmlFor="alert-condition" className="metric-label">Condition</label>
            <select
              id="alert-condition"
              className="input-field"
              value={condition}
              onChange={(e) => setCondition(e.target.value)}
            >
              {CONDITIONS.map((c) => (
                <option key={c.id} value={c.id}>{c.label}</option>
              ))}
            </select>
          </div>
          {condition === "PCT_UP" || condition === "PCT_DOWN" ? (
            <div>
              <label htmlFor="alert-pct" className="metric-label">Move Threshold (%)</label>
              <input
                id="alert-pct"
                type="number"
                step="0.1"
                min="0.1"
                className="input-field mono"
                value={pctThreshold}
                onChange={(e) => setPctThreshold(e.target.value)}
                required
              />
            </div>
          ) : (
            <div>
              <label htmlFor="alert-target" className="metric-label">Target Price ({currSym})</label>
              <input
                id="alert-target"
                type="number"
                step="0.01"
                min="0.01"
                className="input-field mono"
                value={targetPrice}
                onChange={(e) => setTargetPrice(e.target.value)}
                placeholder="Enter target price"
                required
              />
            </div>
          )}
          <div>
            <label htmlFor="alert-note" className="metric-label">Note (Optional)</label>
            <input
              id="alert-note"
              className="input-field"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. 52W Breakout / Dip Buy"
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={submitting} style={{ height: 34 }}>
            <Bell size={13} /> {submitting ? "Saving..." : "Set Alert"}
          </button>
        </div>

        <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center", fontSize: 11, color: "var(--text-secondary)" }}>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 5, cursor: "pointer" }}>
            <input type="checkbox" checked={notifyWebhook} onChange={(e) => setNotifyWebhook(e.target.checked)} />
            Also send to Discord / Telegram Webhook (configured in Plugins &amp; CI)
          </label>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 5, cursor: "pointer" }}>
            <input type="checkbox" checked={repeatMode} onChange={(e) => setRepeatMode(e.target.checked)} />
            Keep active (repeat on check)
          </label>
          {feedback && (
            <span className={feedback.startsWith("Error") ? "neg" : "pos"} style={{ fontWeight: 700 }}>
              {feedback}
            </span>
          )}
        </div>
      </form>

      {/* Alerts List */}
      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
          <div className="card-title">Configured Alerts ({counts.ALL})</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {["ALL", "ACTIVE", "TRIGGERED", "PAUSED"].map((st) => (
              <button key={st} className={`chip ${statusFilter === st ? "active" : ""}`} onClick={() => setStatusFilter(st)}>
                {st} ({counts[st]})
              </button>
            ))}
          </div>
        </div>

        {filtered.length === 0 ? (
          <div style={{ padding: 20, color: "var(--text-muted)", textAlign: "center", fontSize: 12 }}>
            No {statusFilter === "ALL" ? "" : statusFilter.toLowerCase() + " "}alerts yet. Use the form above or click the bell icon on any stock in the Terminal or Screener.
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th>Rule &amp; Target</th>
                  <th>Live Price</th>
                  <th>Distance</th>
                  <th>Status</th>
                  <th>Note</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((a) => {
                  const symC = a.currency === "USD" ? "$" : "₹";
                  const dist = a.distance_pct;
                  return (
                    <tr key={a.id}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <SymbolLogo symbol={a.symbol} name={a.name} size={22} />
                          <div>
                            <button
                              type="button"
                              style={{ background: "none", border: "none", padding: 0, color: "var(--cyan)", fontWeight: 700, cursor: "pointer" }}
                              onClick={() => onSelectStock?.(a.symbol)}
                            >
                              {a.symbol}
                            </button>
                            <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>{a.name}</div>
                          </div>
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 11.5 }}>
                        <span className="badge badge-muted" style={{ fontSize: 9, marginRight: 5 }}>{a.condition}</span>
                        {a.target_price ? `${symC}${Number(a.target_price).toLocaleString("en-US", { minimumFractionDigits: 2 })}` : `${a.pct_threshold}%`}
                        {a.notify_webhook && <span className="badge badge-purple" style={{ fontSize: 8.5, marginLeft: 5 }}>WH</span>}
                      </td>
                      <td className="mono" style={{ fontWeight: 700 }}>
                        {a.current_price != null ? `${symC}${Number(a.current_price).toLocaleString("en-US", { minimumFractionDigits: 2 })}` : "—"}
                      </td>
                      <td className="mono" style={{ fontSize: 11 }}>
                        {dist != null ? (
                          <span className={Math.abs(dist) <= 1 ? "amber" : dist > 0 ? "pos" : "neg"} style={{ fontWeight: 700 }}>
                            {dist > 0 ? `+${dist}%` : `${dist}%`}
                          </span>
                        ) : "—"}
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            a.status === "TRIGGERED" ? "badge-green" : a.status === "PAUSED" ? "badge-muted" : "badge-cyan"
                          }`}
                          style={{ fontSize: 9 }}
                        >
                          {a.status === "TRIGGERED" && <CheckCircle2 size={9} style={{ marginRight: 3 }} />}
                          {a.status}
                        </span>
                        {a.triggered_at && (
                          <div style={{ fontSize: 9.5, color: "var(--text-muted)", marginTop: 2 }}>{a.triggered_at}</div>
                        )}
                      </td>
                      <td style={{ fontSize: 11, color: "var(--text-secondary)", maxWidth: 180 }}>{a.note || "—"}</td>
                      <td>
                        <div style={{ display: "flex", gap: 4 }}>
                          {a.status === "ACTIVE" ? (
                            <button type="button" className="btn btn-sm" title="Pause alert" aria-label="Pause alert" onClick={() => onUpdateStatus?.(a.id, "PAUSED")}>
                              <Pause size={11} />
                            </button>
                          ) : a.status === "PAUSED" ? (
                            <button type="button" className="btn btn-sm" title="Resume alert" aria-label="Resume alert" onClick={() => onUpdateStatus?.(a.id, "ACTIVE")}>
                              <Play size={11} />
                            </button>
                          ) : (
                            <button type="button" className="btn btn-sm" title="Rearm alert" aria-label="Rearm alert" onClick={() => onUpdateStatus?.(a.id, "ACTIVE")}>
                              <RotateCcw size={11} />
                            </button>
                          )}
                          <button type="button" className="btn btn-sm" title="Delete alert" aria-label="Delete alert" onClick={() => onDeleteAlert?.(a.id)}>
                            <Trash2 size={11} className="neg" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

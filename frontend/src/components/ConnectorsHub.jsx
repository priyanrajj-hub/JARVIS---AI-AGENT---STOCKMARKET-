import React, { useEffect, useState } from "react";
import { Plug, GitBranch, Webhook, Send, CheckCircle2, Save } from "lucide-react";

export default function ConnectorsHub({ connectorsData, onSaveSettings, onTestAlert, onSimulateWebhook, onRefresh }) {
  const [geminiKey, setGeminiKey] = useState("");
  const [alertUrl, setAlertUrl] = useState("");
  const [tvSecret, setTvSecret] = useState("jarvis-live-secret");
  const [statusMsg, setStatusMsg] = useState("");

  useEffect(() => {
    if (connectorsData?.settings) {
      setAlertUrl(connectorsData.settings.alert_webhook_url || "");
      setTvSecret(connectorsData.settings.tradingview_secret || "jarvis-live-secret");
    }
  }, [connectorsData]);

  if (!connectorsData) return null;
  const gh = connectorsData.github_coderabbit || {};

  const handleSave = async (e) => {
    e.preventDefault();
    setStatusMsg("Saving...");
    try {
      await onSaveSettings({
        ...(geminiKey ? { gemini_api_key: geminiKey } : {}),
        alert_webhook_url: alertUrl,
        tradingview_secret: tvSecret,
      });
      setGeminiKey("");
      setStatusMsg("Connector settings saved.");
    } catch (err) {
      setStatusMsg(`Error: ${err.message}`);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* GitHub + CodeRabbit Status */}
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <GitBranch size={15} className="cyan" /> GitHub Repository, CodeRabbit AI & CI Pipeline
          </div>
          <button className="btn btn-sm" onClick={onRefresh}>Refresh Status</button>
        </div>

        <div className="metrics-grid">
          <div className="metric-box">
            <div className="metric-label">Branch / Commit</div>
            <div className="metric-val mono">{gh.branch} · {gh.commit}</div>
          </div>
          <div className="metric-box">
            <div className="metric-label">CodeRabbit Review</div>
            <div className={`metric-val ${gh.coderabbit_configured ? "pos" : "amber"}`}>
              {gh.coderabbit_configured ? ".coderabbit.yaml ACTIVE" : "MISSING"}
            </div>
          </div>
          <div className="metric-box">
            <div className="metric-label">GitHub Actions CI</div>
            <div className={`metric-val ${gh.github_actions_ci ? "pos" : "amber"}`}>
              {gh.github_actions_ci ? "ci.yml CONFIGURED" : "MISSING"}
            </div>
          </div>
          <div className="metric-box">
            <div className="metric-label">Remote Origin</div>
            <div style={{ fontSize: 11, color: "var(--cyan)", wordBreak: "break-all" }}>{gh.remote || "Not linked"}</div>
          </div>
        </div>
      </div>

      {/* Active Connectors Grid */}
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Plug size={15} className="cyan" /> Active Plugins, Pipelines & Connectors
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: 8 }}>
          {(connectorsData.connectors || []).map((c) => {
            const good = ["CONNECTED", "CONFIGURED", "READY", "PAPER_LIVE"].includes(c.status);
            return (
              <div key={c.id} style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong style={{ fontSize: 12 }}>{c.name}</strong>
                  <span className={`badge ${good ? "badge-green" : "badge-amber"}`} style={{ fontSize: 9 }}>
                    {c.status}
                  </span>
                </div>
                <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 4 }}>{c.detail}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Settings + TradingView Webhook Simulator */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <form className="card" onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="card-title"><Save size={14} className="cyan" /> Configure External Connectors</div>
          <div>
            <div className="metric-label">Optional Google Gemini API Key (Grounded RAG Mode)</div>
            <input
              type="password"
              className="input-field mono"
              placeholder={connectorsData.settings?.has_gemini_key ? "•••••••• (Key saved — enter to replace)" : "AIza... (optional)"}
              value={geminiKey}
              onChange={(e) => setGeminiKey(e.target.value)}
            />
          </div>
          <div>
            <div className="metric-label">Discord / Slack / Custom Alert Webhook URL</div>
            <input
              className="input-field mono"
              placeholder="https://discord.com/api/webhooks/..."
              value={alertUrl}
              onChange={(e) => setAlertUrl(e.target.value)}
            />
          </div>
          <div>
            <div className="metric-label">TradingView Webhook Secret</div>
            <input
              className="input-field mono"
              value={tvSecret}
              onChange={(e) => setTvSecret(e.target.value)}
            />
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="submit" className="btn btn-primary">Save Settings</button>
            <button type="button" className="btn" onClick={onTestAlert}>
              <Send size={12} /> Test Alert Webhook
            </button>
          </div>
          {statusMsg && <div style={{ fontSize: 11, color: "var(--cyan)" }}>{statusMsg}</div>}
        </form>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <div className="card-title"><Webhook size={14} className="cyan" /> TradingView Webhook Receiver</div>
            <button
              className="btn btn-primary btn-sm"
              onClick={() =>
                onSimulateWebhook({
                  symbol: "RELIANCE.NS",
                  action: "BUY",
                  qty: 2,
                  secret: tvSecret,
                  auto_execute_paper: false,
                  strategy: "TV PineScript S/R Breakout",
                })
              }
            >
              Simulate Live Alert
            </button>
          </div>
          <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            Endpoint: <code className="mono" style={{ color: "var(--cyan)" }}>POST /api/webhook/tradingview</code>
          </div>
          <div style={{ maxHeight: 170, overflowY: "auto" }}>
            {(connectorsData.recent_webhooks || []).length === 0 ? (
              <div style={{ color: "var(--text-muted)", fontSize: 11, padding: 10 }}>
                No webhook alerts received yet. Click "Simulate Live Alert" to test.
              </div>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Action</th>
                    <th>Live Price</th>
                    <th>Received</th>
                  </tr>
                </thead>
                <tbody>
                  {connectorsData.recent_webhooks.map((w) => (
                    <tr key={w.id}>
                      <td style={{ fontWeight: 700 }}>{w.symbol}</td>
                      <td>
                        <span className={`badge ${w.action === "BUY" ? "badge-green" : "badge-red"}`}>{w.action}</span>
                      </td>
                      <td className="mono">{w.price ?? "—"}</td>
                      <td style={{ fontSize: 10, color: "var(--text-muted)" }}>{w.received_at}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

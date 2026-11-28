import React, { useEffect, useState } from "react";
import { Plug, GitBranch, Webhook, Send, Save, Coins } from "lucide-react";

export default function ConnectorsHub({ connectorsData, onSaveSettings, onTestAlert, onSimulateWebhook, onSelectStock, onRefresh }) {
  const [geminiKey, setGeminiKey] = useState("");
  const [openaiKey, setOpenaiKey] = useState("");
  const [openaiBase, setOpenaiBase] = useState("https://api.openai.com/v1");
  const [alertUrl, setAlertUrl] = useState("");
  const [tgToken, setTgToken] = useState("");
  const [tgChat, setTgChat] = useState("");
  const [tvSecret, setTvSecret] = useState("jarvis-live-secret");
  const [kiteKey, setKiteKey] = useState("");
  const [dhanId, setDhanId] = useState("");
  const [alpacaKey, setAlpacaKey] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  useEffect(() => {
    if (connectorsData?.settings) {
      const s = connectorsData.settings;
      setAlertUrl(s.alert_webhook_url || "");
      setOpenaiBase(s.openai_base_url || "https://api.openai.com/v1");
      setTgChat(s.telegram_chat_id || "");
      setTvSecret(s.tradingview_secret || "jarvis-live-secret");
      setDhanId(s.dhan_client_id || "");
    }
  }, [connectorsData]);

  if (!connectorsData) return null;
  const gh = connectorsData.github_coderabbit || {};
  const cryptoLive = connectorsData.crypto_live || [];

  const handleSave = async (e) => {
    e.preventDefault();
    setStatusMsg("Saving...");
    try {
      await onSaveSettings({
        ...(geminiKey ? { gemini_api_key: geminiKey } : {}),
        ...(openaiKey ? { openai_api_key: openaiKey } : {}),
        openai_base_url: openaiBase,
        alert_webhook_url: alertUrl,
        ...(tgToken ? { telegram_bot_token: tgToken } : {}),
        telegram_chat_id: tgChat,
        tradingview_secret: tvSecret,
        ...(kiteKey ? { kite_api_key: kiteKey } : {}),
        dhan_client_id: dhanId,
        ...(alpacaKey ? { alpaca_key_id: alpacaKey } : {}),
      });
      setGeminiKey("");
      setOpenaiKey("");
      setTgToken("");
      setKiteKey("");
      setAlpacaKey("");
      setStatusMsg("All connector credentials saved securely in local SQLite.");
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

      {/* Live CoinGecko Crypto Feed Strip */}
      {cryptoLive.length > 0 && (
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Coins size={15} className="cyan" /> CoinGecko Live Crypto Feed (USD & INR)
            </div>
          </div>
          <div className="metrics-grid">
            {cryptoLive.map((c) => {
              const isPos = c.change_24h >= 0;
              return (
                <div
                  key={c.id}
                  className="metric-box"
                  style={{ cursor: "pointer" }}
                  onClick={() => onSelectStock?.(c.symbol)}
                  title={`Open ${c.symbol} live chart`}
                >
                  <div className="metric-label">{c.name} ({c.symbol})</div>
                  <div className="metric-val mono">${c.usd.toLocaleString("en-US")} · ₹{c.inr.toLocaleString("en-IN")}</div>
                  <div className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                    24h: {isPos ? "+" : ""}{c.change_24h.toFixed(2)}%
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* 12 Active Connectors Grid */}
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Plug size={15} className="cyan" /> Active Plugins, AI Providers, Brokers & Webhooks ({(connectorsData.connectors || []).length})
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(250px, 1fr))", gap: 8 }}>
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
                <div style={{ fontSize: 10, color: "var(--cyan)", marginTop: 2 }}>{c.category}</div>
                <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 3 }}>{c.detail}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Configuration Forms + TradingView Webhook Receiver */}
      <div style={{ display: "grid", gridTemplateColumns: "1.1fr 1fr", gap: 12 }}>
        <form className="card" onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 9 }}>
          <div className="card-title"><Save size={14} className="cyan" /> Configure LLM, Alert & Broker Connectors</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <div>
              <div className="metric-label">Google Gemini API Key</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_gemini_key ? "•••• Saved" : "AIza... (optional)"}
                value={geminiKey}
                onChange={(e) => setGeminiKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">OpenAI / Groq / OpenRouter Key</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_openai_key ? "•••• Saved" : "sk-... (optional)"}
                value={openaiKey}
                onChange={(e) => setOpenaiKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">OpenAI-Compatible Base URL</div>
              <input
                className="input-field mono"
                value={openaiBase}
                onChange={(e) => setOpenaiBase(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Discord / Slack Webhook URL</div>
              <input
                className="input-field mono"
                placeholder="https://discord.com/api/webhooks/..."
                value={alertUrl}
                onChange={(e) => setAlertUrl(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Telegram Bot Token</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_telegram_token ? "•••• Saved" : "123456:ABC..."}
                value={tgToken}
                onChange={(e) => setTgToken(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Telegram Chat ID</div>
              <input
                className="input-field mono"
                placeholder="-100... or user id"
                value={tgChat}
                onChange={(e) => setTgChat(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Zerodha Kite API Key</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_kite_key ? "•••• Saved" : "Optional"}
                value={kiteKey}
                onChange={(e) => setKiteKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">DhanHQ Client ID</div>
              <input
                className="input-field mono"
                placeholder="Optional"
                value={dhanId}
                onChange={(e) => setDhanId(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Alpaca Key ID (US)</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_alpaca_key ? "•••• Saved" : "Optional"}
                value={alpacaKey}
                onChange={(e) => setAlpacaKey(e.target.value)}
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
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
            <button type="submit" className="btn btn-primary">Save All Connectors</button>
            <button type="button" className="btn" onClick={onTestAlert}>
              <Send size={12} /> Test Alert Dispatch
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
          <div style={{ maxHeight: 240, overflowY: "auto" }}>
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

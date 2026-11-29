import React, { useEffect, useState } from "react";
import { Plug, GitBranch, Webhook, Send, Save, Coins, Globe, TrendingUp, Zap, ExternalLink } from "lucide-react";
import SymbolLogo from "./SymbolLogo";

const CONNECTOR_DOMAINS = {
  yahoo_nse: "finance.yahoo.com",
  screener: "screener.in",
  coingecko: "coingecko.com",
  fear_greed: "alternative.me",
  open_er_fx: "open.er-api.com",
  coderabbit: "coderabbit.ai",
  gemini: "ai.google.dev",
  openai: "openai.com",
  ollama: "ollama.com",
  finnhub: "finnhub.io",
  alpha_vantage: "alphavantage.co",
  news_fred_hf: "huggingface.co",
  telegram: "telegram.org",
  webhook: "discord.com",
  tradingview: "tradingview.com",
  zerodha: "kite.zerodha.com",
  dhan: "dhan.co",
  alpaca: "alpaca.markets",
  delta_exchange: "delta.exchange",
};

// Delta Exchange India â€” coin color scheme
const DELTA_COIN_COLORS = {
  BTC: { bg: "#f7931a22", border: "#f7931a66", text: "#f7931a" },
  ETH: { bg: "#627eea22", border: "#627eea66", text: "#627eea" },
  SOL: { bg: "#9945ff22", border: "#9945ff66", text: "#9945ff" },
};

export default function ConnectorsHub({ connectorsData, onSaveSettings, onTestAlert, onSimulateWebhook, onSelectStock, onRefresh }) {
  const [geminiKey, setGeminiKey] = useState("");
  const [openaiKey, setOpenaiKey] = useState("");
  const [openaiBase, setOpenaiBase] = useState("https://api.openai.com/v1");
  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [ollamaModel, setOllamaModel] = useState("llama3.2:3b");
  const [finnhubKey, setFinnhubKey] = useState("");
  const [alphaKey, setAlphaKey] = useState("");
  const [newsKey, setNewsKey] = useState("");
  const [fredKey, setFredKey] = useState("");
  const [hfToken, setHfToken] = useState("");
  const [alertUrl, setAlertUrl] = useState("");
  const [tgToken, setTgToken] = useState("");
  const [tgChat, setTgChat] = useState("");
  const [tvSecret, setTvSecret] = useState("jarvis-live-secret");
  const [kiteKey, setKiteKey] = useState("");
  const [dhanId, setDhanId] = useState("");
  const [alpacaKey, setAlpacaKey] = useState("");
  const [deltaKey, setDeltaKey] = useState("");
  const [deltaSecret, setDeltaSecret] = useState("");
  const [deltaLive, setDeltaLive] = useState([]);
  const [statusMsg, setStatusMsg] = useState("");

  useEffect(() => {
    if (connectorsData?.settings) {
      const s = connectorsData.settings;
      setAlertUrl(s.alert_webhook_url || "");
      setOpenaiBase(s.openai_base_url || "https://api.openai.com/v1");
      setOllamaUrl(s.ollama_url || "http://127.0.0.1:11434");
      setOllamaModel(s.ollama_model || "llama3.2:3b");
      setTgChat(s.telegram_chat_id || "");
      setTvSecret(s.tradingview_secret || "jarvis-live-secret");
      setDhanId(s.dhan_client_id || "");
    }
    // Load Delta live instruments from JARVIS backend
    if (connectorsData?.delta_live) {
      setDeltaLive(connectorsData.delta_live);
    } else {
      fetch("/api/delta/live")
        .then((r) => r.json())
        .then((d) => d.instruments && setDeltaLive(d.instruments))
        .catch(() => {});
    }
  }, [connectorsData]);

  if (!connectorsData) return null;
  const gh = connectorsData.github_coderabbit || {};
  const cryptoLive = connectorsData.crypto_live || [];
  const fearGreed = connectorsData.fear_greed;
  const forexLive = connectorsData.forex_live || {};

  const handleSave = async (e) => {
    e.preventDefault();
    setStatusMsg("Saving...");
    try {
      await onSaveSettings({
        ...(geminiKey ? { gemini_api_key: geminiKey } : {}),
        ...(openaiKey ? { openai_api_key: openaiKey } : {}),
        openai_base_url: openaiBase,
        ollama_url: ollamaUrl,
        ollama_model: ollamaModel,
        ...(finnhubKey ? { finnhub_api_key: finnhubKey } : {}),
        ...(alphaKey ? { alpha_vantage_api_key: alphaKey } : {}),
        ...(newsKey ? { news_api_key: newsKey } : {}),
        ...(fredKey ? { fred_api_key: fredKey } : {}),
        ...(hfToken ? { huggingface_api_token: hfToken } : {}),
        alert_webhook_url: alertUrl,
        ...(tgToken ? { telegram_bot_token: tgToken } : {}),
        telegram_chat_id: tgChat,
        tradingview_secret: tvSecret,
        ...(kiteKey ? { kite_api_key: kiteKey } : {}),
        dhan_client_id: dhanId,
        ...(alpacaKey ? { alpaca_key_id: alpacaKey } : {}),
        ...(deltaKey ? { delta_api_key: deltaKey } : {}),
        ...(deltaSecret ? { delta_api_secret: deltaSecret } : {}),
      });
      setGeminiKey("");
      setOpenaiKey("");
      setFinnhubKey("");
      setAlphaKey("");
      setNewsKey("");
      setFredKey("");
      setHfToken("");
      setTgToken("");
      setKiteKey("");
      setAlpacaKey("");
      setDeltaKey("");
      setDeltaSecret("");
      setStatusMsg("All MarketMind & JARVIS connector credentials saved securely in local SQLite.");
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
            <div className="metric-val mono">{gh.branch} Â· {gh.commit}</div>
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
                  <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
                    <SymbolLogo symbol={c.symbol} name={c.name} size={18} radius={5} />
                    <div className="metric-label" style={{ marginBottom: 0 }}>{c.name} ({c.symbol})</div>
                  </div>
                  <div className="metric-val mono">${c.usd.toLocaleString("en-US")} Â· â‚¹{c.inr.toLocaleString("en-IN")}</div>
                  <div className={`mono ${isPos ? "pos" : "neg"}`} style={{ fontSize: 11, fontWeight: 700 }}>
                    24h: {isPos ? "+" : ""}{c.change_24h.toFixed(2)}%
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Global Macro Online APIs: Fear & Greed + Open ER Live Forex */}
      {(fearGreed || forexLive?.INR) && (
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Globe size={15} className="cyan" /> Zero-Key Online APIs: Alternative.me Fear & Greed + Open ER-API Forex
            </div>
          </div>
          <div className="metrics-grid">
            {fearGreed && (
              <div className="metric-box">
                <div className="metric-label">Global Market Sentiment</div>
                <div className={`metric-val mono ${fearGreed.value >= 50 ? "pos" : "neg"}`}>
                  {fearGreed.value}/100 Â· {fearGreed.classification}
                </div>
              </div>
            )}
            {forexLive?.INR && (
              <div className="metric-box">
                <div className="metric-label">USD / INR (Spot)</div>
                <div className="metric-val mono">â‚¹{Number(forexLive.INR).toFixed(3)}</div>
              </div>
            )}
            {forexLive?.EUR && (
              <div className="metric-box">
                <div className="metric-label">USD / EUR</div>
                <div className="metric-val mono">â‚¬{Number(forexLive.EUR).toFixed(4)}</div>
              </div>
            )}
            {forexLive?.JPY && (
              <div className="metric-box">
                <div className="metric-label">USD / JPY</div>
                <div className="metric-val mono">Â¥{Number(forexLive.JPY).toFixed(2)}</div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Delta Exchange India — Live Perpetuals & Futures Strip */}
      <div className="card" style={{ borderColor: "rgba(247,147,26,0.3)", background: "linear-gradient(135deg,rgba(247,147,26,0.04) 0%,var(--bg-card) 100%)" }}>
        <div className="card-header">
          <div className="card-title" style={{ color: "#f7931a" }}>
            <Zap size={15} style={{ color: "#f7931a" }} />
            Delta Exchange India — Live Crypto Futures &amp; Perpetuals
            <span className="badge badge-green" style={{ marginLeft: 8, fontSize: 9 }}>PUBLIC FEED</span>
          </div>
          <a href="https://www.delta.exchange/copilot" target="_blank" rel="noopener noreferrer" className="btn btn-sm" style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 11 }}>
            <ExternalLink size={11} /> Delta Copilot
          </a>
        </div>
        {deltaLive.length === 0 ? (
          <div style={{ color: "var(--text-muted)", fontSize: 11, padding: "8px 0" }}>Fetching live Delta Exchange feed…</div>
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 8 }}>
            {deltaLive.map((inst) => {
              const isPos = inst.change_pct >= 0;
              const coinColors = DELTA_COIN_COLORS[inst.coin] || { bg: "#ffffff11", border: "#ffffff33", text: "#ccc" };
              return (
                <div key={inst.symbol} style={{ background: coinColors.bg, border: `1px solid ${coinColors.border}`, borderRadius: 8, padding: "10px 12px" }}
                  title={`Mark: ${inst.mark_price?.toLocaleString("en-US")} · OI: ${inst.open_interest?.toLocaleString("en-US")}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <SymbolLogo domain="delta.exchange" name={inst.coin} size={18} radius={5} />
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 12, color: coinColors.text }}>{inst.coin}</div>
                        <div style={{ fontSize: 9, color: "var(--text-muted)", marginTop: 1 }}>{inst.kind}</div>
                      </div>
                    </div>
                    <span className={`badge ${isPos ? "badge-green" : "badge-red"}`} style={{ fontSize: 9 }}>{isPos ? "▲" : "▼"} {Math.abs(inst.change_pct).toFixed(2)}%</span>
                  </div>
                  <div className="metric-val mono" style={{ fontSize: 15, fontWeight: 800, color: coinColors.text }}>
                    ${inst.price_usd?.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}
                  </div>
                  {inst.mark_price > 0 && inst.mark_price !== inst.price_usd && (
                    <div style={{ fontSize: 10, color: "var(--text-secondary)", marginTop: 2 }}>Mark ${inst.mark_price?.toLocaleString("en-US")}</div>
                  )}
                  {inst.funding_rate != null && (
                    <div style={{ fontSize: 10, color: inst.funding_rate >= 0 ? "var(--pos)" : "var(--neg)", marginTop: 1 }}>
                      Funding {inst.funding_rate >= 0 ? "+" : ""}{(inst.funding_rate * 100).toFixed(4)}%
                    </div>
                  )}
                  {inst.volume_usd > 0 && (
                    <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 1 }}>Vol ${(inst.volume_usd / 1_000_000).toFixed(2)}M</div>
                  )}
                </div>
              );
            })}
          </div>
        )}
        <div style={{ marginTop: 10, padding: "8px 10px", background: "rgba(247,147,26,0.08)", border: "1px solid rgba(247,147,26,0.3)", borderRadius: 6, fontSize: 11, color: "#f7931a", display: "flex", alignItems: "center", gap: 8 }}>
          <TrendingUp size={13} />
          <span><strong>Algo Trading on Delta Exchange:</strong> Add your Delta API Key &amp; Secret below to enable wallet balance &amp; algo tracking. Get keys at{" "}
            <a href="https://www.delta.exchange/app/account/keys" target="_blank" rel="noopener noreferrer" style={{ color: "#f7931a" }}>delta.exchange/app/account/keys</a>
          </span>
        </div>
      </div>
      {/* 19 Active Connectors Grid */}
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
                  <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                    <SymbolLogo
                      domain={CONNECTOR_DOMAINS[c.id] || ""}
                      localSrc={c.id === "rag_pipeline" ? "/images/jarvis-emblem.jpg" : ""}
                      name={c.name}
                      size={20}
                      radius={5}
                    />
                    <strong style={{ fontSize: 12 }}>{c.name}</strong>
                  </div>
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
                placeholder={connectorsData.settings?.has_gemini_key ? "â€¢â€¢â€¢â€¢ Saved" : "AIza... (optional)"}
                value={geminiKey}
                onChange={(e) => setGeminiKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">OpenAI / Groq / OpenRouter Key</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_openai_key ? "â€¢â€¢â€¢â€¢ Saved" : "sk-... (optional)"}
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
                placeholder={connectorsData.settings?.has_telegram_token ? "â€¢â€¢â€¢â€¢ Saved" : "123456:ABC..."}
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
                placeholder={connectorsData.settings?.has_kite_key ? "â€¢â€¢â€¢â€¢ Saved" : "Optional"}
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
                placeholder={connectorsData.settings?.has_alpaca_key ? "â€¢â€¢â€¢â€¢ Saved" : "Optional"}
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
            <div>
              <div className="metric-label" style={{ color: "#f7931a" }}>🟠 Delta Exchange API Key</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_delta_key ? "•••• Saved" : "Delta API Key (for algo trading)"}
                value={deltaKey}
                onChange={(e) => setDeltaKey(e.target.value)}
                style={{ borderColor: deltaKey ? "#f7931a66" : "" }}
              />
            </div>
            <div>
              <div className="metric-label" style={{ color: "#f7931a" }}>🟠 Delta Exchange API Secret</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_delta_key ? "•••• Saved" : "Delta API Secret"}
                value={deltaSecret}
                onChange={(e) => setDeltaSecret(e.target.value)}
                style={{ borderColor: deltaSecret ? "#f7931a66" : "" }}
              />
            </div>
            <div>
              <div className="metric-label">Finnhub API Key (US Quotes/News)</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_finnhub_key ? "â€¢â€¢â€¢â€¢ Saved" : "MarketMind Finnhub key"}
                value={finnhubKey}
                onChange={(e) => setFinnhubKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Alpha Vantage API Key</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_alpha_vantage_key ? "â€¢â€¢â€¢â€¢ Saved" : "Optional AV key"}
                value={alphaKey}
                onChange={(e) => setAlphaKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">NewsAPI Key (Global Headlines)</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_news_api_key ? "â€¢â€¢â€¢â€¢ Saved" : "Optional NewsAPI key"}
                value={newsKey}
                onChange={(e) => setNewsKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">FRED API Key (Fed Rates & CPI)</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_fred_key ? "â€¢â€¢â€¢â€¢ Saved" : "Optional FRED key"}
                value={fredKey}
                onChange={(e) => setFredKey(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">HuggingFace FinBERT Token</div>
              <input
                type="password"
                className="input-field mono"
                placeholder={connectorsData.settings?.has_hf_token ? "â€¢â€¢â€¢â€¢ Saved" : "hf_... (FinBERT)"}
                value={hfToken}
                onChange={(e) => setHfToken(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Local Ollama URL & Model</div>
              <div style={{ display: "flex", gap: 4 }}>
                <input
                  className="input-field mono"
                  value={ollamaUrl}
                  onChange={(e) => setOllamaUrl(e.target.value)}
                  placeholder="http://127.0.0.1:11434"
                />
                <input
                  className="input-field mono"
                  value={ollamaModel}
                  onChange={(e) => setOllamaModel(e.target.value)}
                  placeholder="llama3.2:3b"
                  style={{ maxWidth: 110 }}
                />
              </div>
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
                      <td className="mono">{w.price ?? "â€”"}</td>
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


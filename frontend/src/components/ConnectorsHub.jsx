import React, { useEffect, useState } from "react";
import { Plug, GitBranch, Webhook, Send, Save, Coins, Globe, TrendingUp, Zap, ExternalLink } from "lucide-react";
import SymbolLogo from "./SymbolLogo";
import NseBseMcpPanel from "./NseBseMcpPanel";
import { apiJson } from "../hooks/useApi";

const CONNECTOR_DOMAINS = {
  nse_bse_mcp: "nseindia.com",
  yahoo_live_feed: "finance.yahoo.com",
  screener_in: "screener.in",
  coingecko_crypto: "coingecko.com",
  coingecko_global: "coingecko.com",
  fear_greed_online: "alternative.me",
  open_er_forex: "open.er-api.com",
  us_treasury: "treasury.gov",
  frankfurter_ecb: "",
  coderabbit: "coderabbit.ai",
  gemini_llm: "ai.google.dev",
  openai_llm: "openai.com",
  ollama_local: "ollama.com",
  anthropic_claude: "anthropic.com",
  groq_lpu: "groq.com",
  finnhub_api: "finnhub.io",
  alpha_vantage_api: "alphavantage.co",
  newsapi_fred: "huggingface.co",
  polygon_io: "polygon.io",
  twelvedata_api: "twelvedata.com",
  telegram_bot: "telegram.org",
  alert_dispatcher: "discord.com",
  tradingview_webhook: "tradingview.com",
  kite_bridge: "kite.zerodha.com",
  dhan_bridge: "dhan.co",
  alpaca_bridge: "alpaca.markets",
  delta_exchange: "delta.exchange",
  angel_one: "",
  upstox_api: "upstox.com",
  fyers_api: "fyers.in",
};

// Delta Exchange India — coin color scheme
const DELTA_COIN_COLORS = {
  BTC: { bg: "#f7931a22", border: "#f7931a66", text: "#f7931a" },
  ETH: { bg: "#627eea22", border: "#627eea66", text: "#627eea" },
  SOL: { bg: "#9945ff22", border: "#9945ff66", text: "#9945ff" },
  XRP: { bg: "#06b6d422", border: "#06b6d466", text: "#22d3ee" },
};

export default function ConnectorsHub({ connectorsData, onSaveSettings, onTestAlert, onSimulateWebhook, onSelectStock, onRefresh }) {
  const [adminToken, setAdminToken] = useState(() =>
    typeof sessionStorage !== "undefined" ? sessionStorage.getItem("jarvis_admin_token") || "" : ""
  );
  const [openaiBase, setOpenaiBase] = useState("https://api.openai.com/v1");
  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [ollamaModel, setOllamaModel] = useState("llama3.2:3b");
  const [alertUrl, setAlertUrl] = useState("");
  const [tgChat, setTgChat] = useState("");
  const [dhanId, setDhanId] = useState("");
  const [fyersId, setFyersId] = useState("");
  const [brokerMode, setBrokerMode] = useState("PAPER_LIVE");
  const [tvSecretInput, setTvSecretInput] = useState("");
  const [deltaLive, setDeltaLive] = useState([]);
  const [statusMsg, setStatusMsg] = useState("");

  useEffect(() => {
    if (connectorsData?.settings) {
      const s = connectorsData.settings;
      setOpenaiBase(s.openai_base_url || "https://api.openai.com/v1");
      setOllamaUrl(s.ollama_url || "http://127.0.0.1:11434");
      setOllamaModel(s.ollama_model || "llama3.2:3b");
      setTgChat(s.telegram_chat_id || "");
      setDhanId(s.dhan_client_id || "");
      setFyersId(s.fyers_app_id || "");
      setBrokerMode(s.broker_mode || "PAPER_LIVE");
    }
    // Load Delta live instruments from JARVIS backend
    if (connectorsData?.delta_live) {
      setDeltaLive(connectorsData.delta_live);
    } else {
      apiJson("/api/delta/live")
        .then((d) => d.instruments && setDeltaLive(d.instruments))
        .catch(() => {});
    }
  }, [connectorsData]);

  if (!connectorsData) return null;
  const gh = connectorsData.github_coderabbit || {};
  const cryptoLive = connectorsData.crypto_live || [];
  const fearGreed = connectorsData.fear_greed;
  const forexLive = connectorsData.forex_live || {};
  const cryptoGlobal = connectorsData.crypto_global || {};
  const treasuryRates = connectorsData.treasury_rates || [];
  const ecbFx = connectorsData.ecb_fx || {};

  const handleSave = async (e) => {
    e.preventDefault();
    setStatusMsg("Saving non-secret connector configuration...");
    try {
      await onSaveSettings({
        openai_base_url: openaiBase,
        ollama_url: ollamaUrl,
        ollama_model: ollamaModel,
        ...(alertUrl ? { alert_webhook_url: alertUrl } : {}),
        telegram_chat_id: tgChat,
        dhan_client_id: dhanId,
        fyers_app_id: fyersId,
        broker_mode: brokerMode,
      });
      setAlertUrl("");
      setStatusMsg("Non-secret configuration updated. API keys & broker secrets are read strictly from server environment variables.");
    } catch (err) {
      setStatusMsg(`Error: ${err.message}`);
    }
  };

  const handleAdminTokenChange = (val) => {
    setAdminToken(val);
    if (typeof sessionStorage !== "undefined") {
      if (val.trim()) sessionStorage.setItem("jarvis_admin_token", val.trim());
      else sessionStorage.removeItem("jarvis_admin_token");
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {/* Built-in NSE & BSE MCP Server & Interactive Tool Runner */}
      <NseBseMcpPanel initialStatus={connectorsData.nse_bse_mcp} />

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
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
              <SymbolLogo domain="github.com" name="GitHub" size={16} radius={4} />
              <div className="metric-label" style={{ marginBottom: 0 }}>Branch / Commit</div>
            </div>
            <div className="metric-val mono">{gh.branch} · {gh.commit}</div>
          </div>
          <div className="metric-box">
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
              <SymbolLogo domain="coderabbit.ai" name="CodeRabbit" size={16} radius={4} />
              <div className="metric-label" style={{ marginBottom: 0 }}>CodeRabbit Review</div>
            </div>
            <div className={`metric-val ${gh.coderabbit_configured ? "pos" : "amber"}`}>
              {gh.coderabbit_configured ? ".coderabbit.yaml ACTIVE" : "MISSING"}
            </div>
          </div>
          <div className="metric-box">
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
              <SymbolLogo domain="github.com" name="Actions" size={16} radius={4} />
              <div className="metric-label" style={{ marginBottom: 0 }}>GitHub Actions CI</div>
            </div>
            <div className={`metric-val ${gh.github_actions_ci ? "pos" : "amber"}`}>
              {gh.github_actions_ci ? (gh.deploy_env === "vercel" ? "VERCEL GIT AUTO-DEPLOY" : "ci.yml CONFIGURED") : "MISSING"}
            </div>
          </div>
          <div className="metric-box">
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
              <SymbolLogo localSrc="/images/jarvis-emblem.webp" name="JARVIS" size={16} radius={4} />
              <div className="metric-label" style={{ marginBottom: 0 }}>Remote Origin</div>
            </div>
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

      {/* Global Macro Online APIs: Fear & Greed + Open ER Live Forex */}
      {(fearGreed || forexLive?.INR) && (
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Globe size={15} className="cyan" /> Zero-Key Online APIs: Alternative.me Fear & Greed + Open ER-API Forex
            </div>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(175px, 1fr))", gap: 8 }}>
            {fearGreed && (
              <div className="metric-box" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 6 }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <SymbolLogo domain="alternative.me" name="FearGreed" size={16} radius={4} />
                    <div className="metric-label" style={{ marginBottom: 0 }}>Fear &amp; Greed</div>
                  </div>
                  <span className={`badge ${fearGreed.value >= 50 ? "badge-green" : "badge-red"}`} style={{ fontSize: 9 }}>
                    {fearGreed.classification}
                  </span>
                </div>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <div className={`metric-val mono ${fearGreed.value >= 50 ? "pos" : "neg"}`} style={{ fontSize: 17 }}>
                    {fearGreed.value}<span style={{ fontSize: 11, color: "var(--text-muted)" }}>/100</span>
                  </div>
                  <svg width="74" height="38" viewBox="0 0 80 44" style={{ flexShrink: 0 }}>
                    <path d="M 8 38 A 32 32 0 0 1 72 38" fill="none" stroke="rgba(148,163,184,0.18)" strokeWidth="7" strokeLinecap="round" />
                    <path
                      d="M 8 38 A 32 32 0 0 1 72 38"
                      fill="none"
                      stroke={fearGreed.value >= 60 ? "#10b981" : fearGreed.value >= 40 ? "#f59e0b" : "#ef4444"}
                      strokeWidth="7"
                      strokeLinecap="round"
                      strokeDasharray={`${Math.round((fearGreed.value / 100) * 100.5)} 101`}
                    />
                  </svg>
                </div>
              </div>
            )}
            {forexLive?.INR && (
              <div className="metric-box">
                <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4 }}>
                  <SymbolLogo symbol="USDINR=X" name="USD/INR" size={18} radius={4} />
                  <div className="metric-label" style={{ marginBottom: 0 }}>USD / INR (Spot)</div>
                </div>
                <div className="metric-val mono">₹{Number(forexLive.INR).toFixed(3)}</div>
                <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 2 }}>
                  EUR €{Number(forexLive.EUR || 0).toFixed(4)} · JPY ¥{Number(forexLive.JPY || 0).toFixed(1)}
                </div>
              </div>
            )}
            {cryptoGlobal?.total_mcap_usd > 0 && (
              <div className="metric-box">
                <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4 }}>
                  <SymbolLogo domain="coingecko.com" name="CoinGecko" size={18} radius={4} />
                  <div className="metric-label" style={{ marginBottom: 0 }}>Crypto Dominance</div>
                </div>
                <div className="metric-val mono">
                  ${(cryptoGlobal.total_mcap_usd / 1e12).toFixed(2)}T{" "}
                  <span className={cryptoGlobal.mcap_change_24h >= 0 ? "pos" : "neg"} style={{ fontSize: 11 }}>
                    ({cryptoGlobal.mcap_change_24h >= 0 ? "+" : ""}{cryptoGlobal.mcap_change_24h}%)
                  </span>
                </div>
                <div style={{ display: "flex", height: 6, borderRadius: 99, overflow: "hidden", marginTop: 6, background: "rgba(148,163,184,0.18)" }}>
                  <div style={{ width: `${cryptoGlobal.btc_dominance}%`, background: "#f7931a" }} title={`BTC ${cryptoGlobal.btc_dominance}%`} />
                  <div style={{ width: `${cryptoGlobal.eth_dominance}%`, background: "#627eea" }} title={`ETH ${cryptoGlobal.eth_dominance}%`} />
                </div>
                <div style={{ fontSize: 9.5, color: "var(--text-muted)", marginTop: 3 }}>
                  BTC {cryptoGlobal.btc_dominance}% · ETH {cryptoGlobal.eth_dominance}%
                </div>
              </div>
            )}
            {treasuryRates.length > 0 && (
              <div className="metric-box">
                <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4 }}>
                  <SymbolLogo domain="treasury.gov" name="US Treasury" size={18} radius={4} />
                  <div className="metric-label" style={{ marginBottom: 0 }}>US Treasury Yields</div>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 2 }}>
                  {treasuryRates.slice(0, 3).map((tr) => (
                    <div key={tr.security} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 10 }}>
                      <span style={{ width: 50, color: "var(--text-secondary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {tr.security.replace("Treasury ", "")}
                      </span>
                      <div style={{ flex: 1, height: 6, background: "rgba(148,163,184,0.15)", borderRadius: 99, overflow: "hidden" }}>
                        <div style={{ width: `${Math.min(100, (tr.rate / 6) * 100)}%`, height: "100%", background: "linear-gradient(90deg, #06b6d4, #3b82f6)" }} />
                      </div>
                      <span className="mono cyan" style={{ fontWeight: 700 }}>{tr.rate}%</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {ecbFx?.rates?.GBP && (
              <div className="metric-box">
                <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4 }}>
                  <SymbolLogo domain="" name="ECB" size={18} radius={4} />
                  <div className="metric-label" style={{ marginBottom: 0 }}>ECB Reference FX</div>
                </div>
                <div className="metric-val mono">£{Number(ecbFx.rates.GBP).toFixed(4)}</div>
                <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 2 }}>
                  INR ₹{ecbFx.rates.INR} · {ecbFx.date}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Delta Exchange India — Live Perpetuals & Futures Strip */}
      <div className="card" style={{ borderColor: "rgba(247,147,26,0.3)", background: "linear-gradient(135deg,rgba(247,147,26,0.04) 0%,var(--bg-panel) 100%)" }}>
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
                    <div style={{ fontSize: 10, color: inst.funding_rate >= 0 ? "var(--green)" : "var(--red)", marginTop: 1 }}>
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
                      localSrc={
                        c.id === "rag_verifier"
                          ? "/images/jarvis-emblem.webp"
                          : c.id === "nse_bse_mcp"
                          ? "/logos/nsei.svg"
                          : ""
                      }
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
      <div className="two-col-responsive">
        <form className="card" onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="card-title"><Save size={14} className="cyan" /> Non-Secret Connector Config &amp; Admin Session</div>
          <div style={{ fontSize: 11, color: "var(--text-secondary)", background: "rgba(6,182,212,0.06)", border: "1px solid rgba(6,182,212,0.22)", borderRadius: 6, padding: "7px 10px" }}>
            All API keys, broker secrets, Telegram tokens, and TradingView secrets are <strong>env-only</strong> (configured on the host / Vercel Environment Variables) and never stored in SQLite.
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {[
              ["ADMIN_TOKEN", connectorsData.settings?.has_admin_token],
              ["TRADINGVIEW_SECRET", connectorsData.settings?.has_tradingview_secret],
              ["GEMINI_API_KEY", connectorsData.settings?.has_gemini_key],
              ["OPENAI_API_KEY", connectorsData.settings?.has_openai_key],
              ["ANTHROPIC_API_KEY", connectorsData.settings?.has_anthropic_key],
              ["GROQ_API_KEY", connectorsData.settings?.has_groq_key],
              ["HUGGINGFACE_API_TOKEN", connectorsData.settings?.has_hf_token],
              ["TELEGRAM_BOT_TOKEN", connectorsData.settings?.has_telegram_token],
              ["ALERT_WEBHOOK", connectorsData.settings?.has_alert_webhook],
              ["DELTA_API_KEY", connectorsData.settings?.has_delta_key],
              ["ZERODHA_API_KEY", connectorsData.settings?.has_kite_key],
              ["ALPACA_API_KEY", connectorsData.settings?.has_alpaca_key],
              ["NSE_BSE_MCP_URL", connectorsData.settings?.has_external_mcp_url],
            ].map(([label, ok]) => (
              <span key={label} className={`badge ${ok ? "badge-green" : "badge-amber"}`} style={{ fontSize: 9 }}>
                {label}: {ok ? "ENV SET" : "UNSET"}
              </span>
            ))}
          </div>

          <div className="two-col-equal">
            <div>
              <div className="metric-label">Admin Token (sessionStorage only)</div>
              <input
                type="password"
                className="input-field mono"
                placeholder="Paste X-Admin-Token for admin actions"
                value={adminToken}
                onChange={(e) => handleAdminTokenChange(e.target.value)}
                aria-label="Admin Token"
              />
            </div>
            <div>
              <div className="metric-label">Broker Execution Mode</div>
              <select
                className="input-field mono"
                value={brokerMode}
                onChange={(e) => setBrokerMode(e.target.value)}
                aria-label="Broker Execution Mode"
              >
                <option value="PAPER_LIVE">PAPER_LIVE (Simulated Only)</option>
                <option value="SANDBOX_PREVIEW">SANDBOX_PREVIEW</option>
              </select>
            </div>
            <div>
              <div className="metric-label">OpenAI-Compatible Base URL</div>
              <input
                className="input-field mono"
                aria-label="OpenAI-Compatible Base URL"
                value={openaiBase}
                onChange={(e) => setOpenaiBase(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Alert Webhook URL (HTTPS Allow-List)</div>
              <input
                type="url"
                className="input-field mono"
                aria-label="Alert Webhook URL"
                placeholder={connectorsData.settings?.has_alert_webhook ? "•••• Saved (enter new HTTPS URL to update)" : "https://discord.com/api/webhooks/..."}
                value={alertUrl}
                onChange={(e) => setAlertUrl(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">Telegram Chat ID</div>
              <input
                className="input-field mono"
                aria-label="Telegram Chat ID"
                placeholder="-100... or user id"
                value={tgChat}
                onChange={(e) => setTgChat(e.target.value)}
              />
            </div>
            <div>
              <div className="metric-label">DhanHQ / Fyers Non-Secret App IDs</div>
              <div style={{ display: "flex", gap: 4 }}>
                <input
                  className="input-field mono"
                  placeholder="Dhan Client ID"
                  value={dhanId}
                  onChange={(e) => setDhanId(e.target.value)}
                />
                <input
                  className="input-field mono"
                  placeholder="Fyers App ID"
                  value={fyersId}
                  onChange={(e) => setFyersId(e.target.value)}
                />
              </div>
            </div>
            <div style={{ gridColumn: "1 / -1" }}>
              <div className="metric-label">Local Ollama URL &amp; Model</div>
              <div style={{ display: "flex", gap: 6 }}>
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
                  style={{ maxWidth: 160 }}
                />
              </div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
            <button type="submit" className="btn btn-primary">Save Settings</button>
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
              onClick={async () => {
                try {
                  await onSimulateWebhook({
                    symbol: "RELIANCE.NS",
                    action: "BUY",
                    qty: 2,
                    secret: tvSecretInput,
                    auto_execute_paper: false,
                    strategy: "TV PineScript S/R Breakout",
                  });
                  setStatusMsg("TradingView webhook accepted.");
                } catch (err) {
                  setStatusMsg(`Webhook rejected: ${err.message}`);
                }
              }}
            >
              Simulate Live Alert
            </button>
          </div>
          <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            Endpoint: <code className="mono" style={{ color: "var(--cyan)" }}>POST /api/webhook/tradingview</code> (requires <code>TRADINGVIEW_SECRET</code> env var)
          </div>
          <input
            type="password"
            className="input-field mono"
            placeholder="Enter TRADINGVIEW_SECRET to test simulator"
            value={tvSecretInput}
            onChange={(e) => setTvSecretInput(e.target.value)}
            aria-label="TradingView Webhook Test Secret"
          />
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


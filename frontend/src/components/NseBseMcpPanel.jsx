import React, { useEffect, useState } from "react";
import { Check, Copy, Play, RefreshCw, Terminal } from "lucide-react";
import SymbolLogo from "./SymbolLogo";
import { apiJson } from "../hooks/useApi";

const TOOL_DEFAULT_ARGS = {
  nse_market_status: { key: null, placeholder: "", defaultVal: "" },
  nse_indices: { key: "filter", placeholder: "e.g. NIFTY or BANK", defaultVal: "NIFTY" },
  nse_equity_quote: { key: "symbol", placeholder: "e.g. RELIANCE, TCS, INFY", defaultVal: "RELIANCE" },
  nse_top_gainers_losers: { key: "index", placeholder: "NIFTY / BANKNIFTY / FOSec", defaultVal: "NIFTY" },
  nse_option_chain_summary: { key: "symbol", placeholder: "NIFTY / BANKNIFTY / RELIANCE", defaultVal: "NIFTY" },
  nse_corporate_actions: { key: "symbol", placeholder: "e.g. RELIANCE (blank=all)", defaultVal: "RELIANCE" },
  nse_corporate_announcements: { key: "symbol", placeholder: "e.g. RELIANCE (blank=all)", defaultVal: "RELIANCE" },
  nse_board_meetings: { key: "symbol", placeholder: "e.g. RELIANCE (blank=all)", defaultVal: "RELIANCE" },
  nse_bulk_block_deals: { key: null, placeholder: "", defaultVal: "" },
  nse_upcoming_ipos: { key: null, placeholder: "", defaultVal: "" },
  bse_sensex_quote: { key: null, placeholder: "", defaultVal: "" },
  bse_scrip_lookup: { key: "query", placeholder: "RELIANCE or 500325", defaultVal: "RELIANCE" },
  bse_stock_quote: { key: "symbol", placeholder: "RELIANCE or 500325", defaultVal: "RELIANCE" },
  bse_corporate_filings: { key: "symbol", placeholder: "RELIANCE or 500325", defaultVal: "RELIANCE" },
};

function renderSummaryStrip(toolName, data) {
  if (!data || typeof data !== "object") return null;
  const items = [];
  if (toolName === "nse_market_status") {
    if (data.gift_nifty?.price != null) {
      items.push(["GIFT Nifty", `${data.gift_nifty.price} (${data.gift_nifty.pct_change >= 0 ? "+" : ""}${data.gift_nifty.pct_change ?? 0}%)`]);
    }
    if (data.india_market_cap?.lakh_cr_inr != null) {
      items.push(["India MCap", `₹${data.india_market_cap.lakh_cr_inr}L Cr ($${data.india_market_cap.trillion_usd}T)`]);
    }
    if (data.states?.[0]) {
      items.push(["Capital Market", `${data.states[0].status} · ${data.states[0].trade_date || ""}`]);
    }
  } else if (toolName === "nse_option_chain_summary") {
    if (data.spot_price != null) items.push(["Spot", `${data.spot_price}`]);
    if (data.pcr_oi != null) items.push(["PCR (OI)", `${data.pcr_oi} · ${data.oi_bias || ""}`]);
    if (data.max_pain_strike != null) items.push(["Max Pain", `${data.max_pain_strike}`]);
    if (data.atm_iv_pct != null) items.push(["ATM IV", `${data.atm_iv_pct}%`]);
  } else if (toolName === "nse_equity_quote" || toolName === "bse_stock_quote" || toolName === "bse_sensex_quote") {
    if (data.price != null) items.push(["LTP", `${data.price} (${data.pct_change >= 0 ? "+" : ""}${data.pct_change ?? 0}%)`]);
    if (data.day_low != null && data.day_high != null) items.push(["Day Range", `${data.day_low} – ${data.day_high}`]);
    if (data.scrip_code) items.push(["BSE Scrip", data.scrip_code]);
    if (data.isin) items.push(["ISIN", data.isin]);
    if (data.delivery_pct != null) items.push(["Delivery %", `${data.delivery_pct}%`]);
  } else if (toolName === "bse_scrip_lookup") {
    if (data.scrip_code) items.push(["BSE Scrip Code", data.scrip_code]);
    if (data.symbol) items.push(["NSE Symbol", data.symbol]);
    if (data.yahoo_bse_symbol) items.push(["BSE Feed", data.yahoo_bse_symbol]);
  } else if (toolName === "nse_bulk_block_deals") {
    items.push(["As On", data.as_on_date || "—"]);
    items.push(["Bulk Deals", `${data.bulk_deals_total ?? 0}`]);
    items.push(["Block Deals", `${data.block_deals_total ?? 0}`]);
    items.push(["Short Deals", `${data.short_deals_total ?? 0}`]);
  } else if (toolName === "nse_corporate_actions") {
    items.push(["Actions Found", `${data.count ?? 0}`]);
    if (data.actions?.[0]) items.push(["Latest", `${data.actions[0].ex_date}: ${data.actions[0].subject}`]);
  } else if (toolName === "nse_corporate_announcements") {
    items.push(["Filings Found", `${data.count ?? 0}`]);
    if (data.announcements?.[0]) items.push(["Latest", `${data.announcements[0].date}: ${data.announcements[0].category}`]);
  } else if (toolName === "nse_board_meetings") {
    items.push(["Meetings Found", `${data.count ?? 0}`]);
    if (data.meetings?.[0]) items.push(["Latest", `${data.meetings[0].date}: ${data.meetings[0].purpose}`]);
  } else if (toolName === "nse_top_gainers_losers") {
    if (data.gainers?.[0]) items.push(["Top Gainer", `${data.gainers[0].symbol} (+${data.gainers[0].pct_change}%)`]);
    if (data.losers?.[0]) items.push(["Top Loser", `${data.losers[0].symbol} (${data.losers[0].pct_change}%)`]);
  }
  if (!items.length) return null;
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))", gap: 6 }}>
      {items.map(([k, v]) => (
        <div key={k} className="metric-box">
          <div className="metric-label">{k}</div>
          <div className="metric-val mono" style={{ fontSize: 11.5 }}>{v}</div>
        </div>
      ))}
    </div>
  );
}

export default function NseBseMcpPanel({ initialStatus }) {
  const [mcpStatus, setMcpStatus] = useState(initialStatus || null);
  const [selectedTool, setSelectedTool] = useState("nse_market_status");
  const [argInput, setArgInput] = useState("");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState(null);
  const [errMsg, setErrMsg] = useState("");
  const [copied, setCopied] = useState(false);

  const loadStatus = () => {
    apiJson("/api/mcp/status")
      .then((d) => d && setMcpStatus(d))
      .catch(() => {});
  };

  useEffect(() => {
    if (initialStatus) setMcpStatus(initialStatus);
    else loadStatus();
  }, [initialStatus]);

  const origin = typeof window !== "undefined" ? window.location.origin : "https://jarvis-ai-stockmarket.vercel.app";
  const mcpEndpoint = `${origin}/api/mcp`;
  const clientConfigJson = JSON.stringify(
    {
      mcpServers: {
        "jarvis-nse-bse": {
          command: "npx",
          args: ["-y", "mcp-remote@latest", mcpEndpoint],
        },
      },
    },
    null,
    2
  );

  const handleCopyConfig = async () => {
    try {
      await navigator.clipboard.writeText(clientConfigJson);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard blocked in non-HTTPS contexts
    }
  };

  const handleSelectTool = (toolName) => {
    setSelectedTool(toolName);
    const meta = TOOL_DEFAULT_ARGS[toolName] || { defaultVal: "" };
    setArgInput(meta.defaultVal || "");
    setResult(null);
    setErrMsg("");
  };

  const handleRun = async () => {
    setRunning(true);
    setErrMsg("");
    try {
      const meta = TOOL_DEFAULT_ARGS[selectedTool] || { key: null };
      const args = meta.key && argInput.trim() ? { [meta.key]: argInput.trim() } : {};
      const res = await apiJson(`/api/mcp/tools/${encodeURIComponent(selectedTool)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ arguments: args }),
      });
      setResult(res.data);
    } catch (err) {
      setErrMsg(err.message || "MCP tool invocation failed");
    } finally {
      setRunning(false);
    }
  };

  const tools = mcpStatus?.tools || [];
  const activeArgMeta = TOOL_DEFAULT_ARGS[selectedTool] || { key: null, placeholder: "" };

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-header" style={{ marginBottom: 0, flexWrap: "wrap", gap: 8 }}>
        <div className="card-title">
          <Terminal size={15} className="cyan" /> NSE &amp; BSE MCP Server &amp; Live Exchange Tools
          <span className="badge badge-green" style={{ fontSize: 9 }}>
            {mcpStatus?.tools_count || 14} TOOLS LIVE
          </span>
        </div>
        <button type="button" className="btn btn-sm" onClick={loadStatus}>
          <RefreshCw size={12} /> Refresh MCP
        </button>
      </div>

      <div className="metrics-grid">
        <div className="metric-box">
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
            <SymbolLogo symbol="^NSEI" name="NSE" size={16} radius={4} />
            <div className="metric-label" style={{ marginBottom: 0 }}>NSE Direct Feed</div>
          </div>
          <div className="metric-val pos" style={{ fontSize: 11.5 }}>
            {mcpStatus?.nse_direct_status || "ACTIVE"} · {mcpStatus?.nse_tools_count || 10} tools
          </div>
        </div>
        <div className="metric-box">
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
            <SymbolLogo symbol="^BSESN" name="BSE" size={16} radius={4} />
            <div className="metric-label" style={{ marginBottom: 0 }}>BSE Feed (.BO + API)</div>
          </div>
          <div className="metric-val pos" style={{ fontSize: 11.5 }}>
            {mcpStatus?.bse_bo_feed_status || "ACTIVE"} · {mcpStatus?.bse_tools_count || 4} tools
          </div>
        </div>
        <div className="metric-box">
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 3 }}>
            <SymbolLogo localSrc="/images/jarvis-emblem.webp" name="MCP" size={16} radius={4} />
            <div className="metric-label" style={{ marginBottom: 0 }}>MCP JSON-RPC 2.0</div>
          </div>
          <div className="metric-val mono cyan" style={{ fontSize: 11 }}>/api/mcp ({mcpStatus?.protocol_version || "2025-03-26"})</div>
        </div>
        <div className="metric-box">
          <div className="metric-label">External MCP Bridge</div>
          <div className={`metric-val ${mcpStatus?.external_mcp_bridge?.configured ? "pos" : "amber"}`} style={{ fontSize: 11 }}>
            {mcpStatus?.external_mcp_bridge?.configured ? "CONNECTED" : "OPTIONAL (NSE_BSE_MCP_URL)"}
          </div>
        </div>
      </div>

      {/* Live Tool Runner */}
      <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10, display: "flex", flexDirection: "column", gap: 8 }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <select
            className="input-field mono"
            aria-label="Select NSE or BSE MCP tool"
            value={selectedTool}
            onChange={(e) => handleSelectTool(e.target.value)}
            style={{ flex: "1 1 230px", maxWidth: 320 }}
          >
            {(tools.length ? tools : Object.keys(TOOL_DEFAULT_ARGS).map((n) => ({ name: n }))).map((t) => (
              <option key={t.name} value={t.name}>{t.name}</option>
            ))}
          </select>
          {activeArgMeta.key && (
            <input
              className="input-field mono"
              aria-label="MCP tool argument"
              placeholder={activeArgMeta.placeholder}
              value={argInput}
              onChange={(e) => setArgInput(e.target.value)}
              style={{ flex: "1 1 160px", maxWidth: 220 }}
            />
          )}
          <button type="button" className="btn btn-primary btn-sm" onClick={handleRun} disabled={running}>
            <Play size={12} /> {running ? "Calling..." : "Run MCP Tool"}
          </button>
        </div>

        {tools.find((t) => t.name === selectedTool)?.description && (
          <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            {tools.find((t) => t.name === selectedTool).description}
          </div>
        )}

        {errMsg && <div style={{ fontSize: 11, color: "var(--red)" }}>{errMsg}</div>}

        {result && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {renderSummaryStrip(selectedTool, result)}
            {result.bse_direct_api_note && (
              <div style={{ fontSize: 10.5, color: "#fde68a", background: "rgba(245,158,11,0.08)", border: "1px solid rgba(245,158,11,0.28)", borderRadius: 6, padding: "5px 8px" }}>
                {result.bse_direct_api_note}
              </div>
            )}
            <pre
              className="mono"
              style={{
                margin: 0,
                padding: 8,
                background: "#05080f",
                border: "1px solid var(--border)",
                borderRadius: 6,
                fontSize: 10.5,
                maxHeight: 230,
                overflow: "auto",
                color: "#cbd5e1",
              }}
            >
              {JSON.stringify(result, null, 2)}
            </pre>
          </div>
        )}
      </div>

      {/* Connect External Clients (Claude Desktop / Cursor / Antigravity / mcp-remote) */}
      <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 6, flexWrap: "wrap" }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: "var(--cyan)" }}>
            Connect Any MCP Client (Claude Desktop / Cursor / Antigravity)
          </div>
          <button type="button" className="btn btn-sm" onClick={handleCopyConfig}>
            {copied ? <Check size={12} className="pos" /> : <Copy size={12} />} {copied ? "Copied" : "Copy MCP JSON"}
          </button>
        </div>
        <pre className="mono" style={{ margin: 0, fontSize: 10.5, color: "#cbd5e1", overflowX: "auto" }}>
          {clientConfigJson}
        </pre>
      </div>
    </div>
  );
}

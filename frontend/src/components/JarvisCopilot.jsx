import React, { useEffect, useRef, useState } from "react";
import { Bot, Send, Calculator, ShieldAlert, Mic, MicOff, Volume2, VolumeX, X } from "lucide-react";
import SymbolLogo from "./SymbolLogo";

const QUICK_PROMPTS = [
  "09:30 End Target",
  "Market Radar Status",
  "Gold & Silver /g",
  "US Markets",
  "BTC Delta Futures",
  "US Treasury & Macro",
  "Delta Funding Rate",
  "Fundamentals",
  "Sharks Intel",
  "Heavyweight Check",
  "Best Longs now",
  "Best Shorts now",
  "Leading Sector",
  "Analyze Stock",
  "Portfolio P&L",
];

function renderInlineSegments(line) {
  const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  const parts = line.split(tokenRegex);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          style={{
            background: "#172133",
            padding: "1px 5px",
            borderRadius: 4,
            color: "#22d3ee",
            fontFamily: "JetBrains Mono, monospace",
          }}
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return part;
  });
}

function renderLines(text) {
  return String(text || "").split("\n").map((line, i) => (
    <div key={i} style={{ marginBottom: 3 }}>
      {line ? renderInlineSegments(line) : "\u00A0"}
    </div>
  ));
}

export default function JarvisCopilot({
  activeSymbol,
  stockData,
  portfolio,
  onSelectStock,
  onPlaceOrder,
  onAskJarvis,
  onOpenConnectors,
  mobileOpen = false,
  onCloseMobile,
}) {
  const [tab, setTab] = useState("copilot");
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceReply, setVoiceReply] = useState(false);
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "**J.A.R.V.I.S. AI Assistant Online.** Connected to Nifty/Sensex, Gold & Silver `/g`, US Markets, Screener & Big 3 RAG feeds. Type or tap the mic to ask anything.",
    },
  ]);

  // Risk & Position Sizing State (1% Risk Rule, Min ₹10,000)
  const [capital, setCapital] = useState(portfolio?.starting_capital || 10000);
  const [riskPct, setRiskPct] = useState(1.0);
  const [product, setProduct] = useState("MIS");
  const [side, setSide] = useState("LONG");
  const [slInput, setSlInput] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [orderStatus, setOrderStatus] = useState("");
  const statusTimerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (statusTimerRef.current !== null) {
        window.clearTimeout(statusTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (stockData?.blueprint) {
      setSide(stockData.blueprint.direction);
      setSlInput(String(stockData.blueprint.stop_loss));
      setTargetInput(String(stockData.blueprint.target_2));
    }
  }, [stockData?.symbol, stockData?.blueprint?.direction, stockData?.blueprint?.stop_loss, stockData?.blueprint?.target_2]);

  useEffect(() => {
    if (portfolio?.starting_capital && capital === 10000 && portfolio.starting_capital !== 10000) {
      setCapital(portfolio.starting_capital);
    }
  }, [portfolio?.starting_capital]);

  const ltp = stockData?.price || 0;
  const activeSymU = String(activeSymbol || "").toUpperCase();
  const isInrStock = stockData?.currency
    ? stockData.currency === "INR"
    : (activeSymU.endsWith(".NS") || activeSymU.endsWith(".BO") || activeSymU.startsWith("^NSE") || activeSymU.startsWith("^BSE") || activeSymU === "^INDIAVIX");
  const stockCurrSym = isInrStock ? "₹" : "$";
  const stockLocale = isInrStock ? "en-IN" : "en-US";
  const slNum = parseFloat(slInput) || 0;
  const tgtNum = parseFloat(targetInput) || 0;
  const riskRupees = (capital * riskPct) / 100;
  const perShareRisk = Math.abs(ltp - slNum);
  const suggestedQty = perShareRisk > 0 ? Math.max(1, Math.floor(riskRupees / perShareRisk)) : 1;
  const [qty, setQty] = useState(1);

  useEffect(() => {
    setQty(suggestedQty);
  }, [suggestedQty]);

  const leverage = product === "MIS" ? 5 : 1;
  const marginRequired = (qty * ltp) / leverage;
  const maxLoss = qty * perShareRisk;
  const estProfit = qty * Math.abs(tgtNum - ltp);

  const speakText = (rawText) => {
    if (!voiceReply || typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const cleaned = rawText.replace(/[*`#_]/g, "").slice(0, 280);
      const utt = new SpeechSynthesisUtterance(cleaned);
      utt.rate = 1.05;
      window.speechSynthesis.speak(utt);
    } catch {
      // ignore speech synthesis issues on unsupported devices
    }
  };

  const sendMessage = async (promptText) => {
    const q = (promptText ?? input).trim();
    if (!q || sending) return;
    setMessages((prev) => [...prev, { role: "user", text: q }]);
    if (!promptText) setInput("");
    setSending(true);
    try {
      const res = await onAskJarvis(q);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.reply,
          suggested_symbol: res.suggested_symbol,
          grounding: res.grounding,
          guardrails: res.guardrails,
          langchain: res.langchain,
          citations: res.citations,
          pipeline_trace: res.pipeline_trace,
        },
      ]);
      speakText(res.reply);
    } catch (err) {
      setMessages((prev) => [...prev, { role: "assistant", text: `Error: ${err.message}` }]);
    } finally {
      setSending(false);
    }
  };

  const toggleVoiceInput = () => {
    if (typeof window === "undefined") return;
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Voice recognition is not supported in this browser. Please type your query or use Chrome/Edge/Safari." },
      ]);
      return;
    }
    if (listening) {
      setListening(false);
      return;
    }
    try {
      const rec = new SpeechRec();
      rec.lang = "en-IN";
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      setListening(true);
      rec.onresult = (event) => {
        const transcript = event?.results?.[0]?.[0]?.transcript || "";
        setListening(false);
        if (transcript.trim()) {
          sendMessage(transcript.trim());
        }
      };
      rec.onerror = () => setListening(false);
      rec.onend = () => setListening(false);
      rec.start();
    } catch {
      setListening(false);
    }
  };

  const handleExecute = async () => {
    setOrderStatus("Submitting...");
    try {
      await onPlaceOrder({
        symbol: activeSymbol,
        side,
        qty: Number(qty),
        product,
        stop_loss: slNum || null,
        target_price: tgtNum || null,
        notes: `AI Blueprint (${stockData?.blueprint?.action || "MANUAL"})`,
      });
      setOrderStatus(`Filled ${side} ${qty} ${activeSymbol} @ ${ltp}`);
      if (statusTimerRef.current !== null) window.clearTimeout(statusTimerRef.current);
      statusTimerRef.current = window.setTimeout(() => setOrderStatus(""), 4000);
    } catch (err) {
      setOrderStatus(`Rejected: ${err.message}`);
    }
  };

  return (
    <aside className={`right-sidebar ${mobileOpen ? "mobile-open" : ""}`}>
      <div style={{ display: "flex", alignItems: "center", borderBottom: "1px solid var(--border)" }}>
        <button
          onClick={() => setTab("copilot")}
          style={{
            flex: 1,
            padding: "10px 8px",
            background: tab === "copilot" ? "var(--bg-elevated)" : "transparent",
            border: "none",
            borderBottom: tab === "copilot" ? "2px solid var(--cyan)" : "2px solid transparent",
            color: tab === "copilot" ? "var(--cyan)" : "var(--text-secondary)",
            fontWeight: 700,
            fontSize: 12,
            cursor: "pointer",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
          }}
        >
          <Bot size={14} /> J.A.R.V.I.S. AI
        </button>
        <button
          onClick={() => setTab("order")}
          style={{
            flex: 1,
            padding: "10px 8px",
            background: tab === "order" ? "var(--bg-elevated)" : "transparent",
            border: "none",
            borderBottom: tab === "order" ? "2px solid var(--cyan)" : "2px solid transparent",
            color: tab === "order" ? "var(--cyan)" : "var(--text-secondary)",
            fontWeight: 700,
            fontSize: 12,
            cursor: "pointer",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
          }}
        >
          <Calculator size={14} /> Risk & Trade
        </button>
        <button
          type="button"
          onClick={() => setVoiceReply((v) => !v)}
          aria-label={voiceReply ? "Disable voice readout" : "Enable voice readout"}
          title={voiceReply ? "Voice Readout ON" : "Voice Readout OFF"}
          style={{
            background: "transparent",
            border: "none",
            color: voiceReply ? "var(--cyan)" : "var(--text-muted)",
            cursor: "pointer",
            padding: "8px 8px",
          }}
        >
          {voiceReply ? <Volume2 size={14} /> : <VolumeX size={14} />}
        </button>
        {onCloseMobile && (
          <button
            type="button"
            className="mobile-close-ai"
            onClick={onCloseMobile}
            aria-label="Close AI Copilot drawer"
            title="Close AI Drawer"
          >
            <X size={16} />
          </button>
        )}
      </div>

      {tab === "copilot" ? (
        <div style={{ display: "flex", flexDirection: "column", flex: 1, minHeight: 0 }}>
          <div
            style={{
              padding: "7px 10px",
              display: "flex",
              gap: 5,
              flexWrap: "nowrap",
              overflowX: "auto",
              scrollbarWidth: "none",
              borderBottom: "1px solid var(--border)",
              flexShrink: 0,
            }}
          >
            {QUICK_PROMPTS.map((qp) => (
              <button key={qp} className="chip" style={{ whiteSpace: "nowrap", flexShrink: 0 }} onClick={() => sendMessage(qp)}>
                {qp}
              </button>
            ))}
          </div>

          <div style={{ flex: 1, overflowY: "auto", padding: 10, display: "flex", flexDirection: "column", gap: 10 }}>
            {messages.length === 1 && (
              <div className="copilot-hero">
                <img
                  src="/images/jarvis-emblem.webp"
                  alt="J.A.R.V.I.S. AI"
                  width={36}
                  height={36}
                  style={{
                    borderRadius: 10,
                    objectFit: "cover",
                    marginBottom: 6,
                    border: "1px solid rgba(6, 182, 212, 0.55)",
                    boxShadow: "0 0 16px rgba(6, 182, 212, 0.25)",
                  }}
                />
                <div style={{ fontSize: 13, fontWeight: 800, color: "var(--text-primary)" }}>
                  Your Smart AI Copilot for Live Markets
                </div>
                <div style={{ fontSize: 10.5, color: "var(--text-secondary)", marginTop: 2 }}>
                  Numerically Grounded RAG (verified against live data) · NSE · Gold/Silver /g
                </div>
                <div className="copilot-prompt-grid">
                  {[
                    ["Live Gold & Silver Rate per gram", "Gold & Silver /g"],
                    ["US Markets, S&P 500 & NASDAQ Pulse", "US Markets"],
                    ["Check Heavyweight Sideways Conflict", "Heavyweight Conflict?"],
                    ["Top Screener Setups for ₹10K Capital", "Screener Fundamentals"],
                    ["Stat-Arb, Risk-Parity & Flow Intel", "Stat-Arb & Risk-Parity Intel?"],
                    ["Best Intraday Longs & Sector Leaders", "Best Longs now"],
                  ].map(([label, q]) => (
                    <button key={q} className="copilot-prompt-card" onClick={() => sendMessage(q)}>
                      {label}
                    </button>
                  ))}
                </div>
                {onOpenConnectors && (
                  <div
                    style={{
                      marginTop: 8,
                      padding: "6px 8px",
                      borderRadius: 7,
                      background: "rgba(245, 158, 11, 0.1)",
                      border: "1px solid rgba(245, 158, 11, 0.3)",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 6,
                      fontSize: 10.5,
                    }}
                  >
                    <span style={{ color: "#fde68a", textAlign: "left" }}>Connect Gemini / Ollama / Finnhub / Webhooks</span>
                    <button type="button" className="btn btn-sm" style={{ background: "#f59e0b", color: "#000", borderColor: "transparent", fontWeight: 700 }} onClick={onOpenConnectors}>
                      API Keys
                    </button>
                  </div>
                )}
              </div>
            )}
            {messages.map((m, idx) => (
              <div
                key={idx}
                style={{
                  alignSelf: m.role === "user" ? "flex-end" : "stretch",
                  background: m.role === "user" ? "var(--cyan-soft)" : "var(--bg-root)",
                  border: `1px solid ${m.role === "user" ? "rgba(6,182,212,0.35)" : "var(--border)"}`,
                  borderRadius: 8,
                  padding: "8px 10px",
                  fontSize: 12,
                }}
              >
                {renderLines(m.text)}
                {m.grounding && (
                  <div style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid var(--border)" }}>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4, alignItems: "center", fontSize: 10 }}>
                      <span className={`badge ${m.grounding.zero_hallucination_pass ? "badge-green" : "badge-amber"}`} style={{ fontSize: 9 }}>
                        {m.grounding.grounding_score}% Grounded · {m.grounding.verified_numbers}/{m.grounding.total_numbers} Facts Verified
                      </span>
                      {m.guardrails?.input && (
                        <span className={`badge ${m.guardrails.input.allowed ? "badge-cyan" : "badge-red"}`} style={{ fontSize: 9 }}>
                          Guardrail: {m.guardrails.input.allowed ? "PASS" : "BLOCKED"}
                        </span>
                      )}
                      {m.langchain?.provider && (
                        <span className="badge badge-purple" style={{ fontSize: 9 }}>
                          LangChain: {m.langchain.provider}
                        </span>
                      )}
                    </div>
                    {m.citations?.length > 0 && (
                      <details style={{ marginTop: 4, fontSize: 10, color: "var(--text-secondary)" }}>
                        <summary style={{ cursor: "pointer", color: "var(--cyan)" }}>
                          RAG Pipeline Trace & {m.citations.length} Sources
                        </summary>
                        <div style={{ marginTop: 4, display: "flex", flexDirection: "column", gap: 3 }}>
                          {(m.pipeline_trace || []).map((st, sIdx) => (
                            <div key={sIdx}>• <strong>{st.stage}</strong> [{st.status}]: {st.detail}</div>
                          ))}
                          {m.citations.map((c, cIdx) => (
                            <div key={cIdx} style={{ color: "var(--text-muted)" }}>
                              [{c.id}] {c.title} (rel: {c.relevance})
                            </div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                )}
                {m.suggested_symbol && m.suggested_symbol !== activeSymbol && (
                  <button
                    className="btn btn-primary btn-sm"
                    style={{ marginTop: 6 }}
                    onClick={() => onSelectStock(m.suggested_symbol)}
                  >
                    Open {m.suggested_symbol}
                  </button>
                )}
              </div>
            ))}
            {sending && <div style={{ fontSize: 11, color: "var(--cyan)" }}>Analyzing live market feeds...</div>}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
            style={{ padding: 10, borderTop: "1px solid var(--border)", display: "flex", gap: 6 }}
          >
            <input
              className="input-field"
              placeholder="Ask JARVIS (Gold /g, US, INFY)..."
              aria-label="Ask J.A.R.V.I.S. AI Copilot"
              value={input}
              onChange={(e) => setInput(e.target.value)}
            />
            <button
              type="button"
              className={`btn ${listening ? "btn-danger" : ""}`}
              onClick={toggleVoiceInput}
              aria-label="Voice Assistant Input"
              title="Voice Assistant Input"
            >
              {listening ? <MicOff size={13} /> : <Mic size={13} />}
            </button>
            <button type="submit" className="btn btn-primary" disabled={sending} aria-label="Send message to J.A.R.V.I.S." title="Send message">
              <Send size={13} />
            </button>
          </form>
        </div>
      ) : (
        <div style={{ padding: 12, overflowY: "auto", display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <SymbolLogo symbol={activeSymbol} size={26} />
              <div>
                <div style={{ fontWeight: 800, fontSize: 14 }}>{activeSymbol}</div>
                <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Live LTP: {stockCurrSym}{ltp.toLocaleString(stockLocale)}</div>
              </div>
            </div>
            <div style={{ display: "flex", gap: 4 }}>
              <button className={`chip ${product === "MIS" ? "active" : ""}`} onClick={() => setProduct("MIS")}>
                MIS (5x)
              </button>
              <button className={`chip ${product === "CNC" ? "active" : ""}`} onClick={() => setProduct("CNC")}>
                CNC (1x)
              </button>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 }}>
            <button
              className={`btn ${side === "LONG" ? "btn-buy" : ""}`}
              onClick={() => setSide("LONG")}
            >
              BUY / LONG
            </button>
            <button
              className={`btn ${side === "SHORT" ? "btn-sell" : ""}`}
              onClick={() => setSide("SHORT")}
            >
              SELL / SHORT
            </button>
          </div>

          <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--cyan)", marginBottom: 8, display: "flex", alignItems: "center", gap: 5 }}>
              <ShieldAlert size={13} /> 1% Capital Risk Position Sizer
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div>
                <div className="metric-label">Capital ({stockCurrSym})</div>
                <input
                  type="number"
                  className="input-field mono"
                  value={capital}
                  onChange={(e) => setCapital(Number(e.target.value) || 0)}
                />
                <div style={{ display: "flex", gap: 3, marginTop: 4 }}>
                  {[[10000, "10K"], [25000, "25K"], [50000, "50K"], [100000, "1L"]].map(([amt, lbl]) => (
                    <button
                      key={amt}
                      type="button"
                      className={`chip ${capital === amt ? "active" : ""}`}
                      style={{ padding: "1px 5px", fontSize: 9.5 }}
                      onClick={() => setCapital(amt)}
                    >
                      {stockCurrSym}{lbl}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <div className="metric-label">Risk % / Trade</div>
                <input
                  type="number"
                  step="0.25"
                  className="input-field mono"
                  value={riskPct}
                  onChange={(e) => setRiskPct(Number(e.target.value) || 0)}
                />
              </div>
              <div>
                <div className="metric-label">Stop Loss ({stockCurrSym})</div>
                <input
                  type="number"
                  step="0.05"
                  className="input-field mono"
                  value={slInput}
                  onChange={(e) => setSlInput(e.target.value)}
                />
              </div>
              <div>
                <div className="metric-label">Target ({stockCurrSym})</div>
                <input
                  type="number"
                  step="0.05"
                  className="input-field mono"
                  value={targetInput}
                  onChange={(e) => setTargetInput(e.target.value)}
                />
              </div>
            </div>

            <div style={{ marginTop: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                <div className="metric-label" style={{ marginBottom: 0 }}>Quantity (Auto: {suggestedQty})</div>
                <button
                  type="button"
                  className="chip"
                  style={{ padding: "2px 6px", fontSize: 10 }}
                  onClick={() => setQty(2)}
                  title="Practice 50–100 cash trades with 2–3 shares first"
                >
                  Practice (2 Qty)
                </button>
              </div>
              <input
                type="number"
                className="input-field mono"
                value={qty}
                onChange={(e) => setQty(Math.max(1, Number(e.target.value) || 1))}
              />
            </div>
          </div>

          <div className="metrics-grid">
            <div className="metric-box">
              <div className="metric-label">Margin Needed ({stockCurrSym})</div>
              <div className="metric-val mono">{stockCurrSym}{marginRequired.toLocaleString(stockLocale, { maximumFractionDigits: 0 })}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Max Risk ({stockCurrSym})</div>
              <div className="metric-val mono neg">-{stockCurrSym}{maxLoss.toLocaleString(stockLocale, { maximumFractionDigits: 0 })}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Target Profit ({stockCurrSym})</div>
              <div className="metric-val mono pos">+{stockCurrSym}{estProfit.toLocaleString(stockLocale, { maximumFractionDigits: 0 })}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Avail. Cash (₹)</div>
              <div className="metric-val mono">₹{(portfolio?.available_cash || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 })}</div>
            </div>
          </div>

          {!isInrStock && (
            <div style={{ fontSize: 10.5, color: "#fde68a", background: "rgba(245,158,11,0.08)", border: "1px solid rgba(245,158,11,0.28)", borderRadius: 6, padding: "5px 8px" }}>
              Stock quote &amp; SL/Target are in USD ($); paper wallet balance settles in INR (₹).
            </div>
          )}

          <button
            className={`btn ${side === "LONG" ? "btn-buy" : "btn-sell"}`}
            style={{ padding: "10px 14px", fontSize: 13 }}
            onClick={handleExecute}
          >
            Execute Paper {side} ({qty} Qty @ Live {stockCurrSym}{ltp})
          </button>

          {orderStatus && (
            <div style={{ fontSize: 11, textAlign: "center", color: orderStatus.startsWith("Rejected") ? "var(--red)" : "var(--green)" }}>
              {orderStatus}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}

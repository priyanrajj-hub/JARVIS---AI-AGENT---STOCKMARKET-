import React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

function isChunkLoadError(msg = "") {
  return /dynamically imported module|loading chunk|loading css chunk|module script failed/i.test(msg);
}

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorMessage: "" };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, errorMessage: error?.message || "Unexpected rendering error" };
  }

  componentDidCatch(error) {
    const msg = String(error?.message || error || "");
    if (isChunkLoadError(msg) && typeof window !== "undefined") {
      const key = "jarvis_chunk_reload_at";
      const last = Number(sessionStorage.getItem(key) || "0");
      if (Date.now() - last > 15000) {
        sessionStorage.setItem(key, String(Date.now()));
        window.location.reload();
        return;
      }
    }
    if (typeof console !== "undefined") {
      console.error("UI ErrorBoundary caught:", msg);
    }
  }

  render() {
    if (this.state.hasError) {
      const chunkErr = isChunkLoadError(this.state.errorMessage);
      return (
        <div
          role="alert"
          className="card"
          style={{
            borderColor: chunkErr ? "rgba(6,182,212,0.45)" : "rgba(239,68,68,0.45)",
            background: chunkErr ? "rgba(6,182,212,0.06)" : "rgba(239,68,68,0.06)",
            padding: 18,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, color: chunkErr ? "var(--cyan)" : "#f87171", fontWeight: 700 }}>
            <AlertTriangle size={16} />
            <span>{chunkErr ? "App Updated — Refresh Required" : (this.props.fallbackTitle || "This panel encountered an error")}</span>
          </div>
          <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
            {chunkErr
              ? "A new version of J.A.R.V.I.S. was deployed while this tab was open. Click below to load the latest panel."
              : this.state.errorMessage}
          </div>
          <div>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => (chunkErr ? window.location.reload() : this.setState({ hasError: false, errorMessage: "" }))}
            >
              <RefreshCw size={12} /> {chunkErr ? "Reload Latest Version" : "Retry Panel"}
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

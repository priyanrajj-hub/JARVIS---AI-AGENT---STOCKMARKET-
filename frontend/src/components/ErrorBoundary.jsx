import React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorMessage: "" };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, errorMessage: error?.message || "Unexpected rendering error" };
  }

  componentDidCatch(error) {
    // Error captured in UI boundary without exposing secrets
    if (typeof console !== "undefined") {
      console.error("UI ErrorBoundary caught:", error?.message || error);
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="card"
          style={{
            borderColor: "rgba(239,68,68,0.45)",
            background: "rgba(239,68,68,0.06)",
            padding: 18,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#f87171", fontWeight: 700 }}>
            <AlertTriangle size={16} />
            <span>{this.props.fallbackTitle || "This panel encountered an error"}</span>
          </div>
          <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>{this.state.errorMessage}</div>
          <div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => this.setState({ hasError: false, errorMessage: "" })}
            >
              <RefreshCw size={12} /> Retry Panel
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

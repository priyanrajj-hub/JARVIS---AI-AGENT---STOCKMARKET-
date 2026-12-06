import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "./index.css";

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{ minHeight: "100vh", background: "#070b12", color: "#e2e8f0", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: 24, fontFamily: "Inter, sans-serif" }}>
          <h2 style={{ color: "#22d3ee", marginBottom: 8 }}>J.A.R.V.I.S. Terminal Recovery</h2>
          <p style={{ color: "#94a3b8", fontSize: 13, marginBottom: 14, maxWidth: 480, textAlign: "center" }}>
            {String(this.state.error?.message || this.state.error || "Unexpected UI error")}
          </p>
          <button
            onClick={() => window.location.reload()}
            style={{ background: "#06b6d4", color: "#030712", border: "none", padding: "8px 18px", borderRadius: 8, fontWeight: 700, cursor: "pointer" }}
          >
            Reload Terminal
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);

import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "./index.css";

// Automatically recover once from stale Vite chunk hashes right after a new Vercel deployment.
if (typeof window !== "undefined") {
  window.addEventListener("vite:preloadError", (event) => {
    const key = "jarvis_chunk_reload_at";
    const last = Number(sessionStorage.getItem(key) || "0");
    if (Date.now() - last > 15000) {
      sessionStorage.setItem(key, String(Date.now()));
      event.preventDefault();
      window.location.reload();
    }
  });
}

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
      const msg = String(this.state.error?.message || this.state.error || "Unexpected UI error");
      const isChunk = /dynamically imported module|loading chunk|module script failed/i.test(msg);
      return (
        <div style={{ minHeight: "100vh", background: "#060910", color: "#f1f5f9", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: 24, fontFamily: "Inter, sans-serif" }}>
          <h2 style={{ color: "#22d3ee", marginBottom: 8 }}>J.A.R.V.I.S. Terminal Recovery</h2>
          <p style={{ color: "#94a3b8", fontSize: 13, marginBottom: 14, maxWidth: 480, textAlign: "center" }}>
            {isChunk ? "A newer version of the app was deployed. Reload to load the updated modules." : msg}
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

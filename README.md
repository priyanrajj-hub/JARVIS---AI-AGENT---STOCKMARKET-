# J.A.R.V.I.S. — Live Trading & AI Stock Market Predictor

**Live Production:** https://jarvis-ai-stockmarket.vercel.app

An institutional-grade, real-time Indian (NSE/BSE), US Markets, Precious Metals (Gold & Silver per gram), and Crypto Derivatives (**Delta Exchange India**) trading terminal, top-down intraday stock screener, **3D Market Galaxy**, and **Zero-Hallucination RAG AI Co-Pilot**.

---

## Key Features

1. **Live Multi-Asset Home Pulse (`Terminal & AI Predictor`)**
   - **India Benchmarks**: Live **Nifty 50 (`^NSEI`)**, **Sensex (`^BSESN`)**, **Bank Nifty (`^NSEBANK`)**, **India VIX (`^INDIAVIX`)**, and NSE Advance/Decline Breadth split meter.
   - **Precious Metals (Per Gram)**: Live **Gold 24K & 22K (₹/g & ₹/10g)** + `GOLDBEES.NS` and **Silver (₹/g & ₹/kg)** + `SILVERBEES.NS`.
   - **US Markets & Mega-Caps**: Live **S&P 500**, **NASDAQ**, **DOW 30**, US market session status, and **NVDA, AAPL, MSFT, GOOGL, AMZN, META, TSLA, AMD**.

2. **15-Sector Rotation, Weightage Heatmaps & 3D Market Galaxy**
   - **15-Sector Rotation Bar Chart** + **Weightage-Wise Squarified Treemaps** (`Nifty 50 Weightage`, `Video Top-3 Core Heavyweights`, `Equal Weight 2%/Stock`) + 15 bespoke SVG sector artworks.
   - **Interactive 3D Market Universe (`Market3DUniverse.jsx`)**: 60fps interactive **3D Sector Galaxy** and **3D Heavyweight Alpha Cube** with drag-to-rotate, scroll-to-zoom, and click-to-chart.

3. **5-Engine Quant AI Consensus & Walk-Forward ML Predictor (`backend/predictor.py`, `backend/quant_algos.py`)**
   - **5-Engine Consensus Bar** combining **J.A.R.V.I.S. Top-Down**, **Jane Street Quant**, **BlackRock Aladdin**, **JPMorgan Momentum**, and **ML Ensemble** (`HistGradientBoosting + Ridge` + 400-path Monte Carlo cone).
   - **Intraday Technicals (`backend/technicals.py`)**: VWAP, CPR, ORB, RVOL, EMA 9/21/50, RSI, MACD, Bollinger Bands, Supertrend, ADX, ATR, and candlestick pattern recognition.

4. **Zero-Hallucination RAG Co-Pilot & Voice AI (`backend/rag_engine.py`, `backend/jarvis_agent.py`)**
   - Hybrid TF-IDF + live snapshot RAG pipeline with numeric verification (`verify_grounding`) and optional LLM synthesis (**Google Gemini**, **OpenAI / OpenRouter**, **Anthropic Claude**, **Groq LPU**, **Local Ollama**).
   - Built-in **Web Speech API** voice input and spoken reply toggle.

5. **30+ Live Plugins, Brokers & Zero-Key Online APIs (`backend/connectors.py`)**
   - **Zero-Key Live Feeds**: **Delta Exchange India** (`BTCUSD`, `ETHUSD`, `SOLUSD`, `XRPUSD` perpetuals), **CoinGecko Crypto & Global Dominance**, **Alternative.me Fear & Greed Gauge**, **US Treasury Fiscal Data Yields**, **Open ER-API Forex**, and **Frankfurter ECB Reference FX**.
   - **Brokers & Webhooks**: Zerodha Kite, DhanHQ, Alpaca, Delta Exchange, Angel One SmartAPI, Upstox v2, Fyers v3, TradingView Webhook Receiver, Telegram & Discord/Slack alerts.

6. **Live Paper Trading Desk (`backend/paper_trader.py`)**
   - Minimum **₹10,000** capital tier, 5x MIS / 1x CNC margin & utilization bars, win-rate meter, live MTM P&L, and CSV trade journal export.

---

## Security & Secrets Architecture

- **No Secrets Committed**: `.env`, `.env.*`, `.env.local`, `.vercel`, and `data/*.db` are strictly gitignored and excluded via `.vercelignore`.
- **Template Included**: Copy `.env.example` to `.env` locally or configure optional API keys in **Vercel Project Settings → Environment Variables**.
- **Masked API Responses**: `/api/connectors` only returns boolean `has_*` flags (never plaintext keys or webhook secrets).
- **HTTP Security Headers**: Enforces `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `Permissions-Policy`.

---

## Repository Structure

```text
├── backend/                # FastAPI API, RAG engine, ML predictor, quant algos & connectors
├── frontend/               # React + Vite + TradingView Lightweight Charts + 3D Canvas UI
├── tests/                  # Pytest unit & zero-hallucination RAG guardrail suite
├── .github/workflows/      # GitHub Actions CI (backend-tests + frontend-build)
├── pyproject.toml          # Vercel native FastAPI entrypoint & Python dependencies
├── vercel.json             # Vercel frontend build config
├── Dockerfile              # Multi-stage container build
├── start.ps1 / start.sh    # Cross-platform LAN launchers (0.0.0.0:8000)
└── .env.example            # Optional environment variables template
```

---

## Quick Start

### Local Development
```bash
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Build frontend
cd frontend && npm install && npm run build && cd ..

# 3. Start server (accessible on LAN & mobile)
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```
Or run `./start.ps1` (Windows) / `./start.sh` (Linux/macOS).

### Run Tests
```bash
pytest -v tests/
```

### Deploy to Vercel
```bash
vercel --prod --yes
```

# J.A.R.V.I.S. — Educational Trading Terminal, Purged Walk-Forward ML & RAG Co-Pilot

An educational, open-source multi-asset market terminal (NSE/BSE, US Equities, Commodities, Crypto Perpetuals) combining deterministic quantitative signal engines, purged walk-forward backtesting with realistic NSE statutory costs, an HMAC-isolated paper trading desk, and a numerically grounded hybrid RAG AI Co-Pilot.

[![CI](https://img.shields.io/github/actions/workflow/status/priyanrajj-hub/JARVIS---AI-AGENT---STOCKMARKET-/ci.yml?label=CI%20%7C%20Tests%20%26%20Security)](https://github.com/priyanrajj-hub/JARVIS---AI-AGENT---STOCKMARKET-/actions)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 18 + Vite](https://img.shields.io/badge/React-18%20%2B%20Vite-61dafb?logo=react&logoColor=000)](https://react.dev/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Live Demo:** [jarvis-ai-stockmarket.vercel.app](https://jarvis-ai-stockmarket.vercel.app)

---

## Architecture Overview

```mermaid
flowchart LR
    U["Browser SPA (React + Vite + LW Charts + 3D Canvas)"] -->|HTTPS / REST / WS| M["FastAPI Middleware (CSP, CORS, Rate Limit, Request ID Log)"]
    M --> R1["Market Router (/api/market/*, /api/stock/*, /api/backtest/*)"]
    M --> R2["Paper Desk Router (/api/paper/*)"]
    M --> R3["Admin & Webhook Routers (/api/connectors/*, /api/webhook/*)"]
    R1 --> S["Services Layer (backend/services.py)"]
    S --> MD["MarketDataProvider (Yahoo, Google Finance, NSE, Delta, CoinGecko)"]
    S --> ML["Technicals + Purged Walk-Forward ML + Cost Backtester"]
    S --> QE["Quant Engines (Top-Down, Stat-Arb, Risk-Parity, Momentum)"]
    R2 --> DB["SQLAlchemy 2.x + Alembic (Postgres in Prod / SQLite Local)"]
    M --> AI["AI Router (/api/jarvis/chat)"]
    AI --> G["Input/Output Guardrails + TF-IDF Hybrid RAG + Numeric Verifier"]
    R3 --> ENV["Environment-Only Secrets & SSRF HTTPS Guard (auth.py)"]
```

---

## Key Features

- **Multi-Asset Live Terminal**: Nifty 50 (`^NSEI`), Bank Nifty (`^NSEBANK`), Sensex (`^BSESN`), India VIX, US Benchmarks (`^GSPC`, `^IXIC`, `^DJI`), **Spot-Derived** Gold/Silver estimates per gram (disclaimer-badged; indicative and may differ from IBJA/MCX jeweller quotes), and Delta Exchange perpetuals (`BTCUSD`, `ETHUSD`, `SOLUSD`).
- **Intraday Technicals & 09:30 Anchor Trajectory**: TradingView Lightweight Charts with VWAP, CPR, ORB, EMA 9/21/50, Bollinger Bands, Supertrend, S/R Zones, and stop-loss/target levels (`backend/technicals.py`, `backend/predictor.py`).
- **4 Deterministic Strategy Engines + ML Ensemble**: Combines **J.A.R.V.I.S. Top-Down**, **Statistical Arbitrage Engine**, **Risk-Parity Engine**, **Momentum Engine**, and **HistGradientBoosting + Ridge** with `signal_score` clarity (explicitly documented as a composite heuristic score, not a calibrated win probability).
- **Purged Walk-Forward Validation & Vectorized Cost Backtester**: Out-of-sample `TimeSeriesSplit` evaluation with purge gap >= forecast horizon (`backend/deep_models.py`), naive baseline comparisons (`always_up`, `prev_direction`, `zero_drift`), and net-of-cost simulation including brokerage, STT, exchange fees, stamp duty, GST, SEBI turnover fee, and 5 bps/side slippage (`backend/backtest.py`, `backend/screener_tools.py`).
- **Early-Warning Radar & Screener**: Cross-asset risk/momentum heuristics (`^INDIAVIX`, Crude, NASDAQ lead, Alternative.me Fear & Greed, CoinGecko trending, macro RSS velocity) plus 52-week high/low value screener and 15-sector heatmap + **3D Market Universe** (`prefers-reduced-motion` compliant with manual **Motion Off** toggle).
- **Numerically Grounded Hybrid RAG Co-Pilot**: Input/output prompt-injection and compliance guardrails (`backend/guardrails.py`), TF-IDF live chunk retrieval (`backend/rag_engine.py`), numeric grounding verification against live snapshots, and optional LangChain LCEL synthesis (Gemini, OpenAI, Anthropic, Groq, Hugging Face, Ollama).
- **Session-Isolated Paper Trading & Auto-Bot**: `HttpOnly` HMAC-signed cookie sessions with SQLAlchemy Postgres/SQLite persistence, 5x MIS / 1x CNC margin math, live stop/target triggers, and CSV export (`backend/paper_trader.py`, `backend/auto_trader.py`).

---

## Validation Methodology & Backtest Results vs Buy-and-Hold

### Purged Walk-Forward Validation (`backend/deep_models.py`)
1. **Chronological `TimeSeriesSplit`** (>= 5 expanding folds; zero random shuffling).
2. **Purge Gap >= `horizon` bars**: Drops overlapping label rows between the end of train and start of test to prevent look-ahead label leakage.
3. **Baseline Gate (`beats_baseline`)**: Reports balanced accuracy and MAE against naive `always_up`, `prev_direction`, and `zero_drift` baselines on every symbol rather than hiding weak predictability.

### Vectorized Net-of-Cost Simulation (`backend/backtest.py`)
Simulates next-bar execution (`signal[t-1]` applied to `return[t]`) net of full Indian NSE MIS intraday statutory charges (`compute_nse_trade_costs`: brokerage, STT, exchange txn charge, SEBI fee, stamp duty, GST) plus `5.0 bps` per-side slippage (`10 bps` round-trip).

Observed test run on **25-day / 1,875-bar 5m synthetic multi-regime data (`RELIANCE.NS` stress profile, ₹1,00,000 initial capital)**:

| Metric | Intraday Strategy (Gross) | Intraday Strategy (Net of NSE Costs & Slippage) | Buy & Hold Benchmark |
| --- | --- | --- | --- |
| **Total Return %** | `+0.06%` | `-24.77%` | `+1.78%` |
| **Final Equity (₹)** | `₹1,00,060.00` | `₹75,226.35` | `₹1,01,783.81` |
| **Max Drawdown %** | `—` | `24.90%` | `0.82%` |
| **Sharpe Ratio (Annualized)** | `—` | `-26.95` | `—` |
| **Hit Rate / Profit Factor** | `—` | `8.4%` / `0.13` (154 trades) | `—` |
| **Total Charges + Slippage** | `₹0.00` | `₹11,424.92` charges + `₹13,375.15` slippage | Negligible (1 entry) |
| **Purged TimeSeriesSplit (5 folds, gap=12)** | `—` | Mean Bal. Acc `48.2%` (`beats_baseline: false` vs `72.5%` prev-dir baseline) | `—` |

> **Key Takeaway:** High-turnover intraday signals suffer severe cost drag (`~24.8%` over 154 round trips) and frequently **do not beat naive baselines** out-of-sample. The **Backtest & Validation** tab exposes these exact figures live per ticker alongside an explicit overfitting caveat so you can verify edge (or lack thereof) before paper-trading.

---

## Security Model (`backend/auth.py`, `backend/main.py`)

- **Fail-Closed Admin Authentication**: Every privileged route (`/api/connectors/settings`, `/api/connectors/test-alert`, `/api/connectors/broadcast-signal`, `/api/paper/autobot/toggle`, `/api/paper/autobot/run`) requires `X-Admin-Token` matched against `ADMIN_TOKEN` with `secrets.compare_digest` (`401` if missing/unset).
- **Environment-Only Credentials**: All LLM API keys, broker secrets (`DELTA_*`, `ZERODHA_*`, `ALPACA_*`, etc.), Telegram tokens, and webhook URLs are strictly env-sourced. `set_setting()` rejects secret writes, `/api/connectors` exposes boolean `has_*` flags only, and legacy plaintext DB secret rows are purged automatically at startup.
- **Hardened TradingView Webhook**: `/api/webhook/tradingview` returns `503` if `TRADINGVIEW_SECRET` is unset, `403` on constant-time mismatch, `413` above `16 KB`, and enforces strict Pydantic ticker/side/qty (`1..1000`) validation.
- **SSRF Guard**: Outbound webhook URLs (`ALERT_WEBHOOK_URL`) must use `https://`, pass DNS resolution checks blocking loopback/private/RFC1918/cloud-metadata IPs, and match `ALLOWED_WEBHOOK_HOSTS`.
- **HMAC Session Cookies & Headers**: Anonymous Paper Desk sessions use signed `HttpOnly`, `SameSite=Lax`, `Secure` (in prod) `jarvis_session` cookies; strict CSP, HSTS (in prod), `X-Frame-Options: DENY`, `CORS_ORIGINS` allowlist, proxy-aware rate limiting (optional Upstash Redis backend), and CI `gitleaks` + `pip-audit` + `npm audit`.

---

## Known Limitations & Regulatory Disclaimer

- **Educational & Paper-Trading Tool Only**: This software is **not** SEBI-registered, provides **no** investment advice, and executes simulated paper trades only. Always consult a qualified financial advisor before trading real capital.
- **Data Freshness & Accuracy**: Public/free feeds (Yahoo Finance, Google Finance, RSS, CoinGecko, NSE endpoints) can be delayed, rate-limited, or temporarily degraded during peak load or sandbox restrictions.
- **Indicative Precious Metals Pricing**: Live ₹/gram Gold & Silver values are **spot-derived** estimates (`GC=F` / `SI=F` × `USDINR=X`) and do not reflect live Indian physical jeweller spot premiums, import customs duties, or GST variations.
- **Serverless Cold Starts & SQLite Ephemerality**: Local fallback uses SQLite (`data/jarvis_trading.db`); in serverless deployments (Vercel), configure a managed Postgres `DATABASE_URL` (Neon/Supabase/Vercel Postgres) so paper positions and logs persist across invocations.
- **Visual Assets**: Add live terminal screenshots/GIFs inside [`docs/`](docs/README.md) as captures are refreshed.

---

## Setup & Deployment

### 1. Local Development (Python 3.12 + Vite)
```bash
git clone https://github.com/priyanrajj-hub/JARVIS---AI-AGENT---STOCKMARKET-.git
cd JARVIS---AI-AGENT---STOCKMARKET-

# Backend environment
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock

# Configure secrets locally (optional for read-only; ADMIN_TOKEN recommended)
cp .env.example .env

# Run database migrations & start server
alembic upgrade head
cd frontend && npm ci && npm run build && cd ..
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

### 2. Docker (Non-Root Multi-Stage Build)
```bash
docker build -t jarvis-terminal .
docker run --rm -p 8000:8000 --env-file .env jarvis-terminal
```
Built-in container healthcheck polls `GET /api/health` on port `8000`.

### 3. Production (Vercel + Postgres)
```bash
# Push changes & deploy
vercel --prod --yes
```
Set all required variables under **Vercel Project Settings -> Environment Variables** before promoting to production.

### Environment Variables Reference

| Variable | Required in Prod | Description |
| --- | --- | --- |
| `ADMIN_TOKEN` | **Yes** | Admin bearer header (`X-Admin-Token`) protecting bot toggles & settings |
| `TRADINGVIEW_SECRET` | **Yes** (for webhooks) | Shared constant-time secret checked on `POST /api/webhook/tradingview` |
| `SESSION_SECRET` | **Yes** | HMAC-SHA256 signing key for `jarvis_session` HttpOnly cookies |
| `DATABASE_URL` | **Yes** | PostgreSQL connection URL (`postgresql+pg8000://...` or standard Postgres URI; defaults to local SQLite) |
| `CORS_ORIGINS` | **Yes** | Comma-separated allowed browser origins (`https://your-domain.vercel.app`) |
| `ALERT_WEBHOOK_URL` | Optional | HTTPS Discord/Slack webhook URL (validated against SSRF guard) |
| `ALLOWED_WEBHOOK_HOSTS` | Optional | Comma-separated allowed webhook domains (default `discord.com,discordapp.com,hooks.slack.com`) |
| `TRUST_PROXY_HEADERS` | Recommended (`1` behind proxy) | Enables trusted rightmost `X-Forwarded-For` IP extraction for rate limiting |
| `ENABLE_REDIS_RATE_LIMIT` | Optional | Set `1` with `UPSTASH_REDIS_REST_URL` & `UPSTASH_REDIS_REST_TOKEN` for distributed rate limits |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY` | Optional | Optional LLM synthesis providers for J.A.R.V.I.S. Co-Pilot (fallback works deterministically) |
| `DELTA_API_KEY` / `ZERODHA_API_KEY` / `ALPACA_API_KEY` / `TELEGRAM_BOT_TOKEN` | Optional | Optional read/alert connector tokens (env-only) |

---

## Tech Stack, Structure & Roadmap

- **Backend**: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, scikit-learn, pandas/numpy, LangChain Core, Structured JSON Telemetry.
- **Frontend**: React 18, Vite 5, TradingView Lightweight Charts, Custom 3D HTML5 Canvas (`Market3DUniverse`), Lazy-Loaded Route/Tab Chunks (`React.lazy`).
- **Quality & Security Tooling**: `ruff`, `mypy` (strict mode across `backend/`), `pytest` + `pytest-cov` (`>= 70%` CI gate), `gitleaks`, `pip-audit`, `npm audit`, `.pre-commit-config.yaml`.

```text
├── alembic/                 # Database migration scripts & 0001_initial_schema
├── backend/
│   ├── auth.py              # Admin token, HMAC session cookies & SSRF URL validator
│   ├── backtest.py          # Vectorized NSE cost-aware backtester vs Buy-and-Hold
│   ├── db.py                # SQLAlchemy 2.x engine (Postgres + SQLite WAL/RLock)
│   ├── deep_models.py       # Ridge, GBM & purged TimeSeriesSplit walk-forward CV
│   ├── routers/             # Thin modular API routers (market, paper, ai, connectors, webhooks, system)
│   ├── services.py          # Domain aggregation & hook resolution layer
│   └── telemetry.py         # Structured JSON logging, request_id correlation & rate limiting
├── docs/                    # Visual screenshots & walkthrough media assets
├── frontend/                # React 18 + Vite SPA (WCAG AA contrast, reduced-motion 3D, BacktestPanel)
├── tests/                   # Split offline unit/API/security/ML/DB suites (conftest mocks HTTP)
├── Dockerfile               # Python 3.12 slim non-root container + HEALTHCHECK
├── pyproject.toml           # Single Python dependency & ruff/mypy/pytest configuration
├── CONTRIBUTING.md          # Contributor & CI verification guide
├── SECURITY.md              # Vulnerability disclosure & security model
└── LICENSE                  # MIT License
```

### Roadmap
- Multi-leg F&O payoff visualizer (Paper Mode) and option-chain IV skew charts.
- Expand Playwright end-to-end browser CI checks across all tabs and viewports.
- Per-strategy walk-forward equity attribution comparison inside `BacktestPanel`.

### Contributing, Security & License
- See [CONTRIBUTING.md](CONTRIBUTING.md) for local verification and PR checks.
- See [SECURITY.md](SECURITY.md) for responsible disclosure.
- Released under the [MIT License](LICENSE).

**Suggested GitHub Topics:** `fastapi` `react` `stock-market` `algorithmic-trading` `quantitative-finance` `nifty50` `paper-trading` `machine-learning` `walk-forward-validation` `rag` `backtesting` `python312`

# J.A.R.V.I.S. — Live Trading & AI Stock Market Predictor

An institutional-grade, real-time Indian (NSE) & Global trading terminal, top-down intraday stock screener, and walk-forward AI price predictor.

## Core Architecture & Strategy Framework

Inspired by the **Top-Down Intraday Framework (`Index → Nifty → Sector → Stock`)**:

1. **Live Market & 15-Sector Rotation (`backend/sectors.py`, `backend/market_data.py`)**
   - Tracks **Nifty 50 (`^NSEI`)**, **Bank Nifty (`^NSEBANK`)**, **Sensex (`^BSESN`)**, **India VIX (`^INDIAVIX`)**, and **130+ liquid NSE equities** across all **15 Nifty Sectors** with Market-Cap & Equal-Weight attribution.
   - Zero mock or static prices — every quote, OHLCV candle, and volume tick is pulled live via real-time market feeds with exact IST exchange timestamps and WebSocket streaming (`/ws/live/{symbol}`).

2. **Intraday Technicals & Price Action (`backend/technicals.py`)**
   - **VWAP** (intraday reset + standard deviation bands)
   - **CPR (Central Pivot Range)** — Pivot, TC, BC, CPR Width % (`Narrow = Trending`, `Wide = Ranging`), R1/R2, S1/S2, and **PDH / PDL**
   - **Opening Range Breakout (ORB)** — First 15m and 30m high/low breakout detection
   - **Open = Low / Open = High** & **Time-Matched Relative Volume (RVOL)**
   - **EMA 9 / 21 / 50**, **RSI (14)**, **MACD**, **Bollinger Bands**, **Supertrend (10, 3)**, **ADX (14)**, **ATR (14)**, and **Candlestick Pattern Recognition**

3. **Walk-Forward AI ML Predictor (`backend/predictor.py`)**
   - Trains a **HistGradientBoosting + Ridge** ensemble on real multi-day intraday features, reports genuine **out-of-sample Walk-Forward Directional Accuracy %**, and projects a **400-path Monte Carlo Price Cone** directly onto the TradingView Lightweight Chart.
   - Generates a **6-Factor Top-Down Trade Blueprint** with **Entry Zone, Structural Stop Loss, Target 1, Target 2, Risk:Reward, and Trailing SL rule**.

4. **Live Paper Trading Desk & J.A.R.V.I.S. Co-Pilot (`backend/paper_trader.py`, `backend/jarvis_agent.py`)**
   - SQLite-persisted paper trading account with **1% Capital Risk Position Sizer**, MIS (5x) / CNC (1x) margin calculation, live ticking MTM P&L, automatic Stop Loss & Target execution, and conversational J.A.R.V.I.S. market analyst.

## Quick Start

```powershell
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Build frontend (first time or after UI edits)
cd frontend
npm install
npm run build
cd ..

# 3. Start J.A.R.V.I.S. Live Server
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser (or run `./start.ps1`).

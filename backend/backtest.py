"""
Vectorized Strategy Backtester (Net of NSE Charges & Slippage vs Buy-and-Hold).
Evaluates EMA/VWAP/RSI momentum signals shifted strictly by 1 bar to avoid lookahead bias.
Reuses `compute_nse_trade_costs` from `screener_tools.py` for transaction fee modeling.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from .screener_tools import compute_nse_trade_costs


def run_vectorized_backtest(
    df: pd.DataFrame,
    symbol: str = "RELIANCE.NS",
    days: int = 30,
    initial_capital: float = 100000.0,
    slippage_bps: float = 5.0,
) -> Dict[str, Any]:
    """
    Run a deterministic vectorized backtest comparing a trend+momentum signal
    (EMA9/EMA21 crossover + RSI confirmation + VWAP filter, lagged by 1 bar)
    against passive Buy-and-Hold on the same slice, net of NSE MIS transaction fees
    and round-trip slippage.
    """
    if df is None or len(df) < 15:
        raise ValueError("Insufficient historical bars for backtest (need >= 15 bars).")

    work = df.copy().reset_index(drop=True)
    if "date_ist" in work.columns and days > 0:
        unique_dates = list(dict.fromkeys(work["date_ist"].tolist()))
        if len(unique_dates) > days:
            cutoff = unique_dates[-days]
            work = work[work["date_ist"] >= cutoff].reset_index(drop=True)

    close = work["close"].to_numpy(dtype=float)
    n = len(close)
    times = work["time"].to_numpy(dtype=int)

    # Indicators if missing
    s_close = pd.Series(close)
    ema9 = work["ema9"].to_numpy(dtype=float) if "ema9" in work.columns else s_close.ewm(span=9, adjust=False).mean().to_numpy(dtype=float)
    ema21 = work["ema21"].to_numpy(dtype=float) if "ema21" in work.columns else s_close.ewm(span=21, adjust=False).mean().to_numpy(dtype=float)
    if "rsi14" in work.columns:
        rsi14 = work["rsi14"].to_numpy(dtype=float)
    else:
        delta = s_close.diff().fillna(0.0)
        gain = delta.clip(lower=0.0).rolling(14, min_periods=1).mean()
        loss = (-delta.clip(upper=0.0)).rolling(14, min_periods=1).mean().replace(0.0, 1e-6)
        rsi14 = (100.0 - 100.0 / (1.0 + gain / loss)).to_numpy(dtype=float)

    # Raw signal at bar t: +1 LONG, -1 SHORT, 0 FLAT; shifted by 1 bar so execution happens on next bar
    raw_sig = np.where((ema9 > ema21) & (rsi14 >= 50.0), 1.0, np.where((ema9 < ema21) & (rsi14 <= 50.0), -1.0, 0.0))
    pos = np.roll(raw_sig, 1)
    pos[0] = 0.0

    # Simple bar-to-bar close returns
    bar_rets = np.zeros(n, dtype=float)
    bar_rets[1:] = (close[1:] - close[:-1]) / np.maximum(close[:-1], 1e-6)

    gross_strat_rets = pos * bar_rets

    # Track equity bar-by-bar with transaction charges & slippage on position transitions
    cap = max(10000.0, float(initial_capital))
    equity = np.zeros(n, dtype=float)
    equity[0] = cap
    bh_equity = np.zeros(n, dtype=float)
    bh_equity[0] = cap

    slip_rate = max(0.0, float(slippage_bps)) / 10000.0
    total_charges_inr = 0.0
    total_slippage_inr = 0.0

    # Round-trip trade tracking for hit rate & profit factor
    trade_pnls: List[float] = []
    open_side = 0.0
    entry_eq = cap
    entry_idx = 0

    for i in range(1, n):
        # Update equity by bar return on held position
        eq_prev = equity[i - 1]
        eq_after_ret = eq_prev * (1.0 + gross_strat_rets[i])

        if pos[i] != pos[i - 1]:
            notional = eq_after_ret
            # Slippage applies when exiting old non-zero pos and entering new non-zero pos
            legs = (1 if pos[i - 1] != 0 else 0) + (1 if pos[i] != 0 else 0)
            slip_cost = notional * slip_rate * legs
            # NSE costs on leg transition (buy_val / sell_val based on opening/closing side)
            buy_v = notional if (pos[i] == 1 or pos[i - 1] == -1) else 0.0
            sell_v = notional if (pos[i] == -1 or pos[i - 1] == 1) else 0.0
            nse_cost = compute_nse_trade_costs(buy_v, sell_v)["total_charges"]
            total_charges_inr += nse_cost
            total_slippage_inr += slip_cost
            eq_after_ret = max(0.0, eq_after_ret - nse_cost - slip_cost)

            if open_side != 0.0 and pos[i] != open_side:
                trade_pnls.append(eq_after_ret - entry_eq)
                open_side = 0.0
            if pos[i] != 0.0 and open_side == 0.0:
                open_side = float(pos[i])
                entry_eq = eq_after_ret
                entry_idx = i

        equity[i] = eq_after_ret
        bh_equity[i] = bh_equity[i - 1] * (1.0 + bar_rets[i])

    # Close any open position mark-to-market at end of series for trade stats
    if open_side != 0.0 and n - 1 > entry_idx:
        trade_pnls.append(equity[-1] - entry_eq)

    total_return_pct = round((equity[-1] / cap - 1.0) * 100.0, 2)
    gross_eq_final = cap * float(np.prod(1.0 + gross_strat_rets))
    gross_return_pct = round((gross_eq_final / cap - 1.0) * 100.0, 2)
    bh_return_pct = round((bh_equity[-1] / cap - 1.0) * 100.0, 2)
    excess_return_pct = round(total_return_pct - bh_return_pct, 2)

    # Drawdown series
    running_peak = np.maximum.accumulate(equity)
    dd_arr = (equity - running_peak) / np.maximum(running_peak, 1e-6) * 100.0
    max_dd_pct = round(float(abs(np.min(dd_arr))), 2)

    bh_peak = np.maximum.accumulate(bh_equity)
    bh_dd_pct = round(float(abs(np.min((bh_equity - bh_peak) / np.maximum(bh_peak, 1e-6) * 100.0))), 2)

    # Risk-adjusted ratios (aggregated by trading day if available, else per bar scaled)
    net_rets = np.zeros(n, dtype=float)
    net_rets[1:] = (equity[1:] - equity[:-1]) / np.maximum(equity[:-1], 1e-6)
    if "date_ist" in work.columns and work["date_ist"].nunique() >= 3:
        daily_df = pd.DataFrame({"d": work["date_ist"], "eq": equity}).groupby("d", sort=True)["eq"].last()
        period_rets = daily_df.pct_change().dropna().to_numpy(dtype=float)
        ann_factor = 252.0
        n_days = max(1, int(work["date_ist"].nunique()))
    else:
        period_rets = net_rets[1:]
        ann_factor = 252.0 * 75.0
        n_days = max(1, round(n / 75.0))

    mean_p = float(np.mean(period_rets)) if len(period_rets) else 0.0
    std_p = float(np.std(period_rets, ddof=1)) if len(period_rets) > 1 else 0.0
    downside = period_rets[period_rets < 0]
    down_std = float(np.std(downside, ddof=1)) if len(downside) > 1 else (abs(float(downside[0])) if len(downside) == 1 else 0.0)

    sharpe = round((mean_p / std_p) * math.sqrt(ann_factor), 2) if std_p > 1e-8 else 0.0
    sortino = round((mean_p / down_std) * math.sqrt(ann_factor), 2) if down_std > 1e-8 else 0.0
    cagr_pct = round(((max(equity[-1], 1.0) / cap) ** (252.0 / max(1, n_days)) - 1.0) * 100.0, 2) if n_days >= 1 else 0.0

    wins = [p for p in trade_pnls if p > 0]
    losses = [abs(p) for p in trade_pnls if p < 0]
    hit_rate_pct = round((len(wins) / len(trade_pnls) * 100.0), 1) if trade_pnls else 0.0
    gross_profit = sum(wins)
    gross_loss = sum(losses)
    profit_factor = round((gross_profit / gross_loss), 2) if gross_loss > 1e-6 else (round(gross_profit / 100.0, 2) if gross_profit > 0 else 0.0)

    # Downsample equity curve cleanly to <= 120 points for fast UI rendering
    step = max(1, n // 120)
    idx_samples = list(range(0, n, step))
    if idx_samples[-1] != n - 1:
        idx_samples.append(n - 1)

    curve = [
        {
            "time": int(times[i]),
            "strategy_equity": round(float(equity[i]), 2),
            "buy_hold_equity": round(float(bh_equity[i]), 2),
            "drawdown_pct": round(float(dd_arr[i]), 2),
        }
        for i in idx_samples
    ]

    return {
        "symbol": symbol,
        "days": days,
        "bars_tested": int(n),
        "initial_capital": round(cap, 2),
        "final_equity": round(float(equity[-1]), 2),
        "buy_hold_final_equity": round(float(bh_equity[-1]), 2),
        "total_return_pct": total_return_pct,
        "gross_return_pct": gross_return_pct,
        "buy_and_hold_return_pct": bh_return_pct,
        "excess_return_pct": excess_return_pct,
        "cagr_pct": cagr_pct,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown_pct": max_dd_pct,
        "buy_hold_max_drawdown_pct": bh_dd_pct,
        "hit_rate_pct": hit_rate_pct,
        "profit_factor": profit_factor,
        "trade_count": len(trade_pnls),
        "total_costs_inr": round(total_charges_inr, 2),
        "total_slippage_inr": round(total_slippage_inr, 2),
        "slippage_bps_per_side": slippage_bps,
        "equity_curve": curve,
        "caveat": (
            "Overfitting & Simulation Caveat: Vectorized historical backtests exclude order-book market impact, "
            "halted/gapped fills, and regime shifts. Past simulated returns do not indicate future performance."
        ),
    }

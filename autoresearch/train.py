"""
EDITABLE Research Script (`train.py`) — modeled after karpathy/autoresearch.

Final Champion (from 7 disciplined CV rounds, ZERO holdout peeking):
  - 78 strictly causal features:
      * 16 native Rust/C washout features (`backend/fast_kernel.py`)
      * 38 stock microstructure & multi-scale volatility/range features (H1)
      * 24 same-day cross-sectional percentile ranks & market-breadth/vol features (H3+)
  - Single regularized model (simplicity criterion):
      ExtraTreesClassifier(n_estimators=600, max_depth=5, min_samples_leaf=60, max_features="sqrt")
"""

from __future__ import annotations

import sys
import time
from typing import Any, Dict, List

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier

from prepare import (
    build_base_rows,
    evaluate_predictions,
    format_date,
    make_cv_and_holdout_splits,
    summarize_cv_metrics,
)


def _ema(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr)
    cur = float(arr[0])
    out[0] = cur
    for i in range(1, len(arr)):
        cur = alpha * float(arr[i]) + (1.0 - alpha) * cur
        out[i] = cur
    return out


def _roll_mean_std(arr: np.ndarray, win: int) -> tuple[np.ndarray, np.ndarray]:
    n = len(arr)
    cs = np.concatenate(([0.0], np.cumsum(arr)))
    cs2 = np.concatenate(([0.0], np.cumsum(arr * arr)))
    idx = np.arange(n)
    s = np.maximum(0, idx - win + 1)
    cnt = (idx - s + 1).astype(np.float64)
    mu = (cs[idx + 1] - cs[s]) / cnt
    var = np.maximum(0.0, (cs2[idx + 1] - cs2[s]) / cnt - mu * mu)
    return mu, np.sqrt(var)


def _roll_extrema(hi: np.ndarray, lo: np.ndarray, win: int) -> tuple[np.ndarray, np.ndarray]:
    n = len(hi)
    rmax = np.empty(n, dtype=np.float64)
    rmin = np.empty(n, dtype=np.float64)
    for i in range(n):
        s = i - win + 1 if i >= win else 0
        rmax[i] = float(np.max(hi[s : i + 1]))
        rmin[i] = float(np.min(lo[s : i + 1]))
    return rmax, rmin


def _days_since_extrema(hi: np.ndarray, lo: np.ndarray, win: int) -> tuple[np.ndarray, np.ndarray]:
    n = len(hi)
    d_hi = np.zeros(n, dtype=np.float64)
    d_lo = np.zeros(n, dtype=np.float64)
    for i in range(n):
        s = i - win + 1 if i >= win else 0
        seg_h = hi[s : i + 1]
        seg_l = lo[s : i + 1]
        d_hi[i] = float((len(seg_h) - 1) - int(np.argmax(seg_h)))
        d_lo[i] = float((len(seg_l) - 1) - int(np.argmin(seg_l)))
    return d_hi, d_lo


def _build_stock_extra_features(arr: Dict[str, np.ndarray]) -> np.ndarray:
    """38 strictly causal microstructure & multi-scale volatility/range features (H1)."""
    o, h, lw, c, v = arr["o"], arr["h"], arr["l"], arr["c"], arr["v"]
    n = len(c)
    c_prev = np.roll(c, 1)
    c_prev[0] = c[0]
    safe_c = np.maximum(c, 1e-6)
    safe_cp = np.maximum(c_prev, 1e-6)
    ret1 = np.log(safe_c / safe_cp)
    ret1[0] = 0.0

    tr = np.maximum(h - lw, np.maximum(np.abs(h - c_prev), np.abs(lw - c_prev)))
    tr_pct = (tr / safe_cp) * 100.0
    rng = np.maximum(h - lw, 1e-9)
    rng_pct = (rng / safe_c) * 100.0

    atr5_pct, _ = _roll_mean_std(tr_pct, 5)
    atr14_pct, _ = _roll_mean_std(tr_pct, 14)
    atr20_pct, _ = _roll_mean_std(tr_pct, 20)
    atr60_pct, _ = _roll_mean_std(tr_pct, 60)
    rng20_pct, _ = _roll_mean_std(rng_pct, 20)
    rng60_pct, _ = _roll_mean_std(rng_pct, 60)

    _, std5 = _roll_mean_std(ret1 * 100.0, 5)
    mu20, std20 = _roll_mean_std(ret1 * 100.0, 20)
    _, std60 = _roll_mean_std(ret1 * 100.0, 60)

    skew20 = np.zeros(n, dtype=np.float64)
    for i in range(5, n):
        s = max(0, i - 19)
        seg = ret1[s : i + 1] * 100.0
        sd = float(np.std(seg))
        if sd > 1e-6:
            z = (seg - float(np.mean(seg))) / sd
            skew20[i] = float(np.mean(z * z * z))

    def _lag_ret(k: int) -> np.ndarray:
        out = np.zeros(n, dtype=np.float64)
        if n > k:
            out[k:] = (c[k:] / np.maximum(c[:-k], 1e-6) - 1.0) * 100.0
        return out

    ret5 = _lag_ret(5)
    ret10 = _lag_ret(10)
    ret20 = _lag_ret(20)
    ret40 = _lag_ret(40)
    mom_accel = ret5 - (ret20 / 4.0)

    gap1 = (o / safe_cp - 1.0) * 100.0
    gap1[0] = 0.0
    intra_rev = (c / np.maximum(o, 1e-6) - 1.0) * 100.0
    body_pct = np.abs(c - o) / rng
    body_hi = np.maximum(o, c)
    body_lo = np.minimum(o, c)
    upper_wick = (h - body_hi) / rng
    lower_wick = (body_lo - lw) / rng
    wick_asym = lower_wick - upper_wick

    atr_safe = np.maximum(atr20_pct, 0.25)
    ret1_atr = (ret1 * 100.0) / atr_safe
    ret5_atr = ret5 / (atr_safe * np.sqrt(5.0))

    signed_v = np.sign(ret1) * v
    cs_sv = np.concatenate(([0.0], np.cumsum(signed_v)))
    cs_v = np.concatenate(([0.0], np.cumsum(v)))
    idx = np.arange(n)
    s10 = np.maximum(0, idx - 9)
    s5 = np.maximum(0, idx - 4)
    s20 = np.maximum(0, idx - 19)
    mfi10 = (cs_sv[idx + 1] - cs_sv[s10]) / np.maximum(cs_v[idx + 1] - cs_v[s10], 1e-6)
    v5 = (cs_v[idx + 1] - cs_v[s5]) / (idx - s5 + 1)
    v20 = (cs_v[idx + 1] - cs_v[s20]) / (idx - s20 + 1)
    vol_trend = v5 / np.maximum(v20, 1e-6)
    dollar_vol20 = np.log1p(np.maximum(0.0, c * v20))

    h20, l20 = _roll_extrema(h, lw, 20)
    h60, l60 = _roll_extrema(h, lw, 60)
    pos20 = (c - l20) / np.maximum(h20 - l20, 1e-6)
    pos60 = (c - l60) / np.maximum(h60 - l60, 1e-6)
    d_h20, d_l20 = _days_since_extrema(h, lw, 20)
    ema50 = _ema(c, 50)
    ema100 = _ema(c, 100)
    gap_ema50 = (c / np.maximum(ema50, 1e-6) - 1.0) * 100.0
    gap_ema100 = (c / np.maximum(ema100, 1e-6) - 1.0) * 100.0

    abs_ret = np.abs(ret1 * 100.0)
    pos_ret = np.maximum(0.0, ret1 * 100.0)
    max_up20, _ = _roll_extrema(pos_ret, np.zeros(n), 20)
    max_abs20, _ = _roll_extrema(abs_ret, np.zeros(n), 20)

    hi_5d_past = np.zeros(n, dtype=np.float64)
    for i in range(6, n):
        hi_5d_past[i] = (float(np.max(h[i - 4 : i + 1])) / max(c[i - 5], 1e-6) - 1.0) * 100.0
    avg_up5_40, _ = _roll_mean_std(hi_5d_past, 40)

    up_ind = (ret1 > 0).astype(np.float64)
    up_frac20, _ = _roll_mean_std(up_ind, 20)

    feats = np.column_stack([
        np.clip(atr5_pct, 0.0, 25.0),
        np.clip(atr14_pct, 0.0, 25.0),
        np.clip(atr20_pct, 0.0, 25.0),
        np.clip(atr60_pct, 0.0, 25.0),
        np.clip(atr5_pct / np.maximum(atr20_pct, 0.2), 0.1, 5.0),
        np.clip(atr20_pct / np.maximum(atr60_pct, 0.2), 0.1, 5.0),
        np.clip(rng20_pct, 0.0, 25.0),
        np.clip(rng60_pct, 0.0, 25.0),
        np.clip(std5, 0.0, 20.0),
        np.clip(std20, 0.0, 20.0),
        np.clip(std60, 0.0, 20.0),
        np.clip(std5 / np.maximum(std20, 0.2), 0.1, 5.0),
        np.clip(skew20, -4.0, 4.0),
        np.clip(ret10, -80.0, 120.0),
        np.clip(ret20, -85.0, 150.0),
        np.clip(ret40, -90.0, 250.0),
        np.clip(mom_accel, -50.0, 50.0),
        np.clip(gap1, -20.0, 20.0),
        np.clip(intra_rev, -25.0, 25.0),
        np.clip(body_pct, 0.0, 1.0),
        np.clip(upper_wick, 0.0, 1.0),
        np.clip(wick_asym, -1.0, 1.0),
        np.clip(ret1_atr, -6.0, 6.0),
        np.clip(ret5_atr, -6.0, 6.0),
        np.clip(mfi10, -1.0, 1.0),
        np.clip(vol_trend, 0.0, 8.0),
        np.clip(dollar_vol20, 0.0, 30.0),
        np.clip(pos20, 0.0, 1.0),
        np.clip(pos60, 0.0, 1.0),
        d_h20 / 20.0,
        d_l20 / 20.0,
        np.clip(gap_ema50, -70.0, 100.0),
        np.clip(gap_ema100, -75.0, 150.0),
        np.clip(max_up20, 0.0, 40.0),
        np.clip(max_abs20, 0.0, 40.0),
        np.clip(avg_up5_40, 0.0, 30.0),
        np.clip(up_frac20, 0.0, 1.0),
        np.clip(mu20, -10.0, 10.0),
    ])
    return np.nan_to_num(feats, nan=0.0, posinf=0.0, neginf=0.0)


def _build_cross_sectional_features(days: np.ndarray, X1: np.ndarray) -> np.ndarray:
    """24 strictly same-day cross-sectional percentile ranks & breadth/volatility features (H3+)."""
    rank_cols = [0, 2, 3, 4, 5, 7, 9, 18, 19, 22, 23, 26, 44, 47, 50, 51]
    out = np.zeros((len(days), len(rank_cols) + 8), dtype=np.float64)
    uniq_days, inv = np.unique(days, return_inverse=True)

    for g in range(len(uniq_days)):
        m = np.where(inv == g)[0]
        cnt = len(m)
        if cnt < 2:
            out[m, : len(rank_cols)] = 0.5
            continue
        for j, col in enumerate(rank_cols):
            vals = X1[m, col]
            order = np.argsort(vals)
            ranks = np.empty(cnt, dtype=np.float64)
            ranks[order] = np.arange(cnt, dtype=np.float64) / float(cnt - 1)
            out[m, j] = ranks

        atr20_d = X1[m, 18]
        atr60_d = X1[m, 19]
        med_a20 = float(np.median(atr20_d))
        out[m, -8] = float(np.mean(X1[m, 0] <= -2.0))
        out[m, -7] = float(np.mean(X1[m, 7] <= 35.0))
        out[m, -6] = float(np.mean(X1[m, 2]))
        out[m, -5] = float(np.mean(X1[m, 47] < 0.0))
        out[m, -4] = med_a20
        out[m, -3] = float(np.median(atr60_d))
        out[m, -2] = float(np.quantile(atr20_d, 0.75))
        out[m, -1] = np.clip(atr20_d / max(med_a20, 0.25), 0.1, 6.0)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def build_features(ds: Dict[str, Any]) -> np.ndarray:
    X_base = np.asarray(ds["X_base"], dtype=np.float64)
    extra_by_sym = {s: _build_stock_extra_features(arr) for s, arr in ds["stocks"].items()}
    X_ext = np.vstack([extra_by_sym[s][int(i)] for s, i in zip(ds["sym"], ds["bar_idx"])])
    X1 = np.hstack([X_base, X_ext])
    X_cs = _build_cross_sectional_features(ds["day"], X1)
    return np.hstack([X1, X_cs])


def fit_and_predict(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    r_tr: np.ndarray,
    t_tr: np.ndarray,
    X_va: np.ndarray,
    seed: int = 42,
) -> np.ndarray:
    mdl = ExtraTreesClassifier(
        n_estimators=600,
        max_depth=5,
        min_samples_leaf=60,
        max_features="sqrt",
        n_jobs=-1,
        random_state=seed,
    )
    mdl.fit(X_tr, y_tr)
    return np.clip(mdl.predict_proba(X_va)[:, 1], 1e-4, 1.0 - 1e-4)


def main() -> None:
    eval_holdout = "--eval-holdout" in sys.argv
    t0 = time.perf_counter()
    ds = build_base_rows()
    X = build_features(ds)
    y = ds["y"]
    r_hi = ds["r_hi"]
    ts = ds["t"]
    folds, (tr_full, te_hold) = make_cv_and_holdout_splits(ts)

    fold_metrics: List[Dict[str, float]] = []
    for i, (tr, va) in enumerate(folds, 1):
        probs = fit_and_predict(X[tr], y[tr], r_hi[tr], ts[tr], X[va], seed=42)
        m = evaluate_predictions(y[va], probs, r_hi[va])
        fold_metrics.append(m)
        print(
            f"  [fold {i}] score={m['selection_score']:.4f} auc={m['roc_auc']:.4f} "
            f"pr={m['pr_auc']:.4f} top10={m['precision_top10_pct']:.2f}% "
            f"lift={m['lift_x']:.3f}x avg5d={m['avg_5d_hi_top10_pct']:.2f}% brier={m['brier']:.4f}"
        )

    cv = summarize_cv_metrics(fold_metrics)
    elapsed = time.perf_counter() - t0
    print(
        f"SUMMARY | features={X.shape[1]} | "
        f"cv_score={cv['selection_score']:.4f} | cv_auc={cv['roc_auc']:.4f} | "
        f"cv_pr={cv['pr_auc']:.4f} | cv_top10={cv['precision_top10_pct']:.2f}% | "
        f"cv_lift={cv['lift_x']:.3f}x | cv_avg5d={cv['avg_5d_hi_top10_pct']:.2f}% | "
        f"cv_brier={cv['brier']:.4f} | elapsed_s={elapsed:.1f}"
    )

    if eval_holdout:
        t_h = time.perf_counter()
        probs_h = fit_and_predict(X[tr_full], y[tr_full], r_hi[tr_full], ts[tr_full], X[te_hold], seed=42)
        mh = evaluate_predictions(y[te_hold], probs_h, r_hi[te_hold])
        print(
            f"HOLDOUT ({format_date(ts[te_hold[0]])}..{format_date(ts[te_hold[-1]])}, n={len(te_hold)}) | "
            f"hold_score={mh['selection_score']:.4f} | hold_auc={mh['roc_auc']:.4f} | "
            f"hold_pr={mh['pr_auc']:.4f} | hold_top10={mh['precision_top10_pct']:.2f}% | "
            f"hold_lift={mh['lift_x']:.3f}x | hold_avg5d={mh['avg_5d_hi_top10_pct']:.2f}% | "
            f"hold_brier={mh['brier']:.4f} | hold_s={time.perf_counter()-t_h:.1f}"
        )

        # Print top 10 live latest-day ranked setups in holdout window (diagnostic only)
        last_day = int(ds["day"][te_hold[-1]])
        last_m = np.where((ds["day"][te_hold] == last_day))[0]
        if len(last_m):
            order = last_m[np.argsort(probs_h[last_m])[::-1][:8]]
            print(f"\nTOP REBOUND PROBS ON {format_date(ts[te_hold[order[0]]])} (n={len(last_m)} washout candidates):")
            for k in order:
                g = te_hold[k]
                print(
                    f"  {ds['sym'][g]:14s} | p={probs_h[k]*100:5.1f}% | actual_5d_hi={r_hi[g]*100:+6.2f}% | hit={int(y[g])}"
                )


if __name__ == "__main__":
    main()

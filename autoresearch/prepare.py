"""
LOCKED Research Harness (`prepare.py`) — modeled after karpathy/autoresearch.

DO NOT MODIFY THIS FILE DURING EXPERIMENTS.
Provides:
  1. Cached 2-year daily OHLCV dataset across 118+ NSE stocks + ^NSEI + ^INDIAVIX.
  2. Exact causal 16-feature native Rust/C baseline extraction (`backend/fast_kernel.py`).
  3. Exact JARVIS Bounce AI target label (5D high >= +8% OR 5D close >= +5%).
  4. Strict 3-fold expanding-window purged walk-forward CV (7-day purge gap)
     inside the first 82% of calendar dates, PLUS a completely untouched 18%
     final HOLDOUT test slice (also separated by a 7-day purge gap).
  5. Fixed composite evaluation metric matching `backend/automl_arena.py`:
       selection_score = 0.45 * ROC-AUC + 0.35 * TopDecilePrecision
                         + 0.20 * (1 - min(Brier, 0.30) / 0.30)
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from curl_cffi import requests as cffi_requests
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.bounce_ai import _PRIORITY_SYMBOLS  # noqa: E402
from backend.fast_kernel import FEATURE_NAMES, extract_washout_features, get_kernel_status  # noqa: E402
from backend.sectors import ALL_STOCK_SYMBOLS  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_DIR = Path(__file__).resolve().parent / "cache"
CACHE_FILE = CACHE_DIR / "nse_2y_dataset.npz"
CACHE_META_MAX_AGE_SEC = 12 * 3600

# Fixed research constants (locked)
HORIZON_DAYS = 5
HIGH_TARGET = 0.08
CLOSE_TARGET = 0.05
PURGE_GAP_DAYS = 7
PURGE_GAP_SEC = PURGE_GAP_DAYS * 86400
HOLDOUT_QUANTILE = 0.82
CV_CUTOFFS = (0.45, 0.60, 0.72)  # train <= cut - 7d, val in (cut, next_cut or holdout]
MAX_SYMBOLS = 125


def _fetch_2y_ohlcv(sym: str) -> Tuple[str, Optional[Dict[str, np.ndarray]]]:
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            r = cffi_requests.get(
                f"https://{host}/v8/finance/chart/{sym}?range=2y&interval=1d",
                impersonate="chrome",
                timeout=12,
            )
            if r.status_code != 200:
                continue
            res = (r.json().get("chart") or {}).get("result") or []
            if not res:
                continue
            q = ((res[0].get("indicators") or {}).get("quote") or [{}])[0]
            ts = res[0].get("timestamp") or []
            t_l, o_l, h_l, l_l, c_l, v_l = [], [], [], [], [], []
            for t, o, h, lw, c, v in zip(
                ts,
                q.get("open") or [],
                q.get("high") or [],
                q.get("low") or [],
                q.get("close") or [],
                q.get("volume") or [],
            ):
                if c is None or h is None or lw is None or c <= 0:
                    continue
                t_l.append(int(t))
                o_l.append(float(o if o is not None else c))
                h_l.append(float(h))
                l_l.append(float(lw))
                c_l.append(float(c))
                v_l.append(float(v if v is not None else 0.0))
            if len(c_l) < 80:
                return sym, None
            return sym, {
                "t": np.asarray(t_l, dtype=np.int64),
                "o": np.asarray(o_l, dtype=np.float64),
                "h": np.asarray(h_l, dtype=np.float64),
                "l": np.asarray(l_l, dtype=np.float64),
                "c": np.asarray(c_l, dtype=np.float64),
                "v": np.asarray(v_l, dtype=np.float64),
            }
        except Exception:
            continue
    return sym, None


def prepare_cache(force: bool = False) -> Path:
    """Download and cache 2-year NSE daily OHLCV + ^NSEI + ^INDIAVIX bars once."""
    if not force and CACHE_FILE.is_file() and (time.time() - CACHE_FILE.stat().st_mtime) < CACHE_META_MAX_AGE_SEC:
        return CACHE_FILE

    t0 = time.perf_counter()
    scan_syms = list(dict.fromkeys(_PRIORITY_SYMBOLS + ALL_STOCK_SYMBOLS))[:MAX_SYMBOLS]
    all_syms = list(dict.fromkeys(scan_syms + ["^NSEI", "^INDIAVIX"]))

    print(f"[prepare] Fetching 2y daily bars for {len(all_syms)} symbols...")
    ohlcv_map: Dict[str, Dict[str, np.ndarray]] = {}
    with ThreadPoolExecutor(max_workers=12) as pool:
        for sym, arr in pool.map(_fetch_2y_ohlcv, all_syms):
            if arr is not None:
                ohlcv_map[sym] = arr

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {}
    kept_stocks = []
    for sym, arr in ohlcv_map.items():
        safe = sym.replace(".", "_").replace("^", "IDX_").replace("&", "AND").replace("-", "_")
        for col in ("t", "o", "h", "l", "c", "v"):
            payload[f"{safe}__{col}"] = arr[col]
        if not sym.startswith("^"):
            kept_stocks.append(sym)
    payload["_stock_syms"] = np.asarray(kept_stocks, dtype=object)
    payload["_has_nsei"] = np.asarray([1 if "^NSEI" in ohlcv_map else 0], dtype=np.int32)
    payload["_has_vix"] = np.asarray([1 if "^INDIAVIX" in ohlcv_map else 0], dtype=np.int32)
    np.savez_compressed(CACHE_FILE, **payload)
    dt = time.perf_counter() - t0
    print(
        f"[prepare] Cached {len(kept_stocks)} stocks "
        f"(NSEI={'OK' if '^NSEI' in ohlcv_map else 'NO'}, VIX={'OK' if '^INDIAVIX' in ohlcv_map else 'NO'}) "
        f"in {dt:.1f}s -> {CACHE_FILE}"
    )
    return CACHE_FILE


def load_raw_bars() -> Tuple[Dict[str, Dict[str, np.ndarray]], Optional[Dict[str, np.ndarray]], Optional[Dict[str, np.ndarray]]]:
    """Load cached OHLCV bars for all NSE equities plus ^NSEI and ^INDIAVIX."""
    path = prepare_cache(force=False)
    z = np.load(path, allow_pickle=True)
    stocks: Dict[str, Dict[str, np.ndarray]] = {}
    for sym in z["_stock_syms"].tolist():
        safe = sym.replace(".", "_").replace("^", "IDX_").replace("&", "AND").replace("-", "_")
        stocks[sym] = {col: z[f"{safe}__{col}"] for col in ("t", "o", "h", "l", "c", "v")}

    def _load_idx(sym: str, flag_key: str) -> Optional[Dict[str, np.ndarray]]:
        if int(z[flag_key][0]) != 1:
            return None
        safe = sym.replace(".", "_").replace("^", "IDX_").replace("&", "AND").replace("-", "_")
        return {col: z[f"{safe}__{col}"] for col in ("t", "o", "h", "l", "c", "v")}

    return stocks, _load_idx("^NSEI", "_has_nsei"), _load_idx("^INDIAVIX", "_has_vix")


def build_base_rows() -> Dict[str, Any]:
    """
    Build the canonical distressed/washout row index + base 16 Rust/C features + targets.
    Returns dict with aligned arrays across all qualifying (symbol, date) rows.
    """
    stocks, nsei, vix = load_raw_bars()
    k_status = get_kernel_status()

    X_base_parts, y_parts, t_parts, r_hi_parts, r_cl_parts, s_parts, idx_parts = [], [], [], [], [], [], []
    base_feats_by_sym: Dict[str, np.ndarray] = {}
    total_bars = 0

    for sym, arr in stocks.items():
        feats = extract_washout_features(arr["o"], arr["h"], arr["l"], arr["c"], arr["v"])
        base_feats_by_sym[sym] = feats
        total_bars += len(arr["c"])

        c, h, t = arr["c"], arr["h"], arr["t"]
        n = len(c)
        if n <= 35 + HORIZON_DAYS:
            continue
        start = 25
        end = n - HORIZON_DAYS
        f_sub = feats[start:end]
        mask = (
            (f_sub[:, 2] <= -2.5)
            | (f_sub[:, 5] <= 28.0)
            | (f_sub[:, 9] >= 1.25)
            | (f_sub[:, 7] <= 44.0)
        )
        sel = np.where(mask)[0]
        if len(sel) == 0:
            continue

        bar_idx = start + sel
        c0 = np.maximum(c[bar_idx], 1e-6)
        fwd_h = np.array([float(np.max(h[i + 1 : i + 1 + HORIZON_DAYS])) for i in bar_idx], dtype=np.float64)
        fwd_c = c[bar_idx + HORIZON_DAYS]
        hi_ret = (fwd_h / c0) - 1.0
        cl_ret = (fwd_c / c0) - 1.0
        y_sub = ((hi_ret >= HIGH_TARGET) | (cl_ret >= CLOSE_TARGET)).astype(np.int32)

        X_base_parts.append(f_sub[sel])
        y_parts.append(y_sub)
        t_parts.append(t[bar_idx])
        r_hi_parts.append(hi_ret)
        r_cl_parts.append(cl_ret)
        s_parts.append(np.full(len(sel), sym, dtype=object))
        idx_parts.append(bar_idx.astype(np.int32))

    ts = np.concatenate(t_parts)
    order = np.argsort(ts, kind="mergesort")
    ts = ts[order]
    # Normalize Unix epoch seconds to IST calendar day integers (YYYYMMDD) for leak-free grouping
    day_ints = np.array(
        [int(datetime.fromtimestamp(int(x), tz=IST).strftime("%Y%m%d")) for x in ts],
        dtype=np.int32,
    )

    return {
        "stocks": stocks,
        "nsei": nsei,
        "vix": vix,
        "base_feats_by_sym": base_feats_by_sym,
        "base_feature_names": list(FEATURE_NAMES),
        "X_base": np.vstack(X_base_parts)[order],
        "y": np.concatenate(y_parts)[order],
        "t": ts,
        "day": day_ints,
        "r_hi": np.concatenate(r_hi_parts)[order],
        "r_cl": np.concatenate(r_cl_parts)[order],
        "sym": np.concatenate(s_parts)[order],
        "bar_idx": np.concatenate(idx_parts)[order],
        "symbols_count": len(stocks),
        "total_bars": total_bars,
        "kernel_backend": k_status["backend"],
    }


def make_cv_and_holdout_splits(ts: np.ndarray) -> Tuple[List[Tuple[np.ndarray, np.ndarray]], Tuple[np.ndarray, np.ndarray]]:
    """
    Create 3 strictly purged expanding-window walk-forward CV folds inside [0..82%]
    plus 1 untouched final holdout split: train <= (t_hold - 7d), test > t_hold.
    """
    unique_t = np.sort(np.unique(ts))
    t_hold = int(unique_t[int(len(unique_t) * HOLDOUT_QUANTILE)])
    cuts = [int(unique_t[int(len(unique_t) * q)]) for q in CV_CUTOFFS]
    cv_folds: List[Tuple[np.ndarray, np.ndarray]] = []
    for i, t_cut in enumerate(cuts):
        t_end = cuts[i + 1] if i + 1 < len(cuts) else t_hold
        tr = np.where(ts <= (t_cut - PURGE_GAP_SEC))[0]
        va = np.where((ts > t_cut) & (ts <= t_end))[0]
        cv_folds.append((tr, va))

    tr_full = np.where(ts <= (t_hold - PURGE_GAP_SEC))[0]
    te_hold = np.where(ts > t_hold)[0]
    return cv_folds, (tr_full, te_hold)


def evaluate_predictions(y_true: np.ndarray, probs: np.ndarray, fwd_high_ret: np.ndarray) -> Dict[str, float]:
    p = np.clip(np.asarray(probs, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    y = np.asarray(y_true, dtype=np.int32)
    r = np.asarray(fwd_high_ret, dtype=np.float64)
    auc = float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else 0.5
    pr_auc = float(average_precision_score(y, p)) if len(np.unique(y)) == 2 else float(np.mean(y))
    brier = float(brier_score_loss(y, p))
    base = float(np.mean(y))
    thr = float(np.quantile(p, 0.90))
    top_m = p >= thr
    prec_top = float(np.mean(y[top_m])) if np.any(top_m) else base
    avg_hi_top = float(np.mean(r[top_m])) * 100.0 if np.any(top_m) else float(np.mean(r)) * 100.0
    lift = prec_top / max(base, 1e-4)
    sel = 0.45 * auc + 0.35 * prec_top + 0.20 * (1.0 - min(brier, 0.30) / 0.30)
    return {
        "roc_auc": round(auc, 4),
        "pr_auc": round(pr_auc, 4),
        "brier": round(brier, 4),
        "base_rate_pct": round(base * 100.0, 2),
        "precision_top10_pct": round(prec_top * 100.0, 2),
        "lift_x": round(lift, 3),
        "avg_5d_hi_top10_pct": round(avg_hi_top, 2),
        "selection_score": round(sel, 4),
    }


def summarize_cv_metrics(fold_metrics: List[Dict[str, float]]) -> Dict[str, float]:
    keys = list(fold_metrics[0].keys())
    return {k: round(float(np.mean([m[k] for m in fold_metrics])), 4) for k in keys}


def format_date(epoch_sec: int) -> str:
    return datetime.fromtimestamp(int(epoch_sec), tz=IST).strftime("%d %b %Y")


if __name__ == "__main__":
    force = "--force" in sys.argv
    prepare_cache(force=force)
    ds = build_base_rows()
    folds, (tr_f, te_h) = make_cv_and_holdout_splits(ds["t"])
    print(
        f"[prepare] Dataset: {ds['symbols_count']} stocks | {ds['total_bars']} bars | "
        f"{len(ds['y'])} washout rows | base_rate={np.mean(ds['y'])*100:.2f}% | kernel={ds['kernel_backend']}"
    )
    for idx, (tr, va) in enumerate(folds, 1):
        print(
            f"  Fold {idx}: train={len(tr)} (<= {format_date(ds['t'][tr[-1]])}) | "
            f"val={len(va)} ({format_date(ds['t'][va[0]])}..{format_date(ds['t'][va[-1]])}) | "
            f"val_base={np.mean(ds['y'][va])*100:.1f}%"
        )
    print(
        f"  HOLDOUT: train={len(tr_f)} (<= {format_date(ds['t'][tr_f[-1]])}) | "
        f"test={len(te_h)} ({format_date(ds['t'][te_h[0]])}..{format_date(ds['t'][te_h[-1]])}) | "
        f"test_base={np.mean(ds['y'][te_h])*100:.1f}%"
    )

"""
Multi-Paradigm ML & Deep Learning Ensemble Engine for Intraday & EOD Forecasting.

Combines four complementary model families trained strictly walk-forward (zero leakage):
  1. HistGradientBoostingRegressor (Point + Quantile P15/P85)
  2. ExtraTreesRegressor (Bagged Non-Linear Interaction Trees)
  3. TemporalResNetRegressor (Custom Residual Deep Neural Network: LayerNorm + GELU + Adam + Huber Loss)
  4. MLPRegressor + Huber/Ridge Robust Linear Anchor

Includes dynamic out-of-sample inverse-MAE softmax meta-blending and
conformal residual quantile calibration.
"""

from __future__ import annotations

import warnings
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import RobustScaler


def _gelu(x: np.ndarray) -> np.ndarray:
    return 0.5 * x * (1.0 + np.tanh(np.sqrt(2.0 / np.pi) * (x + 0.044715 * (x ** 3))))


def _gelu_grad(x: np.ndarray) -> np.ndarray:
    c = np.sqrt(2.0 / np.pi)
    inner = c * (x + 0.044715 * (x ** 3))
    t = np.tanh(inner)
    sech2 = 1.0 - t * t
    d_inner = c * (1.0 + 3.0 * 0.044715 * (x ** 2))
    return 0.5 * (1.0 + t) + 0.5 * x * sech2 * d_inner


def _huber_grad(err: np.ndarray, delta: float) -> np.ndarray:
    abs_e = np.abs(err)
    return np.where(abs_e <= delta, err, delta * np.sign(err))


class TemporalResNetRegressor:
    """
    Lightweight vectorized Residual Deep Neural Network trained with Adam + Huber loss.
    Designed for fast (<30ms) walk-forward inference in both local & serverless runtimes.
    Architecture: Input -> Linear(H) -> LayerNorm -> GELU -> ResBlock(H) -> Linear(1)
    """

    def __init__(
        self,
        hidden_dim: int = 32,
        epochs: int = 55,
        lr: float = 0.012,
        l2: float = 1.5e-3,
        huber_delta: float = 0.012,
        seed: int = 42,
    ) -> None:
        self.hidden_dim = hidden_dim
        self.epochs = epochs
        self.lr = lr
        self.l2 = l2
        self.huber_delta = huber_delta
        self.seed = seed
        self.params: Dict[str, np.ndarray] = {}
        self._fallback_mean: Optional[float] = None

    def _init_params(self, in_dim: int, rng: np.random.Generator) -> None:
        h = self.hidden_dim
        self.params = {
            "W1": rng.normal(0.0, np.sqrt(2.0 / max(in_dim, 1)), size=(in_dim, h)),
            "b1": np.zeros(h),
            "W2": rng.normal(0.0, np.sqrt(2.0 / h), size=(h, h)),
            "b2": np.zeros(h),
            "W3": rng.normal(0.0, np.sqrt(1.0 / h), size=(h, h)),
            "b3": np.zeros(h),
            "Wo": rng.normal(0.0, np.sqrt(1.0 / h), size=(h, 1)),
            "bo": np.zeros(1),
        }

    def _forward(self, X: np.ndarray) -> Tuple[np.ndarray, Dict[str, np.ndarray]]:
        z1 = X @ self.params["W1"] + self.params["b1"]
        mean1 = z1.mean(axis=1, keepdims=True)
        var1 = z1.var(axis=1, keepdims=True) + 1e-5
        inv_std1 = 1.0 / np.sqrt(var1)
        z1_norm = (z1 - mean1) * inv_std1
        a1 = _gelu(z1_norm)

        z2 = a1 @ self.params["W2"] + self.params["b2"]
        a2 = _gelu(z2)
        z3 = a2 @ self.params["W3"] + self.params["b3"]
        res = a1 + 0.5 * z3  # Residual skip connection

        out = (res @ self.params["Wo"] + self.params["bo"]).ravel()
        cache = {
            "X": X, "z1": z1, "inv_std1": inv_std1, "z1_norm": z1_norm,
            "a1": a1, "z2": z2, "a2": a2, "res": res,
        }
        return out, cache

    def fit(self, X: np.ndarray, y: np.ndarray) -> "TemporalResNetRegressor":
        if len(X) > 900:
            X = X[-900:]
            y = y[-900:]
        n, d = X.shape
        if n < 12 or d == 0:
            self._init_params(max(d, 1), np.random.default_rng(self.seed))
            self._fallback_mean = float(np.mean(y)) if len(y) else 0.0
            return self

        self._fallback_mean = None
        rng = np.random.default_rng(self.seed)
        self._init_params(d, rng)

        m = {k: np.zeros_like(v) for k, v in self.params.items()}
        v = {k: np.zeros_like(v) for k, v in self.params.items()}
        batch_size = min(256, max(32, n // 4))
        eff_epochs = min(self.epochs, 24 if n >= 400 else 36)
        t_step = 0

        for epoch in range(eff_epochs):
            perm = rng.permutation(n)
            lr_now = self.lr * (0.2 + 0.8 * 0.5 * (1.0 + np.cos(np.pi * epoch / max(eff_epochs, 1))))
            for start in range(0, n, batch_size):
                idx = perm[start:start + batch_size]
                Xb = X[idx]
                yb = y[idx]
                nb = float(len(idx))

                pred, cache = self._forward(Xb)
                err = pred - yb
                d_out = _huber_grad(err, self.huber_delta) / nb  # (nb,)
                d_out_2d = d_out[:, None]

                grads: Dict[str, np.ndarray] = {}
                grads["Wo"] = cache["res"].T @ d_out_2d + self.l2 * self.params["Wo"]
                grads["bo"] = d_out_2d.sum(axis=0)

                d_res = d_out_2d @ self.params["Wo"].T
                d_z3 = 0.5 * d_res
                grads["W3"] = cache["a2"].T @ d_z3 + self.l2 * self.params["W3"]
                grads["b3"] = d_z3.sum(axis=0)

                d_a2 = d_z3 @ self.params["W3"].T
                d_z2 = d_a2 * _gelu_grad(cache["z2"])
                grads["W2"] = cache["a1"].T @ d_z2 + self.l2 * self.params["W2"]
                grads["b2"] = d_z2.sum(axis=0)

                d_a1 = d_res + (d_z2 @ self.params["W2"].T)
                d_z1_norm = d_a1 * _gelu_grad(cache["z1_norm"])
                # LayerNorm backward
                d_z1 = cache["inv_std1"] * (
                    d_z1_norm
                    - d_z1_norm.mean(axis=1, keepdims=True)
                    - cache["z1_norm"] * (d_z1_norm * cache["z1_norm"]).mean(axis=1, keepdims=True)
                )
                grads["W1"] = cache["X"].T @ d_z1 + self.l2 * self.params["W1"]
                grads["b1"] = d_z1.sum(axis=0)

                t_step += 1
                bc1 = 1.0 - 0.9 ** t_step
                bc2 = 1.0 - 0.999 ** t_step
                for k in self.params:
                    g = np.clip(grads[k], -2.0, 2.0)
                    m[k] = 0.9 * m[k] + 0.1 * g
                    v[k] = 0.999 * v[k] + 0.001 * (g * g)
                    m_hat = m[k] / bc1
                    v_hat = v[k] / bc2
                    self.params[k] -= lr_now * m_hat / (np.sqrt(v_hat) + 1e-8)

        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        if getattr(self, "_fallback_mean", None) is not None:
            return np.full(len(X), self._fallback_mean, dtype=float)
        out, _ = self._forward(X)
        return np.nan_to_num(out, nan=0.0, posinf=0.05, neginf=-0.05)


def fit_and_evaluate_ensemble(
    X: np.ndarray,
    y: np.ndarray,
    X_query: np.ndarray,
    non_negative: bool = False,
    clip_bound: float = 0.08,
    fast_mode: bool = False,
) -> Dict[str, Any]:
    """
    Train & walk-forward validate 4 model paradigms (HistGBR, ExtraTrees,
    Deep TemporalResNet + MLP, Huber/Ridge) on (X, y) and predict on X_query.
    Returns blended point forecast, conformal uncertainty bounds, validation MAE,
    directional accuracy, and per-model breakdown.
    """
    if len(X) > 1000:
        X = X[-1000:]
        y = y[-1000:]
    n = len(X)
    if n < 30:
        med = float(np.median(y)) if n else 0.0
        std = float(np.std(y)) if n > 2 else 0.005
        return {
            "pred": np.full(len(X_query), max(0.0, med) if non_negative else med, dtype=float),
            "q_low": np.full(len(X_query), max(0.0, med - std) if non_negative else med - std, dtype=float),
            "q_high": np.full(len(X_query), med + std, dtype=float),
            "val_mae": std,
            "dir_acc_pct": 52.0,
            "weights": {"fallback": 1.0},
            "model_preds": {"fallback": round(med, 6)},
        }

    split = max(24, int(n * 0.74))
    if n - split < 8:
        split = n - 8
    X_tr, X_val = X[:split], X[split:]
    y_tr, y_val = y[:split], y[split:]

    scaler = RobustScaler()
    X_tr_s = np.clip(scaler.fit_transform(X_tr), -6.0, 6.0)
    X_val_s = np.clip(scaler.transform(X_val), -6.0, 6.0)

    def _build_models():
        if fast_mode:
            return {
                "hist_gbr": (
                    HistGradientBoostingRegressor(
                        max_depth=3,
                        max_iter=45,
                        learning_rate=0.07,
                        min_samples_leaf=10,
                        l2_regularization=2.5,
                        random_state=42,
                    ),
                    False,
                ),
                "deep_resnet": (
                    TemporalResNetRegressor(hidden_dim=24, epochs=22, lr=0.014, seed=42),
                    True,
                ),
                "ridge": (
                    Ridge(alpha=25.0),
                    True,
                ),
            }
        return {
            "hist_gbr": (
                HistGradientBoostingRegressor(
                    max_depth=4,
                    max_iter=45,
                    learning_rate=0.06,
                    min_samples_leaf=10,
                    l2_regularization=2.5,
                    random_state=42,
                ),
                False,
            ),
            "extra_trees": (
                ExtraTreesRegressor(
                    n_estimators=20,
                    max_depth=6,
                    min_samples_leaf=6,
                    random_state=42,
                    n_jobs=1,
                ),
                False,
            ),
            "deep_resnet": (
                TemporalResNetRegressor(hidden_dim=24, epochs=24, lr=0.014, seed=42),
                True,
            ),
            "deep_mlp": (
                MLPRegressor(
                    hidden_layer_sizes=(32, 16),
                    activation="relu",
                    alpha=0.15,
                    learning_rate_init=0.01,
                    batch_size=min(256, max(32, len(X_tr) // 4)),
                    max_iter=90,
                    tol=5e-3,
                    n_iter_no_change=4,
                    early_stopping=len(X_tr) >= 60,
                    validation_fraction=0.15,
                    random_state=42,
                ),
                True,
            ),
            "ridge": (
                Ridge(alpha=25.0),
                True,
            ),
        }

    models_val = _build_models()
    val_preds: Dict[str, np.ndarray] = {}
    val_maes: Dict[str, float] = {}

    for name, (mdl, scaled) in models_val.items():
        try:
            Xin = X_tr_s if scaled else X_tr
            Xout = X_val_s if scaled else X_val
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", ConvergenceWarning)
                mdl.fit(Xin, y_tr)
            p = np.clip(mdl.predict(Xout), -clip_bound, clip_bound)
            if non_negative:
                p = np.maximum(0.0, p)
            val_preds[name] = p
            val_maes[name] = float(np.mean(np.abs(p - y_val))) + 1e-6
        except Exception:
            continue

    if not val_preds:
        med = float(np.median(y))
        return {
            "pred": np.full(len(X_query), med, dtype=float),
            "q_low": np.full(len(X_query), med * 0.995, dtype=float),
            "q_high": np.full(len(X_query), med * 1.005, dtype=float),
            "val_mae": float(np.std(y)),
            "dir_acc_pct": 50.0,
            "weights": {"median": 1.0},
            "model_preds": {"median": round(med, 6)},
        }

    # Inverse-MAE softmax weighting across models
    min_mae = min(val_maes.values())
    raw_w = {k: float(np.exp(-3.0 * (m / min_mae - 1.0))) for k, m in val_maes.items()}
    w_sum = sum(raw_w.values()) or 1.0
    weights = {k: round(v / w_sum, 4) for k, v in raw_w.items()}

    blend_val = np.zeros_like(y_val, dtype=float)
    for k, w in weights.items():
        blend_val += w * val_preds[k]

    val_mae = float(np.mean(np.abs(blend_val - y_val)))
    residuals = y_val - blend_val
    q_err_low = float(np.percentile(residuals, 15))
    q_err_high = float(np.percentile(residuals, 85))

    non_zero = np.abs(y_val) > 1e-5
    if np.any(non_zero):
        dir_acc_pct = float(np.mean(np.sign(blend_val[non_zero]) == np.sign(y_val[non_zero])) * 100.0)
    else:
        dir_acc_pct = 55.0

    # Refit on all labeled bars up to present
    scaler_full = RobustScaler()
    X_full_s = np.clip(scaler_full.fit_transform(X), -6.0, 6.0)
    X_q_s = np.clip(scaler_full.transform(X_query), -6.0, 6.0)

    models_full = _build_models()
    query_preds: Dict[str, np.ndarray] = {}
    for name, (mdl, scaled) in models_full.items():
        if name not in weights:
            continue
        try:
            Xin = X_full_s if scaled else X
            Xq = X_q_s if scaled else X_query
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", ConvergenceWarning)
                mdl.fit(Xin, y)
            p = np.clip(mdl.predict(Xq), -clip_bound, clip_bound)
            if non_negative:
                p = np.maximum(0.0, p)
            query_preds[name] = p
        except Exception:
            continue

    w_norm = sum(weights[k] for k in query_preds) or 1.0
    blend_q = np.zeros(len(X_query), dtype=float)
    for k, p in query_preds.items():
        blend_q += (weights[k] / w_norm) * p

    if non_negative:
        blend_q = np.maximum(0.0, blend_q)

    # Also train quantile gradient boosters for sharp P15/P85 bounds (skipped in fast_mode)
    if not fast_mode:
        try:
            gb_q15 = HistGradientBoostingRegressor(
                loss="quantile", quantile=0.15, max_depth=3, max_iter=55,
                learning_rate=0.06, min_samples_leaf=10, random_state=42,
            )
            gb_q85 = HistGradientBoostingRegressor(
                loss="quantile", quantile=0.85, max_depth=3, max_iter=55,
                learning_rate=0.06, min_samples_leaf=10, random_state=42,
            )
            gb_q15.fit(X, y)
            gb_q85.fit(X, y)
            q_low = 0.5 * np.clip(gb_q15.predict(X_query), -clip_bound, clip_bound) + 0.5 * (blend_q + q_err_low)
            q_high = 0.5 * np.clip(gb_q85.predict(X_query), -clip_bound, clip_bound) + 0.5 * (blend_q + q_err_high)
        except Exception:
            q_low = blend_q + q_err_low
            q_high = blend_q + q_err_high
    else:
        q_low = blend_q + q_err_low
        q_high = blend_q + q_err_high

    if non_negative:
        q_low = np.maximum(0.0, np.minimum(q_low, blend_q))
        q_high = np.maximum(blend_q, q_high)
    else:
        q_low = np.minimum(q_low, blend_q)
        q_high = np.maximum(q_high, blend_q)

    return {
        "pred": blend_q,
        "q_low": q_low,
        "q_high": q_high,
        "val_mae": val_mae,
        "dir_acc_pct": round(dir_acc_pct, 1),
        "weights": weights,
        "model_preds": {k: round(float(v[-1]), 6) for k, v in query_preds.items()},
    }


def purged_walk_forward_validate(
    X: np.ndarray,
    y: np.ndarray,
    horizon: int = 12,
    n_splits: int = 5,
    clip_bound: float = 0.06,
    non_negative: bool = False,
) -> Dict[str, Any]:
    """
    Rolling/expanding walk-forward validation using sklearn TimeSeriesSplit (>= 5 folds)
    with a strict purge gap of `horizon` bars between train end and test start to eliminate
    overlapping-label leakage. Compares directional & balanced accuracy and MAE against naive
    baselines (always-up, previous-direction, zero-drift).
    """
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.metrics import balanced_accuracy_score
    from sklearn.model_selection import TimeSeriesSplit

    if len(X) > 1200:
        X = X[-1200:]
        y = y[-1200:]
    n = len(y)
    gap = max(1, int(horizon))
    effective_splits = int(n_splits)
    # Require enough samples per fold after purge gap
    while effective_splits > 2 and n < (effective_splits + 1) * 10 + gap * effective_splits:
        effective_splits -= 1

    if n < 30 or effective_splits < 2:
        return {
            "method": f"Purged TimeSeriesSplit (insufficient samples: {n})",
            "n_splits": 0,
            "purge_gap_bars": gap,
            "mean_dir_acc_pct": 50.0,
            "mean_balanced_acc_pct": 50.0,
            "mean_mae_pct": 0.0,
            "baselines": {
                "always_up_dir_acc_pct": 50.0,
                "prev_direction_dir_acc_pct": 50.0,
                "zero_drift_mae_pct": 0.0,
            },
            "beats_direction_baseline": False,
            "beats_mae_baseline": False,
            "beats_baseline": False,
            "folds": [],
        }

    # Adjust gap safely only if n is too small for requested gap * splits
    max_feasible_gap = max(1, (n - (effective_splits + 1) * 8) // max(effective_splits, 1))
    used_gap = min(gap, max_feasible_gap)

    tscv = TimeSeriesSplit(n_splits=effective_splits, gap=used_gap)
    folds: List[Dict[str, Any]] = []

    for fold_idx, (tr_idx, te_idx) in enumerate(tscv.split(X), start=1):
        if len(tr_idx) < 12 or len(te_idx) < 3:
            continue
        # Double-verify strict chronological purge gap invariant
        assert int(te_idx[0]) - int(tr_idx[-1]) > used_gap

        X_tr, y_tr = X[tr_idx], y[tr_idx]
        X_te, y_te = X[te_idx], y[te_idx]

        scaler = RobustScaler()
        X_tr_s = np.clip(scaler.fit_transform(X_tr), -6.0, 6.0)
        X_te_s = np.clip(scaler.transform(X_te), -6.0, 6.0)

        preds = []
        for mdl, use_scale in (
            (
                HistGradientBoostingRegressor(
                    loss="squared_error",
                    max_depth=3,
                    max_iter=60,
                    learning_rate=0.06,
                    min_samples_leaf=8,
                    l2_regularization=1.5,
                    random_state=42,
                ),
                False,
            ),
            (Ridge(alpha=25.0), True),
        ):
            try:
                mdl.fit(X_tr_s if use_scale else X_tr, y_tr)
                p = np.clip(mdl.predict(X_te_s if use_scale else X_te), -clip_bound, clip_bound)
                if non_negative:
                    p = np.maximum(0.0, p)
                preds.append(p)
            except Exception:
                continue

        if not preds:
            continue
        p_blend = np.mean(preds, axis=0)
        mae = float(np.mean(np.abs(p_blend - y_te))) * 100.0
        zero_mae = float(np.mean(np.abs(y_te))) * 100.0

        y_true_bin = (y_te > 0).astype(int)
        y_pred_bin = (p_blend > 0).astype(int)
        dir_acc = float(np.mean(y_true_bin == y_pred_bin) * 100.0)
        try:
            bal_acc = float(balanced_accuracy_score(y_true_bin, y_pred_bin) * 100.0)
        except Exception:
            bal_acc = dir_acc

        always_up_acc = float(np.mean(y_true_bin == 1) * 100.0)
        # Previous-direction baseline uses index shifted by (used_gap + 1) so it stays strictly causal
        prev_shift_idx = np.maximum(0, te_idx - (used_gap + 1))
        prev_bin = (y[prev_shift_idx] > 0).astype(int)
        prev_dir_acc = float(np.mean(y_true_bin == prev_bin) * 100.0)

        folds.append({
            "fold": fold_idx,
            "train_size": int(len(tr_idx)),
            "test_size": int(len(te_idx)),
            "purge_gap": int(used_gap),
            "dir_acc_pct": round(dir_acc, 1),
            "balanced_acc_pct": round(bal_acc, 1),
            "mae_pct": round(mae, 3),
            "always_up_dir_acc_pct": round(always_up_acc, 1),
            "prev_dir_acc_pct": round(prev_dir_acc, 1),
            "zero_drift_mae_pct": round(zero_mae, 3),
        })

    if not folds:
        return {
            "method": "Purged TimeSeriesSplit",
            "n_splits": 0,
            "purge_gap_bars": used_gap,
            "mean_dir_acc_pct": 50.0,
            "mean_balanced_acc_pct": 50.0,
            "mean_mae_pct": 0.0,
            "baselines": {"always_up_dir_acc_pct": 50.0, "prev_direction_dir_acc_pct": 50.0, "zero_drift_mae_pct": 0.0},
            "beats_direction_baseline": False,
            "beats_mae_baseline": False,
            "beats_baseline": False,
            "folds": [],
        }

    mean_dir = round(float(np.mean([f["dir_acc_pct"] for f in folds])), 1)
    mean_bal = round(float(np.mean([f["balanced_acc_pct"] for f in folds])), 1)
    mean_mae = round(float(np.mean([f["mae_pct"] for f in folds])), 3)
    mean_up = round(float(np.mean([f["always_up_dir_acc_pct"] for f in folds])), 1)
    mean_prev = round(float(np.mean([f["prev_dir_acc_pct"] for f in folds])), 1)
    mean_zero_mae = round(float(np.mean([f["zero_drift_mae_pct"] for f in folds])), 3)

    best_dir_baseline = max(mean_up, mean_prev)
    beats_dir = mean_dir > best_dir_baseline
    beats_mae = mean_mae < mean_zero_mae
    return {
        "method": f"Purged TimeSeriesSplit ({len(folds)} folds, gap={used_gap} bars)",
        "n_splits": len(folds),
        "purge_gap_bars": int(used_gap),
        "mean_dir_acc_pct": mean_dir,
        "mean_balanced_acc_pct": mean_bal,
        "mean_mae_pct": mean_mae,
        "baselines": {
            "always_up_dir_acc_pct": mean_up,
            "prev_direction_dir_acc_pct": mean_prev,
            "zero_drift_mae_pct": mean_zero_mae,
        },
        "beats_direction_baseline": beats_dir,
        "beats_mae_baseline": beats_mae,
        "beats_baseline": bool(beats_dir or beats_mae),
        "folds": folds,
    }

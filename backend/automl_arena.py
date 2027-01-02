"""
AutoML Algorithm Arena & Daily Self-Improving Training Pipeline (`automl_arena.py`).

Trains 9 distinct ML / Deep Learning classifiers + a Top-3 OOS Meta-Ensemble on
strictly causal, purged walk-forward splits (7-day purge gap) across live 1-year
NSE OHLCV data extracted via `backend/fast_kernel.py`:
  1. HistGradientBoosting (sklearn histogram boosted trees)
  2. GradientBoosting (classical residual boosting)
  3. RandomForest (bagged deep decision trees)
  4. ExtraTrees (extremely randomized trees)
  5. LogisticRegression (L2 regularized linear baseline)
  6. MLP Neural Net (sklearn feed-forward neural net)
  7. PyTorch ResNet (real `torch.nn.Module` Residual Net + LayerNorm + SiLU + AdamW)
  8. SVC (RBF kernel support vector classifier with Platt probability calibration)
  9. AdaBoost (boosted shallow decision stumps)
  10. Top-3 Meta-Ensemble (equal-weight blend of top 3 OOS single algorithms)

Selects the Champion purely by data using a composite out-of-sample metric:
  score = 0.45 * ROC-AUC + 0.35 * TopDecilePrecision + 0.20 * (1 - min(Brier, 0.30)/0.30)

Persists leaderboard, champion model artifact, and daily run history to `data/`
(falling back cleanly to `/tmp` on read-only serverless hosts). Includes a
Champion-Challenger gate and an opt-in weekday post-market (16:15 IST) daemon thread.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import (
    AdaBoostClassifier,
    ExtraTreesClassifier,
    GradientBoostingClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

from .bounce_ai import _PRIORITY_SYMBOLS, _build_supervised_dataset, _fetch_1y_ohlcv
from .db import get_db_health, load_automl_history, load_latest_automl_run, record_automl_run
from .fast_kernel import FEATURE_NAMES
from .sectors import ALL_STOCK_SYMBOLS

IST = timezone(timedelta(hours=5, minutes=30))

try:
    import torch
    import torch.nn as nn
    HAS_TORCH = True
except Exception:
    HAS_TORCH = False

_BASE_DIR = Path(os.environ.get("AUTOML_DATA_DIR") or (Path("/tmp/jarvis_automl") if os.environ.get("VERCEL") else Path(__file__).resolve().parent.parent / "data"))
_REGISTRY_PATH = _BASE_DIR / "automl_registry.json"
_CHAMPION_PATH = _BASE_DIR / "automl_champion.joblib"
_RUN_LOCK = threading.Lock()
_SCHEDULER_STARTED = False
_SCHEDULER_STATE: Dict[str, Any] = {
    "enabled": False,
    "schedule": "Weekdays 16:15 IST (post-NSE close)",
    "last_auto_check_ist": None,
    "last_auto_run_date": None,
    "last_status": "idle",
}
_POOL = ThreadPoolExecutor(max_workers=12)


class _TorchTabularResNet:
    """Sklearn-compatible PyTorch Residual Network wrapper (pickle-free state dict)."""

    def __init__(self, in_dim: int = 16, hidden: int = 48, epochs: int = 18, lr: float = 2e-3, seed: int = 42) -> None:
        self.in_dim = in_dim
        self.hidden = hidden
        self.epochs = epochs
        self.lr = lr
        self.seed = seed
        self.state_dict_cpu: Optional[Dict[str, Any]] = None
        self.pos_weight_val: float = 1.0

    def _build(self) -> Any:
        h = self.hidden
        d = self.in_dim

        class _Net(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.inp = nn.Sequential(nn.Linear(d, h), nn.LayerNorm(h), nn.SiLU(), nn.Dropout(0.15))
                self.block = nn.Sequential(
                    nn.Linear(h, h),
                    nn.LayerNorm(h),
                    nn.SiLU(),
                    nn.Dropout(0.15),
                    nn.Linear(h, h),
                    nn.LayerNorm(h),
                )
                self.act = nn.SiLU()
                self.head = nn.Linear(h, 1)

            def forward(self, x: Any) -> Any:
                z = self.inp(x)
                z = self.act(z + 0.5 * self.block(z))
                return self.head(z).squeeze(-1)

        return _Net()

    def fit(self, X: np.ndarray, y: np.ndarray) -> "_TorchTabularResNet":
        torch.manual_seed(self.seed)
        self.in_dim = int(X.shape[1])
        pos = max(1.0, float(np.sum(y == 1)))
        neg = max(1.0, float(np.sum(y == 0)))
        self.pos_weight_val = float(min(3.5, neg / pos))

        net = self._build()
        opt = torch.optim.AdamW(net.parameters(), lr=self.lr, weight_decay=2e-2)
        crit = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(self.pos_weight_val, dtype=torch.float32))

        xt = torch.tensor(X, dtype=torch.float32)
        yt = torch.tensor(y.astype(np.float32), dtype=torch.float32)
        n = len(X)
        bs = 256
        net.train()
        for _ in range(self.epochs):
            perm = torch.randperm(n)
            for s in range(0, n, bs):
                idx = perm[s:s + bs]
                opt.zero_grad()
                loss = crit(net(xt[idx]), yt[idx])
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
                opt.step()

        self.state_dict_cpu = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        net = self._build()
        if self.state_dict_cpu is not None:
            net.load_state_dict(self.state_dict_cpu)
        net.eval()
        with torch.no_grad():
            logits = net(torch.tensor(X, dtype=torch.float32)).numpy()
            # Re-center from pos_weight back to approximate calibrated probability
            p_raw = 1.0 / (1.0 + np.exp(-np.clip(logits - np.log(self.pos_weight_val), -12.0, 12.0)))
        p1 = np.clip(p_raw.astype(np.float64), 0.005, 0.995)
        return np.column_stack([1.0 - p1, p1])


def _make_candidates(n_train: int, n_feat: int) -> List[Tuple[str, str, bool, int, Callable[[], Any]]]:
    """Return list of (id, label, needs_scaling, max_train_rows, factory)."""
    cands: List[Tuple[str, str, bool, int, Callable[[], Any]]] = [
        (
            "hist_gbr",
            "HistGradientBoosting",
            False,
            0,
            lambda: HistGradientBoostingClassifier(
                max_depth=3, max_iter=120, learning_rate=0.045,
                min_samples_leaf=30, l2_regularization=6.0, random_state=42,
            ),
        ),
        (
            "gbdt",
            "GradientBoosting (GBDT)",
            False,
            0,
            lambda: GradientBoostingClassifier(
                n_estimators=100, max_depth=3, learning_rate=0.045,
                subsample=0.8, min_samples_leaf=28, random_state=42,
            ),
        ),
        (
            "random_forest",
            "RandomForest (Bagged)",
            False,
            0,
            lambda: RandomForestClassifier(
                n_estimators=180, max_depth=7, min_samples_leaf=22,
                max_features="sqrt", class_weight="balanced_subsample",
                n_jobs=1, random_state=42,
            ),
        ),
        (
            "extra_trees",
            "ExtraTrees (Randomized)",
            False,
            0,
            lambda: ExtraTreesClassifier(
                n_estimators=220, max_depth=8, min_samples_leaf=20,
                max_features="sqrt", class_weight="balanced_subsample",
                n_jobs=1, random_state=42,
            ),
        ),
        (
            "logistic",
            "LogisticRegression (L2)",
            True,
            0,
            lambda: LogisticRegression(C=0.25, max_iter=400, class_weight=None, random_state=42),
        ),
        (
            "mlp_nn",
            "MLP Neural Net (48×24)",
            True,
            0,
            lambda: MLPClassifier(
                hidden_layer_sizes=(48, 24), activation="relu", alpha=0.8,
                learning_rate_init=0.004, max_iter=120, early_stopping=n_train >= 300,
                n_iter_no_change=6, random_state=42,
            ),
        ),
        (
            "adaboost",
            "AdaBoost (Stumps)",
            False,
            0,
            lambda: AdaBoostClassifier(
                estimator=DecisionTreeClassifier(max_depth=2, min_samples_leaf=25),
                n_estimators=70, learning_rate=0.15, random_state=42,
            ),
        ),
        (
            "svc_rbf",
            "SVC (RBF Kernel)",
            True,
            4000,
            lambda: CalibratedClassifierCV(
                SVC(C=0.8, kernel="rbf", class_weight=None, random_state=42),
                ensemble=False,
                cv=3,
            ),
        ),
    ]
    if HAS_TORCH:
        cands.append((
            "torch_resnet",
            "PyTorch Tabular ResNet",
            True,
            0,
            lambda: _TorchTabularResNet(in_dim=n_feat, hidden=48, epochs=16, lr=2e-3, seed=42),
        ))
    return cands


def _score_predictions(
    y_true: np.ndarray,
    probs: np.ndarray,
    fwd_ret: np.ndarray,
) -> Dict[str, float]:
    auc = float(roc_auc_score(y_true, probs)) if len(np.unique(y_true)) == 2 else 0.5
    pr_auc = float(average_precision_score(y_true, probs)) if len(np.unique(y_true)) == 2 else float(np.mean(y_true))
    brier = float(brier_score_loss(y_true, probs))
    base = float(np.mean(y_true))
    thr = float(np.quantile(probs, 0.90))
    top_m = probs >= thr
    prec_top = float(np.mean(y_true[top_m])) if np.any(top_m) else base
    avg_hi_top = float(np.mean(fwd_ret[top_m])) * 100.0 if np.any(top_m) else float(np.mean(fwd_ret)) * 100.0
    lift = prec_top / max(base, 1e-4)
    # Composite selection score in [0..1]
    sel = 0.45 * auc + 0.35 * prec_top + 0.20 * (1.0 - min(brier, 0.30) / 0.30)
    return {
        "roc_auc": round(auc, 4),
        "pr_auc": round(pr_auc, 4),
        "brier": round(brier, 4),
        "base_rate_pct": round(base * 100.0, 2),
        "precision_top10_pct": round(prec_top * 100.0, 1),
        "lift_x": round(lift, 2),
        "avg_5d_hi_top10_pct": round(avg_hi_top, 2),
        "selection_score": round(sel, 4),
    }


def _recalibrate_prior(probs: np.ndarray, pi_tr: float) -> np.ndarray:
    """Exact prior-shift Bayesian recalibration (Saerens et al.) for balanced ensembles."""
    p_clip = np.clip(probs, 1e-4, 1.0 - 1e-4)
    odds = (p_clip / (1.0 - p_clip)) * (pi_tr / max(1.0 - pi_tr, 1e-4))
    return odds / (1.0 + odds)


def load_registry() -> Dict[str, Any]:
    if _REGISTRY_PATH.is_file():
        try:
            loaded = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass
    return {"champion": None, "leaderboard": [], "history": [], "updated_ist": None}


def load_champion_artifact() -> Optional[Dict[str, Any]]:
    """Load persisted AutoML champion artifact if present and feature-schema compatible."""
    if not _CHAMPION_PATH.is_file():
        return None
    try:
        art = joblib.load(_CHAMPION_PATH)
        if not isinstance(art, dict):
            return None
        if art.get("feature_names") != FEATURE_NAMES or not art.get("members"):
            return None
        return art
    except Exception:
        return None


def predict_with_champion(artifact: Dict[str, Any], X: np.ndarray) -> np.ndarray:
    """Score rows using a persisted AutoML champion artifact (single model or Top-3 ensemble)."""
    scaler: StandardScaler = artifact["scaler"]
    X_s = np.clip(scaler.transform(X), -5.0, 5.0)
    preds: List[np.ndarray] = []
    for entry in artifact.get("members") or []:
        mdl = entry["model"]
        Xin = X_s if entry.get("scaled") else X
        p = np.asarray(mdl.predict_proba(Xin)[:, 1], dtype=np.float64)
        if entry.get("recalibrate_prior"):
            p = _recalibrate_prior(p, float(entry.get("pi_tr", 0.14)))
        preds.append(p)
    if not preds:
        raise ValueError("Champion artifact contains no valid model members.")
    return np.clip(np.mean(preds, axis=0), 0.01, 0.99)


def _save_registry(reg: Dict[str, Any]) -> None:
    try:
        _BASE_DIR.mkdir(parents=True, exist_ok=True)
        _REGISTRY_PATH.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    except Exception:
        pass


def get_automl_status() -> Dict[str, Any]:
    reg = load_registry()
    db_health = get_db_health()
    try:
        db_latest = load_latest_automl_run()
        db_hist = load_automl_history(limit=30)
        if db_latest and (not reg.get("champion") or len(db_hist) > len(reg.get("history") or [])):
            reg = {**reg, **db_latest, "history": db_hist}
        elif db_hist:
            reg = {**reg, "history": db_hist}
    except Exception:
        pass
    return {
        **reg,
        "torch_available": HAS_TORCH,
        "feature_count": len(FEATURE_NAMES),
        "champion_artifact_exists": _CHAMPION_PATH.is_file(),
        "scheduler": dict(_SCHEDULER_STATE),
        "db": db_health,
    }


def _sample_recent_cap(X: np.ndarray, y: np.ndarray, cap: int) -> Tuple[np.ndarray, np.ndarray]:
    if cap <= 0 or len(X) <= cap:
        return X, y
    return X[-cap:], y[-cap:]


def run_automl_tournament_sync(
    max_symbols: int = 110,
    force: bool = False,
    trigger: str = "manual",
) -> Dict[str, Any]:
    """
    Execute the full purged walk-forward 9-algorithm + Top-3 Ensemble tournament,
    apply the Champion-Challenger promotion gate, persist registry + joblib artifact,
    and append an entry to the daily self-improvement history log.
    """
    reg_prev = load_registry()
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    if not force and reg_prev.get("champion") and reg_prev.get("last_run_date") == today_str:
        return {**reg_prev, "torch_available": HAS_TORCH, "scheduler": dict(_SCHEDULER_STATE), "cached_today": True}

    with _RUN_LOCK:
        t0 = time.perf_counter()
        scan_syms = list(dict.fromkeys(_PRIORITY_SYMBOLS + ALL_STOCK_SYMBOLS))[:max_symbols]
        ohlcv_map: Dict[str, Dict[str, np.ndarray]] = {}
        futs = [_POOL.submit(_fetch_1y_ohlcv, s) for s in scan_syms]
        for fut in futs:
            try:
                s, arr = fut.result(timeout=14)
                if arr is not None:
                    ohlcv_map[s] = arr
            except Exception:
                continue

        X_all, y_all, t_all, r_all, _, k_info = _build_supervised_dataset(
            ohlcv_map, horizon=5, high_thr=0.08, close_thr=0.05
        )
        k_info.pop("feat_cache", None)
        if len(y_all) < 400 or len(np.unique(y_all)) < 2:
            raise RuntimeError(f"Insufficient training bars ({len(y_all)}) for AutoML tournament.")

        # Strict chronological split with 7-day purge gap
        t_split = int(np.quantile(t_all, 0.78))
        tr_mask = t_all <= (t_split - 7 * 86400)
        te_mask = t_all > t_split
        X_tr, y_tr = X_all[tr_mask], y_all[tr_mask]
        X_te, y_te, r_te = X_all[te_mask], y_all[te_mask], r_all[te_mask]
        if len(y_tr) < 150 or len(y_te) < 60 or len(np.unique(y_tr)) < 2 or len(np.unique(y_te)) < 2:
            raise RuntimeError("Insufficient positive/negative samples after purged chronological split.")

        scaler = StandardScaler()
        X_tr_s = np.clip(scaler.fit_transform(X_tr), -5.0, 5.0)
        X_te_s = np.clip(scaler.transform(X_te), -5.0, 5.0)

        leaderboard: List[Dict[str, Any]] = []
        oos_probs: Dict[str, np.ndarray] = {}
        fitted_meta: Dict[str, Tuple[bool, int, Callable[[], Any]]] = {}

        for cid, label, scaled, max_rows, factory in _make_candidates(len(X_tr), X_tr.shape[1]):
            t_m = time.perf_counter()
            try:
                mdl = factory()
                Xin, yin = _sample_recent_cap(X_tr_s if scaled else X_tr, y_tr, max_rows)
                mdl.fit(Xin, yin)
                probs = mdl.predict_proba(X_te_s if scaled else X_te)[:, 1]
                # Guard against uncalibrated balanced RF/ET probabilities inflating Brier
                if cid in ("random_forest", "extra_trees"):
                    probs = _recalibrate_prior(probs, float(np.mean(yin)))
                fit_ms = round((time.perf_counter() - t_m) * 1000.0, 1)
                scores = _score_predictions(y_te, probs, r_te)
                oos_probs[cid] = probs
                fitted_meta[cid] = (scaled, max_rows, factory)
                leaderboard.append({
                    "id": cid,
                    "label": label,
                    "is_ensemble": False,
                    "fit_ms": fit_ms,
                    **scores,
                })
            except Exception as exc:
                leaderboard.append({
                    "id": cid,
                    "label": label,
                    "is_ensemble": False,
                    "fit_ms": 0.0,
                    "error": str(exc)[:100],
                    "selection_score": -1.0,
                })

        # Build Top-3 OOS Ensemble challenger from single models sorted by selection_score
        valid_singles = [x for x in leaderboard if x.get("selection_score", -1.0) > 0]
        valid_singles.sort(key=lambda x: x["selection_score"], reverse=True)
        top3_ids = [x["id"] for x in valid_singles[:3]]
        if len(top3_ids) >= 2:
            ens_probs = np.mean([oos_probs[k] for k in top3_ids], axis=0)
            ens_scores = _score_predictions(y_te, ens_probs, r_te)
            leaderboard.append({
                "id": "top3_ensemble",
                "label": f"Top-{len(top3_ids)} Ensemble ({' + '.join(top3_ids)})",
                "members": top3_ids,
                "is_ensemble": True,
                "fit_ms": round(sum(x["fit_ms"] for x in valid_singles[:3]), 1),
                **ens_scores,
            })

        leaderboard.sort(key=lambda x: x.get("selection_score", -1.0), reverse=True)
        for rank, row in enumerate(leaderboard, start=1):
            row["rank"] = rank
            row["status"] = "ERROR" if row.get("selection_score", -1.0) < 0 else "CHALLENGER"

        winner = leaderboard[0]
        prev_champ = reg_prev.get("champion")
        prev_score = float(prev_champ["selection_score"]) if prev_champ and prev_champ.get("selection_score") is not None else -1.0

        # Champion-Challenger Promotion Gate: promote if better, first run, or within 0.002 on fresher date
        promoted = False
        reason = ""
        if not prev_champ:
            promoted = True
            reason = "Initial tournament champion crowned"
        elif winner["selection_score"] > prev_score:
            promoted = True
            reason = f"Beat previous champion ({prev_champ['id']}: {prev_score:.4f} -> {winner['id']}: {winner['selection_score']:.4f})"
        elif winner["selection_score"] >= prev_score - 0.002 and reg_prev.get("last_run_date") != today_str:
            promoted = True
            reason = f"Fresh daily data parity ({winner['selection_score']:.4f} vs {prev_score:.4f})"
        else:
            reason = f"Retained incumbent champion ({prev_champ['id']}: {prev_score:.4f} > challenger {winner['selection_score']:.4f})"

        winner["status"] = "CHAMPION" if promoted else "CHALLENGER_HELD"

        # Fit promoted champion on ALL labeled historical rows and persist artifact
        now_ist = datetime.now(IST)
        if promoted:
            try:
                scaler_full = StandardScaler()
                X_full_s = np.clip(scaler_full.fit_transform(X_all), -5.0, 5.0)
                raw_members = winner.get("members") if winner.get("is_ensemble") else [winner["id"]]
                member_ids: List[str] = [str(m) for m in (raw_members or [])]
                saved_members: List[Dict[str, Any]] = []
                for mid in member_ids:
                    if mid not in fitted_meta:
                        continue
                    sc_flag, max_r, fac = fitted_meta[mid]
                    m_full = fac()
                    Xin_f, yin_f = _sample_recent_cap(X_full_s if sc_flag else X_all, y_all, max_r)
                    m_full.fit(Xin_f, yin_f)
                    saved_members.append({
                        "id": mid,
                        "scaled": sc_flag,
                        "recalibrate_prior": mid in ("random_forest", "extra_trees"),
                        "pi_tr": float(np.mean(yin_f)),
                        "model": m_full,
                    })
                _BASE_DIR.mkdir(parents=True, exist_ok=True)
                joblib.dump(
                    {
                        "id": winner["id"],
                        "label": winner["label"],
                        "trained_at_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                        "feature_names": FEATURE_NAMES,
                        "scaler": scaler_full,
                        "members": saved_members,
                    },
                    _CHAMPION_PATH,
                )
            except Exception:
                pass

        history = list(reg_prev.get("history") or [])
        history.append({
            "date": today_str,
            "timestamp_ist": now_ist.strftime("%Y-%m-%d %H:%M IST"),
            "trigger": trigger,
            "winner_id": winner["id"],
            "winner_label": winner["label"],
            "roc_auc": winner.get("roc_auc"),
            "pr_auc": winner.get("pr_auc"),
            "precision_top10_pct": winner.get("precision_top10_pct"),
            "lift_x": winner.get("lift_x"),
            "selection_score": winner.get("selection_score"),
            "promoted": promoted,
            "symbols_trained": len(ohlcv_map),
            "train_samples": int(len(y_tr)),
            "test_samples": int(len(y_te)),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        })
        history = history[-30:]

        active_champ = (
            {
                **winner,
                "promoted_at_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "promotion_reason": reason,
            }
            if promoted or prev_champ is None
            else {**prev_champ, "promotion_reason": reason}
        )

        reg = {
            "updated_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "last_run_date": today_str,
            "trigger": trigger,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "dataset": {
                "symbols_trained": len(ohlcv_map),
                "total_bars_scanned": int(k_info.get("bars_processed", 0)),
                "train_samples": int(len(y_tr)),
                "test_samples": int(len(y_te)),
                "train_end_date": datetime.fromtimestamp(t_split - 7 * 86400, tz=IST).strftime("%d %b %Y"),
                "test_start_date": datetime.fromtimestamp(t_split, tz=IST).strftime("%d %b %Y"),
                "base_rate_pct": round(float(np.mean(y_te)) * 100.0, 2),
                "kernel_backend": k_info.get("backend"),
                "kernel_ms": k_info.get("elapsed_ms"),
            },
            "champion": active_champ,
            "challenger_winner": winner,
            "leaderboard": leaderboard,
            "history": history,
            "promoted": promoted,
            "promotion_reason": reason,
        }
        _save_registry(reg)
        try:
            record_automl_run(reg)
        except Exception:
            pass
        _SCHEDULER_STATE["last_auto_run_date"] = today_str
        _SCHEDULER_STATE["last_status"] = f"ok ({winner['id']}, auc={winner.get('roc_auc')})"
        return {
            **reg,
            "torch_available": HAS_TORCH,
            "champion_artifact_exists": _CHAMPION_PATH.is_file(),
            "scheduler": dict(_SCHEDULER_STATE),
            "db": get_db_health(),
        }


async def run_automl_tournament(max_symbols: int = 110, force: bool = False, trigger: str = "manual") -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, run_automl_tournament_sync, max_symbols, force, trigger)


def _scheduler_loop() -> None:
    """Background daemon: auto-trains once every weekday after NSE close (16:15 IST)."""
    while True:
        try:
            now = datetime.now(IST)
            _SCHEDULER_STATE["last_auto_check_ist"] = now.strftime("%Y-%m-%d %H:%M IST")
            today_str = now.strftime("%Y-%m-%d")
            is_weekday = now.weekday() < 5
            after_close = (now.hour * 100 + now.minute) >= 1615
            if is_weekday and after_close and _SCHEDULER_STATE["last_auto_run_date"] != today_str:
                _SCHEDULER_STATE["last_status"] = "running_daily_retrain"
                run_automl_tournament_sync(max_symbols=110, force=False, trigger="daily_scheduler")
        except Exception as exc:
            _SCHEDULER_STATE["last_status"] = f"error: {str(exc)[:80]}"
        time.sleep(900)  # check every 15 minutes


def start_daily_scheduler() -> None:
    """Idempotently start the weekday post-close AutoML training daemon thread."""
    global _SCHEDULER_STARTED
    if os.environ.get("VERCEL") or os.environ.get("DISABLE_AUTOML_SCHEDULER") == "1":
        _SCHEDULER_STATE["enabled"] = False
        _SCHEDULER_STATE["last_status"] = "disabled_in_serverless_use_github_cron"
        return
    if _SCHEDULER_STARTED:
        return
    reg = load_registry()
    if reg.get("last_run_date"):
        _SCHEDULER_STATE["last_auto_run_date"] = reg["last_run_date"]
        champ = reg.get("champion") or {}
        if champ.get("id"):
            _SCHEDULER_STATE["last_status"] = f"ready ({champ['id']}, auc={champ.get('roc_auc')})"
    _SCHEDULER_STARTED = True
    _SCHEDULER_STATE["enabled"] = True
    t = threading.Thread(target=_scheduler_loop, name="jarvis-daily-automl", daemon=True)
    t.start()

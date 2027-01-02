# autoresearch — NSE Stock Rebound ML

Adapted from `karpathy/autoresearch` (`prepare.py` locked, `train.py` editable, `results.tsv` ratchet).

## Rules
1. **Never modify `prepare.py`** during experimentation. It locks the 2-year NSE OHLCV cache, the 5-day rebound label (`high >= +8%` or `close >= +5%`), the 3-fold expanding purged walk-forward CV splits (7-day purge gap), the untouched 18% final holdout split, and the composite metric.
2. **Only edit `train.py`** — feature engineering, market/cross-sectional normalization, sample weighting, target shaping, model families, calibration, and blending. No new pip packages (only `numpy`, `pandas`, `scipy`, `scikit-learn`, `torch`).
3. **Strict causality**: every feature at `(symbol, t)` uses only bars `<= t` (and lagged outcomes shifted by at least `HORIZON_DAYS + 1` bars when computing trailing realized bounce rates).
4. **Metric to maximize**: `cv_selection_score` (mean across 3 purged walk-forward CV folds):
   `0.45 * ROC-AUC + 0.35 * TopDecilePrecision + 0.20 * (1 - min(Brier, 0.30) / 0.30)`
5. **Keep / discard ratchet**: record every experiment in `results.tsv`. Keep a change only when `cv_selection_score` beats the running best (simplicity criterion: drop complex additions that don't earn their keep).
6. **Final holdout audit**: run `python autoresearch/train.py --eval-holdout` on the baseline and on the final champion ONLY to verify out-of-sample generalization without overfitting the CV loop.

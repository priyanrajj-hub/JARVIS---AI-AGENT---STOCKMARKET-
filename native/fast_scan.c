/*
 * J.A.R.V.I.S. Native C11 Feature Extraction Kernel (fast_scan.c)
 * Computes 16 strictly causal washout / capitulation / circuit-bounce features
 * per daily OHLCV bar in contiguous C memory for ultra-fast multi-stock scanning.
 *
 * Build on Windows (MinGW-w64 gcc):
 *   gcc -O3 -shared -fPIC native/fast_scan.c -o native/fast_scan.dll -lm
 * Build on Linux/macOS:
 *   gcc -O3 -shared -fPIC native/fast_scan.c -o native/libfast_scan.so -lm
 */

#include <math.h>
#include <stddef.h>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

static double safe_div(double num, double den, double fallback) {
    if (fabs(den) < 1e-9) return fallback;
    return num / den;
}

static double clamp(double v, double lo, double hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

/*
 * Feature layout (16 doubles per bar i, row-major out[i * 16 + k]):
 *   0: dd_1d_pct        (close[i]/close[i-1] - 1) * 100
 *   1: dd_3d_pct        (close[i]/close[i-3] - 1) * 100
 *   2: dd_5d_pct        (close[i]/close[i-5] - 1) * 100
 *   3: dd_20d_pct       (close[i]/max_high_20 - 1) * 100
 *   4: dd_60d_pct       (close[i]/max_high_60 - 1) * 100
 *   5: dist_52w_low_pct (close[i]/min_low_252 - 1) * 100
 *   6: dist_52w_hi_pct  (close[i]/max_high_252 - 1) * 100
 *   7: rsi14            Wilder 14-day RSI [0..100]
 *   8: zscore_20        20-day close z-score
 *   9: vol_ratio_20     vol[i] / mean(vol[i-20..i-1])
 *  10: climax_vol_3     max(vol[i-2..i]) / mean(vol[i-20..i-1])
 *  11: lower_wick_ratio (min(open, close) - low) / (high - low)
 *  12: close_pos_range  (close - low) / (high - low)
 *  13: consec_down      consecutive down-close days ending at i
 *  14: range_exp_ratio  (high[i]-low[i]) / avg_range_20
 *  15: ema20_gap_pct    (close[i]/ema20 - 1) * 100
 */
EXPORT int extract_washout_features(
    int n,
    const double *open_p,
    const double *high_p,
    const double *low_p,
    const double *close_p,
    const double *vol_p,
    double *out_feats
) {
    if (n <= 0 || !open_p || !high_p || !low_p || !close_p || !vol_p || !out_feats) {
        return -1;
    }

    double avg_gain = 0.0;
    double avg_loss = 0.0;
    double ema20 = close_p[0];
    double alpha20 = 2.0 / 21.0;
    int consec_down = 0;

    for (int i = 0; i < n; i++) {
        double o = open_p[i];
        double h = high_p[i];
        double l = low_p[i];
        double c = close_p[i];
        double v = vol_p[i];

        if (i == 0) {
            ema20 = c;
        } else {
            ema20 = alpha20 * c + (1.0 - alpha20) * ema20;
            double delta = c - close_p[i - 1];
            double g = delta > 0.0 ? delta : 0.0;
            double ls = delta < 0.0 ? -delta : 0.0;
            if (i <= 14) {
                avg_gain += g / 14.0;
                avg_loss += ls / 14.0;
            } else {
                avg_gain = (avg_gain * 13.0 + g) / 14.0;
                avg_loss = (avg_loss * 13.0 + ls) / 14.0;
            }
            if (c < close_p[i - 1]) {
                consec_down++;
            } else {
                consec_down = 0;
            }
        }

        double dd1 = (i >= 1) ? (safe_div(c, close_p[i - 1], 1.0) - 1.0) * 100.0 : 0.0;
        double dd3 = (i >= 3) ? (safe_div(c, close_p[i - 3], 1.0) - 1.0) * 100.0 : dd1;
        double dd5 = (i >= 5) ? (safe_div(c, close_p[i - 5], 1.0) - 1.0) * 100.0 : dd3;

        int s20 = i >= 19 ? i - 19 : 0;
        int s60 = i >= 59 ? i - 59 : 0;
        int s252 = i >= 251 ? i - 251 : 0;

        double max_h20 = h, max_h60 = h, max_h252 = h, min_l252 = l;
        double sum_c20 = 0.0, sum_r20 = 0.0;
        int cnt20 = i - s20 + 1;
        for (int j = s20; j <= i; j++) {
            if (high_p[j] > max_h20) max_h20 = high_p[j];
            sum_c20 += close_p[j];
            sum_r20 += (high_p[j] - low_p[j]);
        }
        double mean_c20 = sum_c20 / (double)cnt20;
        double var_c20 = 0.0;
        for (int j = s20; j <= i; j++) {
            double d = close_p[j] - mean_c20;
            var_c20 += d * d;
        }
        double std_c20 = sqrt(var_c20 / (double)cnt20);

        for (int j = s60; j <= i; j++) {
            if (high_p[j] > max_h60) max_h60 = high_p[j];
        }
        for (int j = s252; j <= i; j++) {
            if (high_p[j] > max_h252) max_h252 = high_p[j];
            if (low_p[j] < min_l252) min_l252 = low_p[j];
        }

        /* Prior 20d avg volume (excluding current bar for causal baseline) */
        int vs = i >= 20 ? i - 20 : 0;
        double sum_v = 0.0;
        int cnt_v = 0;
        for (int j = vs; j < i; j++) {
            sum_v += vol_p[j];
            cnt_v++;
        }
        double avg_v20 = cnt_v > 0 ? sum_v / (double)cnt_v : v;

        double max_v3 = v;
        int v3s = i >= 2 ? i - 2 : 0;
        for (int j = v3s; j <= i; j++) {
            if (vol_p[j] > max_v3) max_v3 = vol_p[j];
        }

        double rsi = 50.0;
        if (i >= 2) {
            if (avg_loss < 1e-9) rsi = avg_gain > 1e-9 ? 100.0 : 50.0;
            else {
                double rs = avg_gain / avg_loss;
                rsi = 100.0 - (100.0 / (1.0 + rs));
            }
        }

        double rng = h - l;
        double body_low = o < c ? o : c;
        double avg_r20 = sum_r20 / (double)cnt20;

        double *row = out_feats + (size_t)i * 16;
        row[0]  = clamp(dd1, -45.0, 45.0);
        row[1]  = clamp(dd3, -65.0, 65.0);
        row[2]  = clamp(dd5, -75.0, 75.0);
        row[3]  = clamp((safe_div(c, max_h20, 1.0) - 1.0) * 100.0, -85.0, 0.0);
        row[4]  = clamp((safe_div(c, max_h60, 1.0) - 1.0) * 100.0, -92.0, 0.0);
        row[5]  = clamp((safe_div(c, min_l252, 1.0) - 1.0) * 100.0, 0.0, 400.0);
        row[6]  = clamp((safe_div(c, max_h252, 1.0) - 1.0) * 100.0, -95.0, 0.0);
        row[7]  = clamp(rsi, 0.0, 100.0);
        row[8]  = clamp(safe_div(c - mean_c20, std_c20, 0.0), -5.0, 5.0);
        row[9]  = clamp(safe_div(v, avg_v20, 1.0), 0.0, 25.0);
        row[10] = clamp(safe_div(max_v3, avg_v20, 1.0), 0.0, 25.0);
        row[11] = clamp(safe_div(body_low - l, rng, 0.0), 0.0, 1.0);
        row[12] = clamp(safe_div(c - l, rng, 0.5), 0.0, 1.0);
        row[13] = (double)(consec_down > 12 ? 12 : consec_down);
        row[14] = clamp(safe_div(rng, avg_r20, 1.0), 0.0, 10.0);
        row[15] = clamp((safe_div(c, ema20, 1.0) - 1.0) * 100.0, -60.0, 60.0);
    }

    return 0;
}

//! J.A.R.V.I.S. Native Rust Accelerator Kernel (C ABI compatible with backend/fast_kernel.py).
//!
//! Build:
//!   cd native/fast_scan_rs && cargo build --release
//! Copy target/release/jarvis_fast_scan.dll -> native/jarvis_fast_scan.dll (Windows)
//!   or libjarvis_fast_scan.so -> native/libjarvis_fast_scan.so (Linux/macOS).

use std::slice;

#[inline]
fn safe_div(num: f64, den: f64, fallback: f64) -> f64 {
    if den.abs() < 1e-9 {
        fallback
    } else {
        num / den
    }
}

#[inline]
fn clamp(v: f64, lo: f64, hi: f64) -> f64 {
    v.max(lo).min(hi)
}

/// Computes 16 strictly causal washout/rebound features per bar (row-major out[i*16 + k]).
#[no_mangle]
pub unsafe extern "C" fn extract_washout_features(
    n: i32,
    open_p: *const f64,
    high_p: *const f64,
    low_p: *const f64,
    close_p: *const f64,
    vol_p: *const f64,
    out_feats: *mut f64,
) -> i32 {
    if n <= 0
        || open_p.is_null()
        || high_p.is_null()
        || low_p.is_null()
        || close_p.is_null()
        || vol_p.is_null()
        || out_feats.is_null()
    {
        return -1;
    }

    let len = n as usize;
    let op = slice::from_raw_parts(open_p, len);
    let hi = slice::from_raw_parts(high_p, len);
    let lo = slice::from_raw_parts(low_p, len);
    let cl = slice::from_raw_parts(close_p, len);
    let vl = slice::from_raw_parts(vol_p, len);
    let out = slice::from_raw_parts_mut(out_feats, len * 16);

    let mut avg_gain = 0.0f64;
    let mut avg_loss = 0.0f64;
    let mut ema20 = cl[0];
    let alpha20 = 2.0 / 21.0;
    let mut consec_down: i32 = 0;

    for i in 0..len {
        let o = op[i];
        let h = hi[i];
        let l = lo[i];
        let c = cl[i];
        let v = vl[i];

        if i > 0 {
            ema20 = alpha20 * c + (1.0 - alpha20) * ema20;
            let delta = c - cl[i - 1];
            let g = delta.max(0.0);
            let ls = (-delta).max(0.0);
            if i <= 14 {
                avg_gain += g / 14.0;
                avg_loss += ls / 14.0;
            } else {
                avg_gain = (avg_gain * 13.0 + g) / 14.0;
                avg_loss = (avg_loss * 13.0 + ls) / 14.0;
            }
            consec_down = if c < cl[i - 1] { consec_down + 1 } else { 0 };
        }

        let dd1 = if i >= 1 { (safe_div(c, cl[i - 1], 1.0) - 1.0) * 100.0 } else { 0.0 };
        let dd3 = if i >= 3 { (safe_div(c, cl[i - 3], 1.0) - 1.0) * 100.0 } else { dd1 };
        let dd5 = if i >= 5 { (safe_div(c, cl[i - 5], 1.0) - 1.0) * 100.0 } else { dd3 };

        let s20 = i.saturating_sub(19);
        let s60 = i.saturating_sub(59);
        let s252 = i.saturating_sub(251);

        let mut max_h20 = h;
        let mut sum_c20 = 0.0;
        let mut sum_r20 = 0.0;
        let cnt20 = (i - s20 + 1) as f64;
        for j in s20..=i {
            if hi[j] > max_h20 { max_h20 = hi[j]; }
            sum_c20 += cl[j];
            sum_r20 += hi[j] - lo[j];
        }
        let mean_c20 = sum_c20 / cnt20;
        let mut var_c20 = 0.0;
        for j in s20..=i {
            let d = cl[j] - mean_c20;
            var_c20 += d * d;
        }
        let std_c20 = (var_c20 / cnt20).sqrt();

        let mut max_h60 = h;
        for j in s60..=i {
            if hi[j] > max_h60 { max_h60 = hi[j]; }
        }
        let mut max_h252 = h;
        let mut min_l252 = l;
        for j in s252..=i {
            if hi[j] > max_h252 { max_h252 = hi[j]; }
            if lo[j] < min_l252 { min_l252 = lo[j]; }
        }

        let vs = i.saturating_sub(20);
        let mut sum_v = 0.0;
        let mut cnt_v = 0usize;
        for j in vs..i {
            sum_v += vl[j];
            cnt_v += 1;
        }
        let avg_v20 = if cnt_v > 0 { sum_v / (cnt_v as f64) } else { v };

        let v3s = i.saturating_sub(2);
        let mut max_v3 = v;
        for j in v3s..=i {
            if vl[j] > max_v3 { max_v3 = vl[j]; }
        }

        let rsi = if i >= 2 {
            if avg_loss < 1e-9 {
                if avg_gain > 1e-9 { 100.0 } else { 50.0 }
            } else {
                100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
            }
        } else {
            50.0
        };

        let rng = h - l;
        let body_low = o.min(c);
        let avg_r20 = sum_r20 / cnt20;
        let row = &mut out[i * 16..(i + 1) * 16];
        row[0] = clamp(dd1, -45.0, 45.0);
        row[1] = clamp(dd3, -65.0, 65.0);
        row[2] = clamp(dd5, -75.0, 75.0);
        row[3] = clamp((safe_div(c, max_h20, 1.0) - 1.0) * 100.0, -85.0, 0.0);
        row[4] = clamp((safe_div(c, max_h60, 1.0) - 1.0) * 100.0, -92.0, 0.0);
        row[5] = clamp((safe_div(c, min_l252, 1.0) - 1.0) * 100.0, 0.0, 400.0);
        row[6] = clamp((safe_div(c, max_h252, 1.0) - 1.0) * 100.0, -95.0, 0.0);
        row[7] = clamp(rsi, 0.0, 100.0);
        row[8] = clamp(safe_div(c - mean_c20, std_c20, 0.0), -5.0, 5.0);
        row[9] = clamp(safe_div(v, avg_v20, 1.0), 0.0, 25.0);
        row[10] = clamp(safe_div(max_v3, avg_v20, 1.0), 0.0, 25.0);
        row[11] = clamp(safe_div(body_low - l, rng, 0.0), 0.0, 1.0);
        row[12] = clamp(safe_div(c - l, rng, 0.5), 0.0, 1.0);
        row[13] = consec_down.min(12) as f64;
        row[14] = clamp(safe_div(rng, avg_r20, 1.0), 0.0, 10.0);
        row[15] = clamp((safe_div(c, ema20, 1.0) - 1.0) * 100.0, -60.0, 60.0);
    }
    0
}

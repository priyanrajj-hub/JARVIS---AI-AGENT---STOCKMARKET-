#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if command -v gcc >/dev/null 2>&1; then
  gcc -O3 -shared -fPIC native/fast_scan.c -o native/libfast_scan.so -lm
  echo "Built native/libfast_scan.so"
fi

if command -v cargo >/dev/null 2>&1; then
  (cd native/fast_scan_rs && cargo build --release)
  cp -f native/fast_scan_rs/target/release/libjarvis_fast_scan.so native/libjarvis_fast_scan.so
  echo "Built native/libjarvis_fast_scan.so"
fi

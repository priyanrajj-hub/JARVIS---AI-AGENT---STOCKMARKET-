$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (Get-Command gcc -ErrorAction SilentlyContinue) {
    gcc -O3 -shared -static native/fast_scan.c -o native/fast_scan.dll -lm
    Write-Host "Built native/fast_scan.dll (C11 -O3 static)"
} else {
    Write-Host "gcc not found on PATH; skipping C11 build."
}

if (Get-Command cargo -ErrorAction SilentlyContinue) {
    Push-Location native/fast_scan_rs
    cargo build --release
    Pop-Location
    Copy-Item -Force native/fast_scan_rs/target/release/jarvis_fast_scan.dll native/jarvis_fast_scan.dll
    Write-Host "Built native/jarvis_fast_scan.dll (Rust release LTO)"
} else {
    Write-Host "cargo not found on PATH; skipping Rust build."
}

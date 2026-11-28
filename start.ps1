$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$lanIp = (Get-NetIPAddress -AddressFamily IPv4 |
  Where-Object { $_.InterfaceAlias -notmatch "Loopback" -and $_.IPAddress -notlike "169.254*" } |
  Select-Object -First 1 -ExpandProperty IPAddress)

Write-Host "Starting J.A.R.V.I.S. Live Trading & AI Market Predictor..." -ForegroundColor Cyan
Write-Host "  Desktop / Local : http://127.0.0.1:8000" -ForegroundColor Green
if ($lanIp) {
  Write-Host "  Phone / Tablet  : http://$($lanIp):8000" -ForegroundColor Yellow
}

python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

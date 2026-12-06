# Roda todos os testes (backend + frontend) e a compilação do frontend.
#   powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
$root = Split-Path -Parent $PSScriptRoot
$venvPy = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { Write-Host "[ERRO] Rode primeiro o setup.ps1." -ForegroundColor Red; exit 1 }

$failed = $false
Push-Location (Join-Path $root "backend")
& $venvPy -m pytest -q
if ($LASTEXITCODE -ne 0) { $failed = $true }
Pop-Location

Push-Location (Join-Path $root "frontend")
npm test
if ($LASTEXITCODE -ne 0) { $failed = $true }
npm run build
if ($LASTEXITCODE -ne 0) { $failed = $true }
Pop-Location

if ($failed) { Write-Host "Há testes ou compilações com falha." -ForegroundColor Red; exit 1 }
Write-Host "Tudo passou." -ForegroundColor Green

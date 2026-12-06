# Inicia backend (http://localhost:8000) e frontend (http://localhost:5173) em duas janelas.
#   powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$venvPy = Join-Path $root "backend\.venv\Scripts\python.exe"

if (-not (Test-Path $venvPy)) {
    Write-Host "[ERRO] Ambiente não preparado. Rode primeiro: powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1" -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Join-Path $root "frontend\node_modules"))) {
    Write-Host "[ERRO] Dependências do frontend ausentes. Rode o setup.ps1." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Join-Path $root ".env"))) {
    Write-Host "[AVISO] Sem .env: a pesquisa externa e a IA ficarão desativadas (a aplicação abre normalmente)." -ForegroundColor Yellow
}

Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\backend'; & '$venvPy' -m uvicorn app.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\frontend'; npm run dev"

Write-Host "Backend:  http://localhost:8000  (documentação da API: http://localhost:8000/docs)"
Write-Host "Frontend: http://localhost:5173  <- abra este endereço no navegador" -ForegroundColor Green
Write-Host "Para parar, feche as duas janelas que foram abertas."

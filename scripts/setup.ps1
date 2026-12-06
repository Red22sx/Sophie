# Prepara o ambiente da Sophia (não apaga nada). Uso, na raiz do projeto:
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Require-Command($name, $hint) {
    if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
        Write-Host "[ERRO] '$name' não encontrado. $hint" -ForegroundColor Red
        exit 1
    }
}

Require-Command python "Instale o Python 3.10+ em https://www.python.org/downloads/ (marque 'Add python.exe to PATH')."
Require-Command node   "Instale o Node.js 18+ (recomendado 20 LTS) em https://nodejs.org/."
Require-Command npm    "O npm acompanha o Node.js."

$ok = & python -c "import sys; print(int(sys.version_info >= (3, 10)))"
if ($ok -ne "1") { Write-Host "[ERRO] É preciso Python 3.10 ou superior." -ForegroundColor Red; exit 1 }
Write-Host "Python: $(python --version) | Node: $(node --version)"

$venv = Join-Path $root "backend\.venv"
if (-not (Test-Path $venv)) {
    Write-Host "Criando ambiente virtual em backend\.venv ..."
    python -m venv $venv
}
Write-Host "Instalando dependências do backend ..."
& "$venv\Scripts\python.exe" -m pip install --upgrade pip | Out-Null
& "$venv\Scripts\python.exe" -m pip install -r (Join-Path $root "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "[ERRO] Falha ao instalar as dependências do backend." -ForegroundColor Red; exit 1 }

Write-Host "Instalando dependências do frontend ..."
Push-Location (Join-Path $root "frontend")
npm install
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { Write-Host "[ERRO] Falha ao instalar as dependências do frontend." -ForegroundColor Red; exit 1 }

$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $root ".env.example") $envFile
    Write-Host "Criei o arquivo .env. Edite-o para colocar suas chaves (BRAVE_SEARCH_API_KEY e LLM_API_KEY)."
} else {
    Write-Host ".env já existe: mantido como está."
}

if (-not (Get-Command tesseract -ErrorAction SilentlyContinue) -and -not (Test-Path "C:\Program Files\Tesseract-OCR\tesseract.exe")) {
    Write-Host "[AVISO] Tesseract (OCR) não encontrado. É opcional: sem ele, imagens e PDFs escaneados não terão texto lido." -ForegroundColor Yellow
}
Write-Host "Pronto. Para iniciar: powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1" -ForegroundColor Green

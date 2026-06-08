$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCmd = "py"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonCmd = "python"
} else {
    Write-Host "Python was not found. Please install Python 3.10+ first." -ForegroundColor Red
    exit 1
}

Write-Host "[1/4] Checking Python..."
& $pythonCmd --version | Out-Null

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[2/4] Creating virtual environment..."
    & $pythonCmd -m venv .venv
}

Write-Host "[3/4] Installing dependencies..."
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

Write-Host "[4/4] Starting server..."
Write-Host "Open http://127.0.0.1:8000 in your browser."
& ".\.venv\Scripts\python.exe" -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload

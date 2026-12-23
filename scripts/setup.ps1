$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "NEXORA-X setup starting..." -ForegroundColor Cyan
py -3.11 --version
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 is required. Install Python 3.11+ and enable the py launcher."
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.11 -m venv .venv
}

& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }

& ".\.venv\Scripts\python.exe" -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "NEXORA-X dependency installation failed." }

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Keep real API keys private." -ForegroundColor Yellow
}

Write-Host "Setup completed." -ForegroundColor Green
Write-Host "Start: .\scripts\run.ps1"
Write-Host "Tests: .\scripts\test.ps1"

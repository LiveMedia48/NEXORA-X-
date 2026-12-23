$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Environment missing. Run .\scripts\setup.ps1 first."
}
if (-not (Test-Path ".env")) {
    throw ".env missing. Run .\scripts\setup.ps1 first."
}

& $python -m uvicorn nexora.main:app --host 127.0.0.1 --port 8000

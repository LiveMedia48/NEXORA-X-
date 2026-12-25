$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Environment missing. Run .\scripts\setup.ps1 first."
}

& $python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "NEXORA-X tests failed." }

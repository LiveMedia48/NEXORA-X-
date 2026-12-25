[CmdletBinding()]
param([string]$ComposeFile = "docker-compose.yml", [string]$ProductionComposeFile = "docker-compose.production.yml")
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker CLI with Compose v2 is required." }
& docker compose -f $ComposeFile -f $ProductionComposeFile --profile workers config --quiet
if ($LASTEXITCODE -ne 0) { throw "Docker Compose configuration validation failed." }
$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $python) { throw "Python 3.11+ is required." }
$env:NEXORA_SECRETS_DIR = Join-Path (Get-Location) "secrets"
& $python -m nexora.deployment.validation
if ($LASTEXITCODE -ne 0) { throw "Production environment validation failed." }
Write-Host "Compose and production environment validation passed." -ForegroundColor Green

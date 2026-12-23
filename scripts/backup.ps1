param(
    [string]$DatabasePath = "data\nexora.db",
    [string]$BackupDirectory = "backups"
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Environment missing. Run .\scripts\setup.ps1 first."
}

if (-not (Test-Path $DatabasePath)) {
    throw "Database not found: $DatabasePath"
}

New-Item -ItemType Directory -Force -Path $BackupDirectory | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$destination = Join-Path $BackupDirectory "nexora_$stamp"
if ($env:BACKUP_ENCRYPTION_PASSPHRASE) { $reportedDestination = "$destination.nxbak" } else { $reportedDestination = $destination }

& $python -m nexora.storage.workspace_maintenance backup --source $DatabasePath --destination-dir $destination
if ($LASTEXITCODE -ne 0) { throw "Database backup failed." }

Write-Host "Verified full-workspace backup created: $reportedDestination" -ForegroundColor Green

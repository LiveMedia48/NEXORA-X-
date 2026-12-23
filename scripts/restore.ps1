param(
    [Parameter(Mandatory = $true)]
    [string]$BackupPath,
    [string]$DatabasePath = "data\nexora.db"
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Environment missing. Run .\scripts\setup.ps1 first."
}
if (-not (Test-Path $BackupPath -PathType Leaf)) {
    throw "Backup file not found: $BackupPath"
}

Write-Warning "Stop NEXORA-X before restoring. The destination database must not be open."
$confirmation = Read-Host "Type RESTORE to replace '$DatabasePath' from '$BackupPath'"
if ($confirmation -cne "RESTORE") {
    throw "Restore cancelled. No database was changed."
}

& $python -m nexora.storage.maintenance restore --backup $BackupPath --destination $DatabasePath
if ($LASTEXITCODE -ne 0) { throw "Database restore failed." }

Write-Host "Verified database restore completed: $DatabasePath" -ForegroundColor Green

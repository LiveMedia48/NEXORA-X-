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
if (-not (Test-Path $BackupPath)) {
    throw "Backup file or directory not found: $BackupPath"
}

Write-Warning "Stop NEXORA-X before restoring. The destination database must not be open."
$confirmation = Read-Host "Type RESTORE to replace '$DatabasePath' from '$BackupPath'"
if ($confirmation -cne "RESTORE") {
    throw "Restore cancelled. No database was changed."
}

if ((Test-Path $BackupPath -PathType Container) -or $BackupPath.EndsWith(".nxbak", [System.StringComparison]::OrdinalIgnoreCase)) {
    & $python -m nexora.storage.workspace_maintenance restore --backup-dir $BackupPath --destination $DatabasePath
} else {
    # Backward-compatible restore of a legacy single-database backup.
    & $python -m nexora.storage.maintenance restore --backup $BackupPath --destination $DatabasePath
}
if ($LASTEXITCODE -ne 0) { throw "Database restore failed." }

Write-Host "Verified workspace database restore completed: $DatabasePath" -ForegroundColor Green

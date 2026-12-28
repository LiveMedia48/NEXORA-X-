[CmdletBinding()]
param([string]$BaseUrl = "https://localhost", [switch]$SkipTlsValidation)
$ErrorActionPreference = "Stop"
$base = $BaseUrl.TrimEnd("/")
$invoke = @{ TimeoutSec = 10; ErrorAction = "Stop" }
if ($SkipTlsValidation) {
    if ($PSVersionTable.PSVersion.Major -ge 7) { $invoke.SkipCertificateCheck = $true }
    else { throw "SkipTlsValidation requires PowerShell 7+." }
}
function Assert-Status([string]$Path, [int]$Expected) {
    $response = Invoke-WebRequest -Uri "$base$Path" @invoke
    if ([int]$response.StatusCode -ne $Expected) { throw "$Path returned HTTP $($response.StatusCode), expected $Expected." }
}
Assert-Status "/health" 200
Assert-Status "/ready" 200
$unauthorized = $false
try { Invoke-WebRequest -Uri "$base/api/v1/capabilities" @invoke | Out-Null }
catch {
    $status = [int]$_.Exception.Response.StatusCode
    if ($status -eq 401) { $unauthorized = $true }
    else { throw "Unauthenticated API request returned HTTP $status, expected 401." }
}
if (-not $unauthorized) { throw "Unauthenticated API request was not rejected with HTTP 401." }
Write-Host "NEXORA-X smoke tests passed: liveness, readiness and API authentication." -ForegroundColor Green

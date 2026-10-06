<#
.SYNOPSIS
    Run the API locally in the foreground, with logs in your terminal.

.DESCRIPTION
    Two things this does that a bare 'uvicorn' does not:

      * Uses api/.venv explicitly. The repo root has a second .venv that
        lacks the 'tzdata' package; Windows ships no system timezone
        database, so REPORTING_TIMEZONE=Africa/Nairobi fails validation
        there and the app refuses to start.

      * Defaults to port 8001, because port 8000 is often taken by the
        genesis-sacco dev server on this machine. Override with -Port.

    Logs stream to this terminal. In development, the login OTP is printed
    here rather than emailed - look for:

        DEV MODE - OTP for dev@example.com: 123456

    Stop with Ctrl+C.

.EXAMPLE
    .\scripts\run_api.ps1
    .\scripts\run_api.ps1 -Port 8000
#>
[CmdletBinding()]
param(
    [int]$Port = 8001,
    [switch]$NoReload
)

$ErrorActionPreference = 'Stop'

$ApiDir = Split-Path -Parent $PSScriptRoot
Set-Location $ApiDir

$python = Join-Path $ApiDir '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "No virtualenv at $python" }

$inUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($inUse) {
    $owner = Get-Process -Id $inUse[0].OwningProcess -ErrorAction SilentlyContinue
    throw "Port $Port is already in use by PID $($inUse[0].OwningProcess) ($($owner.ProcessName)). Pass -Port to pick another."
}

Write-Host "API      http://localhost:$Port" -ForegroundColor Green
Write-Host "Docs     http://localhost:$Port/docs"
Write-Host "Login    dev@example.com / devpassword1"
Write-Host "The OTP is printed below on sign-in (DEV MODE - OTP). Ctrl+C to stop.`n" -ForegroundColor Cyan

$uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port")
if (-not $NoReload) { $uvicornArgs += '--reload' }

& $python @uvicornArgs

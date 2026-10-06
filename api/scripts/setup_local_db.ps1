<#
.SYNOPSIS
    Set up the local development database: create role + database, migrate, seed.

.DESCRIPTION
    For a native PostgreSQL install (this machine has no Docker). Does what
    docker-compose would otherwise do:

        1. Creates the 'priori' role and 'prioritech' database if missing.
        2. Applies api/init.sql (extensions, trigger function, grants).
        3. Runs 'alembic upgrade head'.
        4. Seeds demo data and a login user.

    Prompts once for the PostgreSQL superuser password, which is needed only
    to create the role/database and enable extensions. Everything after that
    connects as 'priori' via DATABASE_URL in api/.env.

    Idempotent - re-running is safe.

.EXAMPLE
    .\scripts\setup_local_db.ps1
#>
[CmdletBinding()]
param(
    [string]$SuperUserPassword
)

$ErrorActionPreference = 'Stop'

# Mirrors docker-compose.yml and api/.env.
$DbName     = 'prioritech'
$DbUser     = 'priori'
$DbPassword = 'priori_dev_123'
$DbHost     = 'localhost'
$DbPort     = '5432'
$SuperUser  = 'postgres'

$ApiDir = Split-Path -Parent $PSScriptRoot
Set-Location $ApiDir

$psql = 'C:\Program Files\PostgreSQL\16\bin\psql.exe'
if (-not (Test-Path $psql)) { throw "psql.exe not found at $psql" }

$python = Join-Path $ApiDir '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "No virtualenv at $python - run: pip install -r requirements.txt" }

if (-not $SuperUserPassword) {
    $secure = Read-Host "PostgreSQL '$SuperUser' password" -AsSecureString
    $SuperUserPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
}

# Run SQL as the superuser. $Database defaults to the maintenance database.
#
# Deliberately NO '2>&1' on any native command in this script: PowerShell 5.1
# wraps a native program's stderr in NativeCommandError records, which
# $ErrorActionPreference='Stop' then turns into a fatal error - even when the
# program exited 0. psql writes harmless NOTICEs (e.g. "extension already
# exists") to stderr on every re-run, so redirecting would break idempotence.
# Success is judged by exit code only; stderr flows to the console for the
# user to read.
function Invoke-SuperSql([string]$sql, [string]$Database = 'postgres') {
    $env:PGPASSWORD = $SuperUserPassword
    $out = & $psql -U $SuperUser -h $DbHost -p $DbPort -d $Database -v ON_ERROR_STOP=1 -tAc $sql
    if ($LASTEXITCODE -ne 0) { throw "psql failed (exit $LASTEXITCODE)." }
    return ($out | Out-String).Trim()
}

Write-Host "`n==> Creating role and database" -ForegroundColor Cyan

if ((Invoke-SuperSql "select 1 from pg_roles where rolname = '$DbUser'") -eq '1') {
    # Re-assert the password so it always matches .env.
    $null = Invoke-SuperSql "alter role $DbUser with login password '$DbPassword'"
    Write-Host "    Role '$DbUser' already exists."
} else {
    $null = Invoke-SuperSql "create role $DbUser with login password '$DbPassword' createdb"
    Write-Host "    Role '$DbUser' created."
}

if ((Invoke-SuperSql "select 1 from pg_database where datname = '$DbName'") -eq '1') {
    Write-Host "    Database '$DbName' already exists."
} else {
    $null = Invoke-SuperSql "create database $DbName owner $DbUser encoding 'UTF8'"
    Write-Host "    Database '$DbName' created."
}

# Extensions need superuser, so init.sql runs as postgres against the app db.
Write-Host "`n==> Applying init.sql" -ForegroundColor Cyan
$env:PGPASSWORD = $SuperUserPassword
# PGOPTIONS silences the "already exists, skipping" NOTICEs that CREATE
# EXTENSION IF NOT EXISTS emits on every re-run. They go to stderr, and any
# native stderr can surface as a NativeCommandError under PowerShell 5.1.
$env:PGOPTIONS = '-c client_min_messages=warning'
& $psql -U $SuperUser -h $DbHost -p $DbPort -d $DbName -v ON_ERROR_STOP=1 -f (Join-Path $ApiDir 'init.sql')
if ($LASTEXITCODE -ne 0) { throw "init.sql failed (exit $LASTEXITCODE)." }
Remove-Item Env:PGOPTIONS -ErrorAction SilentlyContinue

# Alembic creates tables as 'priori', so that role must own the schema.
$null = Invoke-SuperSql "alter schema public owner to $DbUser" -Database $DbName

Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
$SuperUserPassword = $null

# Alembic and the seeds read DATABASE_URL from api/.env.
Write-Host "`n==> Running migrations" -ForegroundColor Cyan
& $python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "alembic upgrade failed." }

Write-Host "`n==> Seeding demo data" -ForegroundColor Cyan
& $python -m scripts.seed_staging_demo
if ($LASTEXITCODE -ne 0) { throw "seed failed." }

Write-Host "`n==> Seeding local admin login" -ForegroundColor Cyan
& $python -m scripts.seed_user --email dev@example.com --password devpassword1 --first-name Local --last-name Dev --role admin
if ($LASTEXITCODE -ne 0) { throw "seed_user failed." }

Write-Host "`nReady. Login: dev@example.com / devpassword1" -ForegroundColor Green
Write-Host "Start the API:  .venv\Scripts\uvicorn app.main:app --reload`n"

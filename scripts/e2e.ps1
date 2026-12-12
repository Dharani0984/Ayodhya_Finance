param(
    [string]$DatabaseHost = $(if ($env:MYSQL_HOST) { $env:MYSQL_HOST } else { "127.0.0.1" }),
    [int]$DatabasePort = $(if ($env:MYSQL_PORT) { [int]$env:MYSQL_PORT } else { 3306 }),
    [string]$DatabaseUser = $(if ($env:MYSQL_USER) { $env:MYSQL_USER } else { "root" }),
    [string]$DatabasePassword = $(if ($env:MYSQL_ROOT_PASSWORD) { $env:MYSQL_ROOT_PASSWORD } else { $env:MYSQL_PASSWORD })
)

$ErrorActionPreference = "Stop"
$env:MYSQL_HOST = $DatabaseHost
$env:MYSQL_PORT = "$DatabasePort"
$env:MYSQL_USER = $DatabaseUser
if ($DatabasePassword) { $env:MYSQL_ROOT_PASSWORD = $DatabasePassword }
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$oldLocation = Get-Location
try {
    Set-Location (Join-Path $repoRoot "frontend")
    Write-Host "Playwright uses the configured local MySQL server (no Docker), creates fresh test databases, runs migrations and seed, then starts API and Vite."
    Write-Host "The UI cases use deterministic page fixtures where declared; this suite is not a human UAT sign-off."
    Write-Host "Set PLAYWRIGHT_CHROMIUM_PATH if the browser binary is outside Playwright's standard cache."
    npm run test:e2e
    if ($LASTEXITCODE -ne 0) { throw "Playwright suite failed or could not launch its browser (exit code $LASTEXITCODE)" }
} catch {
    Write-Error $_
    exit 1
} finally {
    Set-Location $oldLocation
}

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$oldLocation = Get-Location
try {
    Set-Location (Join-Path $repoRoot "frontend")
    Write-Host "Playwright starts a fresh MySQL-backed test schema, runs all module migrations and seed, then starts the API and Vite servers."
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

param(
    [string]$DatabaseHost = "127.0.0.1",
    [int]$DatabasePort = 3306,
    [string]$DatabaseUser = "root",
    [string]$DatabasePassword = $env:MYSQL_ROOT_PASSWORD,
    [string]$DatabasePrefix = "ayodhya"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }
if (-not $DatabasePassword) { $DatabasePassword = "local_dev_root_change_me" }
$encodedPassword = [Uri]::EscapeDataString($DatabasePassword)
$db = @{
    IDENTITY = "${DatabasePrefix}_identity"
    CUSTOMER = "${DatabasePrefix}_customer"
    LOS = "${DatabasePrefix}_los"
    AUDIT = "${DatabasePrefix}_audit"
    PRODUCT_POLICY = "${DatabasePrefix}_product_policy"
    DOCUMENTS = "${DatabasePrefix}_documents"
    INSURANCE = "${DatabasePrefix}_insurance"
    INTEGRATION_ADAPTER = "${DatabasePrefix}_integration_adapter"
}
foreach ($entry in $db.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable("$($entry.Key)_DATABASE_URL", "mysql+pymysql://${DatabaseUser}:$encodedPassword@${DatabaseHost}:${DatabasePort}/$($entry.Value)", "Process")
}
$env:MASTERS_DATABASE_URL = $env:LOS_DATABASE_URL
$env:NOTIFICATION_DATABASE_URL = $env:LOS_DATABASE_URL
$env:PYTHONPATH = (Join-Path $repoRoot "backend") + [IO.Path]::PathSeparator + $env:PYTHONPATH

$configs = @(
    "backend\services\identity\alembic.ini",
    "backend\services\customer\alembic.ini",
    "backend\services\los\alembic.ini",
    "backend\app\modules\audit\alembic.ini",
    "backend\app\modules\masters\alembic.ini",
    "backend\app\modules\notification\alembic.ini",
    "backend\app\modules\product_policy\alembic.ini",
    "backend\app\modules\documents\alembic.ini",
    "backend\app\modules\insurance\alembic.ini",
    "backend\app\modules\integration_adapter\alembic.ini"
)
$oldLocation = Get-Location
try {
    Set-Location $repoRoot
    foreach ($config in $configs) {
        Write-Host "Upgrading $config to head..."
        & $pythonPath -m alembic -c $config upgrade head
        if ($LASTEXITCODE -ne 0) { throw "Migration failed: $config (exit code $LASTEXITCODE)" }
    }
    Write-Host "All 10 migration roots upgraded to head."
} finally { Set-Location $oldLocation }

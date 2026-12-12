$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }
$databasePrefix = "ayodhya_e2e_$([Guid]::NewGuid().ToString('N').Substring(0,10))"
$databaseHost = if ($env:MYSQL_HOST) { $env:MYSQL_HOST } else { "127.0.0.1" }
$databasePort = if ($env:MYSQL_PORT) { [int]$env:MYSQL_PORT } else { 3306 }
$databaseUser = if ($env:MYSQL_USER) { $env:MYSQL_USER } else { "root" }
$databasePassword = if ($env:MYSQL_ROOT_PASSWORD) { $env:MYSQL_ROOT_PASSWORD } elseif ($env:MYSQL_PASSWORD) { $env:MYSQL_PASSWORD } else { "local_dev_root_change_me" }
$demoPassword = if ($env:DEMO_EMPLOYEE_PASSWORD) { $env:DEMO_EMPLOYEE_PASSWORD } else { "LocalDevPassword123!" }

& (Join-Path $PSScriptRoot "setup.ps1") -DatabasePrefix $databasePrefix -DatabaseHost $databaseHost -DatabasePort $databasePort -DatabaseUser $databaseUser -DatabasePassword $databasePassword -DemoPassword $demoPassword -SkipDocker -SkipLoginCheck
if ($LASTEXITCODE -ne 0) { throw "E2E MySQL migration and seed setup failed." }

$encodedPassword = [Uri]::EscapeDataString($databasePassword)
$databaseAuthority = "${databaseUser}:$encodedPassword@${databaseHost}:${databasePort}"
$databaseMap = @{ IDENTITY="identity"; CUSTOMER="customer"; LOS="los"; AUDIT="audit"; PRODUCT_POLICY="product_policy"; DOCUMENTS="documents"; INSURANCE="insurance"; INTEGRATION_ADAPTER="integration_adapter" }
foreach ($entry in $databaseMap.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable("$($entry.Key)_DATABASE_URL", "mysql+pymysql://${databaseAuthority}/${databasePrefix}_$($entry.Value)", "Process")
}
$env:MASTERS_DATABASE_URL = $env:LOS_DATABASE_URL
$env:NOTIFICATION_DATABASE_URL = $env:LOS_DATABASE_URL
$env:DEMO_EMPLOYEE_PASSWORD = $demoPassword
$env:SESSION_SECRET = "e2e-session-secret-that-is-long-enough-2026"
$env:SESSION_COOKIE_SECURE = "0"
$env:PYTHONPATH = (Join-Path $repoRoot "backend") + [IO.Path]::PathSeparator + $env:PYTHONPATH
Push-Location (Join-Path $repoRoot "backend")
try {
    & $pythonPath -m uvicorn ayodhya.api:app --host 127.0.0.1 --port 8000
    if ($LASTEXITCODE -ne 0) { throw "E2E backend exited with code $LASTEXITCODE." }
} finally { Pop-Location }

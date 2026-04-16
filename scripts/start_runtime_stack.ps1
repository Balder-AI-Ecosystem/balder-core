param(
    [string]$ListenHost,
    [int]$Port,
    [switch]$Public
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$runtimeConfigPath = Join-Path $repoRoot "config\runtime.json"

if (Test-Path $runtimeConfigPath) {
    $runtimeConfig = Get-Content $runtimeConfigPath -Raw | ConvertFrom-Json
} else {
    $runtimeConfig = $null
}

if (-not $PSBoundParameters.ContainsKey("ListenHost")) {
    $ListenHost = if ($runtimeConfig -and $runtimeConfig.service_host) { [string]$runtimeConfig.service_host } else { "0.0.0.0" }
}
if (-not $PSBoundParameters.ContainsKey("Port")) {
    $Port = if ($runtimeConfig -and $runtimeConfig.service_port) { [int]$runtimeConfig.service_port } else { 8002 }
}
if ($Public) {
    $ListenHost = "0.0.0.0"
}

$healthUrl = "http://127.0.0.1:$Port/health"
try {
    $existing = Invoke-WebRequest -UseBasicParsing $healthUrl -TimeoutSec 2
    if ($existing.StatusCode -eq 200) {
        Write-Host "Runtime API is already healthy on port $Port. No new process started."
        exit 0
    }
} catch {
}

Push-Location $repoRoot
try {
    & python -m ecosystem.runtime.bootstrap --reason "cli_start" | Out-Null
} finally {
    Pop-Location
}

python -m uvicorn apps.api:app --host $ListenHost --port $Port

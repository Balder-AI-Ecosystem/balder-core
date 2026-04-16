param(
    [int]$Port = 8002,
    [string]$ListenHost = "127.0.0.1",
    [switch]$Public,
    [switch]$StartGuiBroker,
    [int]$HealthTimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$powershellExe = (Get-Command powershell.exe).Source
$serviceScript = Join-Path $repoRoot "scripts\run_runtime_service.ps1"
$guiBrokerScript = Join-Path $repoRoot "scripts\start_gui_broker.ps1"
$serviceStatePath = Join-Path $repoRoot "runtime\state\runtime_service_status.json"
$healthUrl = "http://127.0.0.1:$Port/health"
$dashboardUrl = "http://127.0.0.1:$Port/dashboard"
$readinessUrl = "http://127.0.0.1:$Port/evals/product-readiness/latest"
$watchdogUrl = "http://127.0.0.1:$Port/runtime/watchdog"
$extensionPath = Join-Path $repoRoot "browser_extension\coccoc_jarvis_bridge"

if ($Public) {
    $ListenHost = "0.0.0.0"
}

function Test-HealthyEndpoint {
    param(
        [string]$Url
    )

    try {
        $response = Invoke-WebRequest -UseBasicParsing $Url -TimeoutSec 2
        return $response.StatusCode -eq 200
    } catch {
        return $false
    }
}

function Get-JsonOrNull {
    param(
        [string]$Url
    )

    try {
        return Invoke-RestMethod -Method Get -Uri $Url -TimeoutSec 5
    } catch {
        return $null
    }
}

function Start-GuiBrokerIfRequested {
    if (-not $StartGuiBroker) {
        return
    }

    Write-Host "Starting GUI broker in interactive session..."
    & $powershellExe -NoProfile -ExecutionPolicy Bypass -File "`"$guiBrokerScript`""
}

function Start-RuntimeSupervisor {
    if (Test-HealthyEndpoint -Url $healthUrl) {
        Write-Host "Runtime API is already healthy on port $Port."
        return
    }

    $argumentList = @(
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", "`"$serviceScript`"",
        "-ListenHost", $ListenHost,
        "-Port", "$Port"
    )
    if ($Public) {
        $argumentList += "-Public"
    }

    Write-Host "Starting runtime supervisor on ${ListenHost}:$Port..."
    Start-Process -FilePath $powershellExe `
        -ArgumentList $argumentList `
        -WorkingDirectory $repoRoot `
        -WindowStyle Hidden | Out-Null
}

function Wait-ForHealthyRuntime {
    $deadline = (Get-Date).AddSeconds($HealthTimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-HealthyEndpoint -Url $healthUrl) {
            return $true
        }
        Start-Sleep -Seconds 2
    }
    return $false
}

Start-GuiBrokerIfRequested
Start-RuntimeSupervisor

if (-not (Wait-ForHealthyRuntime)) {
    Write-Host ""
    Write-Host "Runtime did not become healthy within $HealthTimeoutSeconds second(s)." -ForegroundColor Red
    if (Test-Path $serviceStatePath) {
        Write-Host "Latest runtime service state:"
        Get-Content $serviceStatePath
    }
    exit 1
}

$readiness = Get-JsonOrNull -Url $readinessUrl
$watchdog = Get-JsonOrNull -Url $watchdogUrl

Write-Host ""
Write-Host "JARVIS Windows demo is ready." -ForegroundColor Green
Write-Host "Dashboard : $dashboardUrl"
Write-Host "Health    : $healthUrl"
Write-Host "Chat      : use the floating widget in /dashboard"
Write-Host "Port      : $Port"
Write-Host "Bind host : $ListenHost"

if ($readiness) {
    Write-Host "Readiness : $($readiness.overall_status) - $($readiness.summary)"
}
if ($watchdog) {
    Write-Host "Watchdog  : $($watchdog.status) - $($watchdog.message)"
}

if ($StartGuiBroker) {
    Write-Host "GUI broker: requested"
    Write-Host "Extension : load unpacked from $extensionPath"
}

if ($Public) {
    Write-Warning "Public mode exposes the API on the configured network interface. Use only on a trusted LAN for customer demos."
} else {
    Write-Host "Mode      : local-only demo path (recommended for first customer show)."
}

Write-Host ""
Write-Host "Recommended next checks:"
Write-Host "1. Open $dashboardUrl"
Write-Host "2. Verify /runtime/watchdog and /evals/product-readiness/latest"
Write-Host "3. If browser automation is part of the demo, load the Chromium extension and keep GUI broker running"

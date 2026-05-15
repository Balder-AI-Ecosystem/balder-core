param(
    [string]$ListenHost,
    [int]$Port,
    [switch]$Public,
    [int]$RestartDelaySeconds,
    [int]$UnhealthyGraceCycles
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$runtimeConfigPath = Join-Path $repoRoot "config\runtime.json"
$statePath = Join-Path $repoRoot "runtime\state\runtime_service_status.json"
$bootstrapStatePath = Join-Path $repoRoot "runtime\state\runtime_bootstrap_status.json"
$logDir = Join-Path $repoRoot "runtime\logs"
$logPath = Join-Path $logDir "runtime_service_supervisor.log"
$venvPythonPath = Join-Path $repoRoot "venv\Scripts\python.exe"

# Allow Ollama to accept requests from the local API process.
$env:OLLAMA_ORIGINS = "*"

New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function Resolve-PythonExe {
    if (Test-Path $venvPythonPath) {
        return $venvPythonPath
    }
    return (Get-Command python.exe -ErrorAction Stop).Source
}

$pythonExe = Resolve-PythonExe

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
if (-not $PSBoundParameters.ContainsKey("RestartDelaySeconds")) {
    $RestartDelaySeconds = if ($runtimeConfig -and $runtimeConfig.service_restart_delay_seconds) { [int]$runtimeConfig.service_restart_delay_seconds } else { 5 }
}
if (-not $PSBoundParameters.ContainsKey("UnhealthyGraceCycles")) {
    $UnhealthyGraceCycles = if ($runtimeConfig -and $runtimeConfig.service_unhealthy_grace_cycles) { [int]$runtimeConfig.service_unhealthy_grace_cycles } else { 3 }
}
if ($Public) {
    $ListenHost = "0.0.0.0"
}

function Write-ServiceState {
    param(
        [string]$Status,
        [string]$Message,
        [int]$RestartCount,
        [string]$LastStartAt,
        [Nullable[int]]$LastExitCode,
        [int]$ConsecutiveUnhealthyChecks
    )

    $payload = [ordered]@{
        updated_at = (Get-Date).ToUniversalTime().ToString("o")
        status = $Status
        message = $Message
        host = $ListenHost
        port = $Port
        restart_delay_seconds = $RestartDelaySeconds
        unhealthy_grace_cycles = $UnhealthyGraceCycles
        consecutive_unhealthy_checks = $ConsecutiveUnhealthyChecks
        restart_count = $RestartCount
        last_start_at = $LastStartAt
        last_exit_code = $LastExitCode
        supervisor_pid = $PID
        health_url = "http://127.0.0.1:$Port/health"
    }

    $payload | ConvertTo-Json -Depth 5 | Set-Content -Path $statePath -Encoding UTF8
}

function Test-HealthyEndpoint {
    try {
        $response = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$Port/health" -TimeoutSec 2
        return $response.StatusCode -eq 200
    } catch {
        return $false
    }
}

function Test-PortOccupied {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        $connected = $iar.AsyncWaitHandle.WaitOne(500, $false)
        if ($connected -and $client.Connected) {
            $client.EndConnect($iar)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Invoke-RuntimeBootstrap {
    param(
        [string]$Reason
    )

    $startedAt = (Get-Date).ToUniversalTime().ToString("o")
    Add-Content -Path $logPath -Value "[$startedAt] Running runtime bootstrap ($Reason)."
    Push-Location $repoRoot
    try {
        & $pythonExe -m ecosystem.runtime.bootstrap --reason $Reason | Out-Null
        $exitCode = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    $snapshot = $null
    if (Test-Path $bootstrapStatePath) {
        try {
            $snapshot = Get-Content -Path $bootstrapStatePath -Raw | ConvertFrom-Json
        } catch {
            $snapshot = $null
        }
    }

    if ($snapshot) {
        $summary = "[$((Get-Date).ToUniversalTime().ToString('o'))] Bootstrap result=$($snapshot.overall_status) action=$($snapshot.action) docker_ready=$($snapshot.docker_ready) detail=$($snapshot.action_detail)"
        Add-Content -Path $logPath -Value $summary
    } else {
        Add-Content -Path $logPath -Value "[$((Get-Date).ToUniversalTime().ToString('o'))] Bootstrap exited with code $exitCode but no snapshot was written."
    }

    return @{
        exit_code = $exitCode
        snapshot = $snapshot
    }
}

$restartCount = 0
$lastStartAt = $null
$lastExitCode = $null
$consecutiveUnhealthyChecks = 0
$apiProcess = $null

try {
    $startupBootstrap = Invoke-RuntimeBootstrap -Reason "supervisor_attach"
    while ($true) {
        if (Test-HealthyEndpoint) {
            $consecutiveUnhealthyChecks = 0
            Write-ServiceState -Status "running" -Message "Healthy runtime detected. Supervisor is monitoring the configured port." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
            Start-Sleep -Seconds $RestartDelaySeconds
            continue
        }

        if (Test-PortOccupied) {
            $consecutiveUnhealthyChecks += 1
            if ($consecutiveUnhealthyChecks -lt $UnhealthyGraceCycles) {
                Write-ServiceState -Status "starting" -Message "Runtime health probe is warming up on an occupied port. Supervisor is waiting for the grace window before declaring a block." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
                Add-Content -Path $logPath -Value "[$((Get-Date).ToUniversalTime().ToString('o'))] Port $Port is occupied without a healthy endpoint. Grace check $consecutiveUnhealthyChecks/$UnhealthyGraceCycles."
            } else {
                Write-ServiceState -Status "blocked" -Message "Configured runtime port is occupied by another process and the health endpoint is not responding after the grace window." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
                Add-Content -Path $logPath -Value "[$((Get-Date).ToUniversalTime().ToString('o'))] Port $Port is occupied by another process without a healthy runtime endpoint after $consecutiveUnhealthyChecks checks."
            }
            Start-Sleep -Seconds $RestartDelaySeconds
            continue
        }

        $consecutiveUnhealthyChecks = 0
        $lastStartAt = (Get-Date).ToUniversalTime().ToString("o")
        $bootstrap = Invoke-RuntimeBootstrap -Reason "supervisor_start"
        $startMessage = "Starting runtime API."
        if ($bootstrap.snapshot -and $bootstrap.snapshot.overall_status -eq "blocked") {
            $startMessage = "Starting runtime API while bootstrap keeps waiting on Docker LAB readiness."
        }
        Write-ServiceState -Status "starting" -Message $startMessage -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
        Add-Content -Path $logPath -Value "[$lastStartAt] Starting runtime API on ${ListenHost}:$Port."

        $apiProcess = Start-Process -FilePath $pythonExe -ArgumentList @("-m", "uvicorn", "apps.api:app", "--host", $ListenHost, "--port", "$Port") -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru
        while (-not $apiProcess.HasExited) {
            if (Test-HealthyEndpoint) {
                $consecutiveUnhealthyChecks = 0
                Write-ServiceState -Status "running" -Message "Healthy runtime detected. Supervisor is monitoring the configured port." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
            } else {
                $consecutiveUnhealthyChecks += 1
                if ($consecutiveUnhealthyChecks -lt $UnhealthyGraceCycles) {
                    Write-ServiceState -Status "starting" -Message "Runtime API process is booting and the health probe is still warming up." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
                } else {
                    Write-ServiceState -Status "blocked" -Message "Runtime API process is alive but the health endpoint did not recover within the grace window." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
                }
            }
            Start-Sleep -Seconds $RestartDelaySeconds
            $apiProcess.Refresh()
        }
        $lastExitCode = $apiProcess.ExitCode
        $apiProcess = $null

        if ($lastExitCode -eq 0) {
            Write-ServiceState -Status "stopped" -Message "Runtime API exited cleanly." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
            Add-Content -Path $logPath -Value "[$((Get-Date).ToUniversalTime().ToString('o'))] Runtime API exited cleanly."
            break
        }

        $restartCount += 1
        Write-ServiceState -Status "restarting" -Message "Runtime API exited unexpectedly. Supervisor will restart it." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
        Add-Content -Path $logPath -Value "[$((Get-Date).ToUniversalTime().ToString('o'))] Runtime API exited with code $lastExitCode. Restarting in $RestartDelaySeconds second(s)."
        Start-Sleep -Seconds $RestartDelaySeconds
    }
} finally {
    if (-not (Test-Path $statePath)) {
        Write-ServiceState -Status "stopped" -Message "Runtime service supervisor stopped." -RestartCount $restartCount -LastStartAt $lastStartAt -LastExitCode $lastExitCode -ConsecutiveUnhealthyChecks $consecutiveUnhealthyChecks
    }
    if ($apiProcess -and -not $apiProcess.HasExited) {
        Stop-Process -Id $apiProcess.Id -Force -ErrorAction SilentlyContinue
    }
}

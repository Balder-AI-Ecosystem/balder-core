param(
    [string]$RuntimeTaskName = "JARVIS Runtime Stack",
    [string]$GuiBrokerTaskName = "JARVIS GUI Broker",
    [int]$Port = 8002,
    [int]$HealthTimeoutSeconds = 60,
    [int]$GuiBrokerTimeoutSeconds = 20
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$powershellExe = (Get-Command powershell.exe).Source
$runtimeScript = Join-Path $repoRoot "scripts\run_runtime_service.ps1"
$guiBrokerScript = Join-Path $repoRoot "scripts\start_gui_broker.ps1"
$runtimeStatePath = Join-Path $repoRoot "runtime\state\runtime_service_status.json"
$guiBrokerStatePath = Join-Path $repoRoot "runtime\state\gui_broker\status.json"

function Read-JsonObject {
    param(
        [string]$Path
    )

    if (-not (Test-Path $Path)) {
        return $null
    }
    try {
        return Get-Content -Path $Path -Raw | ConvertFrom-Json
    } catch {
        return $null
    }
}

function Get-TrackedPid {
    param(
        [object]$Payload,
        [string[]]$Keys
    )

    if (-not $Payload) {
        return $null
    }
    foreach ($key in $Keys) {
        $value = $Payload.$key
        if ("$value" -match '^\d+$') {
            return [int]$value
        }
    }
    return $null
}

function Wait-ProcessExit {
    param(
        [int]$ProcessId,
        [int]$TimeoutSeconds = 15
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)) {
            return $true
        }
        Start-Sleep -Milliseconds 500
    }
    return (-not (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue))
}

function Stop-TrackedProcess {
    param(
        [string]$Path,
        [string]$Label,
        [string[]]$PidKeys
    )

    $payload = Read-JsonObject -Path $Path
    $trackedPid = Get-TrackedPid -Payload $payload -Keys $PidKeys
    if (-not $trackedPid) {
        return $null
    }
    $process = Get-Process -Id $trackedPid -ErrorAction SilentlyContinue
    if (-not $process) {
        return $trackedPid
    }
    Write-Host "Stopping $Label process $trackedPid."
    Stop-Process -Id $trackedPid -Force -ErrorAction SilentlyContinue
    [void](Wait-ProcessExit -ProcessId $trackedPid)
    return $trackedPid
}

function Get-LiveTrackedProcessId {
    param(
        [string]$Path,
        [string[]]$PidKeys
    )

    $payload = Read-JsonObject -Path $Path
    $trackedPid = Get-TrackedPid -Payload $payload -Keys $PidKeys
    if (-not $trackedPid) {
        return $null
    }
    if (-not (Get-Process -Id $trackedPid -ErrorAction SilentlyContinue)) {
        return $null
    }
    return $trackedPid
}

function Wait-LiveTrackedProcess {
    param(
        [string]$Path,
        [string[]]$PidKeys,
        [int]$TimeoutSeconds = 10
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $trackedPid = Get-LiveTrackedProcessId -Path $Path -PidKeys $PidKeys
        if ($trackedPid) {
            return $trackedPid
        }
        Start-Sleep -Seconds 1
    }
    return $null
}

function Get-ScheduledTaskSafe {
    param(
        [string]$TaskName
    )

    if (-not (Get-Command Get-ScheduledTask -ErrorAction SilentlyContinue)) {
        return $null
    }
    try {
        return Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
    } catch {
        return $null
    }
}

function Stop-ScheduledTaskSafe {
    param(
        [string]$TaskName
    )

    $task = Get-ScheduledTaskSafe -TaskName $TaskName
    if (-not $task) {
        return $false
    }
    try {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    } catch {
    }
    return $true
}

function Stop-PortListeners {
    param(
        [int]$Port
    )

    if (-not (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue)) {
        return @()
    }
    try {
        $pids = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop |
            Select-Object -ExpandProperty OwningProcess -Unique
    } catch {
        return @()
    }

    $stopped = @()
    foreach ($processId in $pids) {
        if (-not $processId -or $processId -eq $PID) {
            continue
        }
        Write-Host "Stopping listener process $processId on port $Port."
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
        [void](Wait-ProcessExit -ProcessId $processId)
        $stopped += [int]$processId
    }
    return $stopped
}

function Start-ManagedComponent {
    param(
        [string]$TaskName,
        [scriptblock]$FallbackStart,
        [string]$Label
    )

    $task = Get-ScheduledTaskSafe -TaskName $TaskName
    if ($task) {
        try {
            Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
            Write-Host "Started $Label via scheduled task '$TaskName'."
            return "scheduled_task"
        } catch {
            Write-Warning "Failed to start scheduled task '$TaskName' for $Label. Falling back to script start."
        }
    }
    & $FallbackStart
    Write-Host "Started $Label via fallback script."
    return "script"
}

function Wait-Health {
    param(
        [int]$Port,
        [int]$TimeoutSeconds
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $healthUrl = "http://127.0.0.1:$Port/health"
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
            if ($response.status -eq "ok") {
                return $response
            }
        } catch {
        }
        Start-Sleep -Seconds 2
    }
    return $null
}

function Wait-GuiBroker {
    param(
        [string]$Path,
        [int]$TimeoutSeconds
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $payload = Read-JsonObject -Path $Path
        if ($payload -and "$($payload.status)".ToLowerInvariant() -eq "running") {
            return $payload
        }
        Start-Sleep -Seconds 1
    }
    return $null
}

[void](Stop-ScheduledTaskSafe -TaskName $RuntimeTaskName)
[void](Stop-ScheduledTaskSafe -TaskName $GuiBrokerTaskName)
Start-Sleep -Seconds 1

$stoppedRuntimeSupervisorPid = Stop-TrackedProcess -Path $runtimeStatePath -Label "runtime supervisor" -PidKeys @("supervisor_pid")
$stoppedGuiBrokerPid = Stop-TrackedProcess -Path $guiBrokerStatePath -Label "GUI broker" -PidKeys @("pid")
$stoppedPortPids = Stop-PortListeners -Port $Port

$startGuiBrokerFallback = {
    & $powershellExe -NoProfile -ExecutionPolicy Bypass -File $guiBrokerScript
}

$startRuntimeFallback = {
    Start-Process -FilePath $powershellExe `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$runtimeScript`"") `
        -WorkingDirectory $repoRoot `
        -WindowStyle Hidden | Out-Null
}

$guiStartMode = Start-ManagedComponent -TaskName $GuiBrokerTaskName -Label "GUI broker" -FallbackStart {
    & $startGuiBrokerFallback
}
$runtimeStartMode = Start-ManagedComponent -TaskName $RuntimeTaskName -Label "runtime supervisor" -FallbackStart {
    & $startRuntimeFallback
}

$runtimeSupervisorPid = Wait-LiveTrackedProcess -Path $runtimeStatePath -PidKeys @("supervisor_pid") -TimeoutSeconds 8
if (-not $runtimeSupervisorPid) {
    Write-Warning "Runtime start did not leave a live supervisor process. Falling back to direct script start."
    $extraStoppedPids = Stop-PortListeners -Port $Port
    if ($extraStoppedPids) {
        $stoppedPortPids += @($extraStoppedPids)
    }
    & $startRuntimeFallback
    $runtimeStartMode = "script_fallback"
    $runtimeSupervisorPid = Wait-LiveTrackedProcess -Path $runtimeStatePath -PidKeys @("supervisor_pid") -TimeoutSeconds 8
}

$guiBrokerStatus = Wait-GuiBroker -Path $guiBrokerStatePath -TimeoutSeconds $GuiBrokerTimeoutSeconds
$health = Wait-Health -Port $Port -TimeoutSeconds $HealthTimeoutSeconds
$runtimeState = Read-JsonObject -Path $runtimeStatePath

$summary = [ordered]@{
    updated_at = (Get-Date).ToUniversalTime().ToString("o")
    runtime_start_mode = $runtimeStartMode
    gui_broker_start_mode = $guiStartMode
    stopped_runtime_supervisor_pid = $stoppedRuntimeSupervisorPid
    stopped_gui_broker_pid = $stoppedGuiBrokerPid
    stopped_listener_pids = @($stoppedPortPids)
    runtime_service = $runtimeState
    gui_broker = if ($guiBrokerStatus) { $guiBrokerStatus } else { Read-JsonObject -Path $guiBrokerStatePath }
    health = $health
}

$summary | ConvertTo-Json -Depth 6

if (-not $health) {
    throw "Runtime API did not become healthy on port $Port within $HealthTimeoutSeconds second(s)."
}

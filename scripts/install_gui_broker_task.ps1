param(
    [string]$TaskName = "JARVIS GUI Broker",
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonExe) {
    $pythonExe = (Get-Command python.exe).Source
}
$brokerScript = Join-Path $repoRoot "scripts\run_gui_broker.py"
$userId = if ($env:USERDOMAIN) { "$($env:USERDOMAIN)\$($env:USERNAME)" } else { $env:USERNAME }

$argumentList = @("`"$brokerScript`"")
$action = New-ScheduledTaskAction -Execute $pythonExe -Argument ($argumentList -join " ") -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Highest
try {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null
} catch {
    $isAccessDenied = $_.Exception.Message -like "*Access is denied*"
    if (-not $isAccessDenied) {
        throw
    }
    $principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null
}

if ($RunNow) {
    Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
}

Write-Host "Installed scheduled task '$TaskName'."

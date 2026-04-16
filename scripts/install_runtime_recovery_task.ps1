param(
    [ValidateSet("Login", "Startup")]
    [string]$Mode = "Login",
    [string]$TaskName = "JARVIS Runtime Recovery",
    [int]$IntervalMinutes = 5,
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$powershellExe = (Get-Command powershell.exe).Source
$recoveryScript = Join-Path $repoRoot "scripts\runtime_recovery_check.ps1"
$argumentList = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", "`"$recoveryScript`"",
    "-StartIfNeeded"
)

$action = New-ScheduledTaskAction -Execute $powershellExe -Argument ($argumentList -join " ") -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes ([Math]::Max(1, $IntervalMinutes))) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1)

if ($Mode -eq "Startup") {
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
} else {
    $userId = if ($env:USERDOMAIN) { "$($env:USERDOMAIN)\$($env:USERNAME)" } else { $env:USERNAME }
    $principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Highest
}

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null

if ($RunNow) {
    Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
}

Write-Host "Installed scheduled task '$TaskName' in mode '$Mode' with interval ${IntervalMinutes}m."

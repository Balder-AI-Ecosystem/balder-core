param(
    [ValidateSet("Login", "Startup")]
    [string]$Mode = "Login",
    [string]$TaskName = "JARVIS Runtime Stack",
    [switch]$Public,
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$powershellExe = (Get-Command powershell.exe).Source
$serviceScript = Join-Path $repoRoot "scripts\run_runtime_service.ps1"
$argumentList = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", "`"$serviceScript`""
)
if ($Public) {
    $argumentList += "-Public"
}

$action = New-ScheduledTaskAction -Execute $powershellExe -Argument ($argumentList -join " ") -WorkingDirectory $repoRoot
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1)

if ($Mode -eq "Startup") {
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
} else {
    $userId = if ($env:USERDOMAIN) { "$($env:USERDOMAIN)\$($env:USERNAME)" } else { $env:USERNAME }
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
    $principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Highest
}

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null

if ($RunNow) {
    Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
}

Write-Host "Installed scheduled task '$TaskName' in mode '$Mode'."

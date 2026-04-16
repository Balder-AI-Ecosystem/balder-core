param(
    [string]$TaskName = "JARVIS Runtime Recovery"
)

$ErrorActionPreference = "Stop"

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop
    Write-Host "Uninstalled scheduled task '$TaskName'."
} else {
    Write-Host "Scheduled task '$TaskName' was not installed."
}

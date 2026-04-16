param(
    [string]$TaskName = "JARVIS Runtime Stack"
)

$ErrorActionPreference = "Stop"

try {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop
    Write-Host "Removed scheduled task '$TaskName'."
} catch {
    Write-Host "Scheduled task '$TaskName' was not present."
}

param(
    [string]$LauncherName = "JARVIS Runtime Recovery",
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$recoveryScript = Join-Path $repoRoot "scripts\runtime_recovery_check.ps1"

Push-Location $repoRoot
try {
    & python -m ecosystem.runtime.windows_startup install-recovery --name $LauncherName
    if ($RunNow) {
        Start-Process -FilePath "powershell.exe" `
            -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $recoveryScript, "-StartIfNeeded", "-Reason", "manual_startup_install") `
            -WorkingDirectory $repoRoot `
            -WindowStyle Hidden
    }
} finally {
    Pop-Location
}

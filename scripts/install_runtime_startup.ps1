param(
    [string]$LauncherName = "JARVIS Runtime Stack",
    [switch]$Public,
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$serviceScript = Join-Path $repoRoot "scripts\run_runtime_service.ps1"

Push-Location $repoRoot
try {
    $arguments = @("-m", "ecosystem.runtime.windows_startup", "install-runtime", "--name", $LauncherName)
    if ($Public) {
        $arguments += "--public"
    }
    & python @arguments
    if ($RunNow) {
        Start-Process -FilePath "powershell.exe" `
            -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $serviceScript) `
            -WorkingDirectory $repoRoot `
            -WindowStyle Hidden
    }
} finally {
    Pop-Location
}

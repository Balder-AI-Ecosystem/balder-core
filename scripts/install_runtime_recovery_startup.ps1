param(
    [string]$LauncherName = "JARVIS Runtime Recovery",
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$recoveryScript = Join-Path $repoRoot "scripts\runtime_recovery_check.ps1"
$venvPythonPath = Join-Path $repoRoot "venv\Scripts\python.exe"

function Resolve-PythonExe {
    if (Test-Path $venvPythonPath) {
        return $venvPythonPath
    }
    return (Get-Command python.exe -ErrorAction Stop).Source
}

$pythonExe = Resolve-PythonExe

Push-Location $repoRoot
try {
    & $pythonExe -m ecosystem.runtime.windows_startup install-recovery --name $LauncherName
    if ($RunNow) {
        Start-Process -FilePath "powershell.exe" `
            -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $recoveryScript, "-StartIfNeeded", "-Reason", "manual_startup_install") `
            -WorkingDirectory $repoRoot `
            -WindowStyle Hidden
    }
} finally {
    Pop-Location
}

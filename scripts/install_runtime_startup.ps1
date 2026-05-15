param(
    [string]$LauncherName = "JARVIS Runtime Stack",
    [switch]$Public,
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$serviceScript = Join-Path $repoRoot "scripts\run_runtime_service.ps1"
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
    $arguments = @("-m", "ecosystem.runtime.windows_startup", "install-runtime", "--name", $LauncherName)
    if ($Public) {
        $arguments += "--public"
    }
    & $pythonExe @arguments
    if ($RunNow) {
        Start-Process -FilePath "powershell.exe" `
            -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $serviceScript) `
            -WorkingDirectory $repoRoot `
            -WindowStyle Hidden
    }
} finally {
    Pop-Location
}

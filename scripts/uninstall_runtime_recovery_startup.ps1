param(
    [string]$LauncherName = "JARVIS Runtime Recovery"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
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
    & $pythonExe -m ecosystem.runtime.windows_startup remove --name $LauncherName
} finally {
    Pop-Location
}

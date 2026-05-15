param(
    [switch]$StartIfNeeded,
    [string]$Reason = "scheduled_recovery"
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
    $arguments = @("-m", "ecosystem.runtime.service_recovery", "--reason", $Reason)
    if ($StartIfNeeded) {
        $arguments += "--start-if-needed"
    }
    & $pythonExe @arguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}

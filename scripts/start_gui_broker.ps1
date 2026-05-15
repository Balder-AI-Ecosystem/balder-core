param()

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPythonwPath = Join-Path $repoRoot "venv\Scripts\pythonw.exe"
$venvPythonPath = Join-Path $repoRoot "venv\Scripts\python.exe"
$pythonExe = $null
if (Test-Path $venvPythonwPath) {
    $pythonExe = $venvPythonwPath
} elseif (Test-Path $venvPythonPath) {
    $pythonExe = $venvPythonPath
} else {
    $pythonExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
}
if (-not $pythonExe) {
    $pythonExe = (Get-Command python.exe -ErrorAction Stop).Source
}
$brokerScript = Join-Path $repoRoot "scripts\run_gui_broker.py"

Start-Process -FilePath $pythonExe `
    -ArgumentList @("`"$brokerScript`"") `
    -WorkingDirectory $repoRoot

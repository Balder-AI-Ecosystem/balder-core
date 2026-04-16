param()

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonExe) {
    $pythonExe = (Get-Command python.exe).Source
}
$brokerScript = Join-Path $repoRoot "scripts\run_gui_broker.py"

Start-Process -FilePath $pythonExe `
    -ArgumentList @("`"$brokerScript`"") `
    -WorkingDirectory $repoRoot

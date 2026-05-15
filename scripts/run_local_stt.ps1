$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
$hostName = if ($env:AUTOBOT_LOCAL_STT_HOST) { $env:AUTOBOT_LOCAL_STT_HOST } else { "127.0.0.1" }
$port = if ($env:AUTOBOT_LOCAL_STT_PORT) { $env:AUTOBOT_LOCAL_STT_PORT } else { "8765" }

if (Test-Path $venvPythonPath) {
    & $venvPythonPath -m uvicorn apps.local_stt_api:app --host $hostName --port $port
} else {
    python -m uvicorn apps.local_stt_api:app --host $hostName --port $port
}
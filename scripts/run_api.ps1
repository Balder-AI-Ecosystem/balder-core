$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPythonPath = Join-Path $repoRoot "venv\Scripts\python.exe"

# Allow Ollama to accept requests from the local API process.
# Without this, Ollama may return 403 Forbidden on certain request patterns.
$env:OLLAMA_ORIGINS = "*"

if (Test-Path $venvPythonPath) {
	& $venvPythonPath -m apps.api
} else {
	python -m apps.api
}

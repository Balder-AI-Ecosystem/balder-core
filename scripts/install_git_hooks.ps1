param()

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$gitDir = Join-Path $repoRoot ".git"

if (-not (Test-Path $gitDir)) {
    throw "Git repository not found at $gitDir"
}

$hooksDir = Join-Path $gitDir "hooks"
$hookPath = Join-Path $hooksDir "pre-commit"

$hookContent = @'
#!/bin/sh

BLOCKED="config/credentials.json .env config/token.json"

for f in $BLOCKED; do
    if git diff --cached --name-only | grep -qx "$f"; then
        echo "ERROR: Sensitive file staged for commit: $f"
        echo "Remove it with: git reset HEAD $f"
        exit 1
    fi
done
'@

New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null
Set-Content -Path $hookPath -Value $hookContent -Encoding Ascii
Write-Host "Installed pre-commit hook at $hookPath"
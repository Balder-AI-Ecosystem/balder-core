param(
    [string]$LauncherName = "JARVIS Runtime Recovery"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $repoRoot
try {
    & python -m ecosystem.runtime.windows_startup remove --name $LauncherName
} finally {
    Pop-Location
}

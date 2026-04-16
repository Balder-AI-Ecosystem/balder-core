param(
    [switch]$StartIfNeeded,
    [string]$Reason = "scheduled_recovery"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $repoRoot
try {
    $arguments = @("-m", "ecosystem.runtime.service_recovery", "--reason", $Reason)
    if ($StartIfNeeded) {
        $arguments += "--start-if-needed"
    }
    & python @arguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}

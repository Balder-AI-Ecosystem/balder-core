#Requires -RunAsAdministrator
# Replaces the large Gemma4 26b MoE weight blob on D: with a symlink to the copy on C:.
# Prerequisite: weights already at C:\Ollama\gemma4_26b_moe_weights\sha256-2a4037e9bb7f5184164dddfe4dbc02c558d9b80fa59f0a9cbdf698ae5b003b8c
$ErrorActionPreference = 'Stop'
$blobDir = Join-Path $PSScriptRoot 'ollama_models\blobs'
$name = 'sha256-2a4037e9bb7f5184164dddfe4dbc02c558d9b80fa59f0a9cbdf698ae5b003b8c'
$target = Join-Path 'C:\Ollama\gemma4_26b_moe_weights' $name
$link = Join-Path $blobDir $name
if (-not (Test-Path $target)) {
    throw "Missing C: copy. Expected: $target"
}
if (-not (Test-Path $blobDir)) {
    throw "Missing blobs dir: $blobDir"
}
if (Test-Path $link) {
    $item = Get-Item -LiteralPath $link -Force
    if ($item.LinkType -eq 'SymbolicLink' -and $item.Target -contains $target) {
        Write-Host "Already symlinked to C:. Nothing to do."
        exit 0
    }
    Write-Host "Removing existing file at D: (will use C: via symlink)..."
    Remove-Item -LiteralPath $link -Force
}
New-Item -ItemType SymbolicLink -Path $link -Target $target | Out-Null
Write-Host "OK: $link -> $target"
Write-Host "Restart Ollama if it was running, then: ollama run gemma4:26b-moe-iq3xs"

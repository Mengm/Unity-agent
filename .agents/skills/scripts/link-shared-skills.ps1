$ErrorActionPreference = 'Stop'
$skills = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$repo = Split-Path (Split-Path $skills)
$claude = Join-Path $repo '.claude'
$link = Join-Path $claude 'skills'

if ((Get-Item -LiteralPath $skills).LinkType) {
    throw "Expected a physical skill directory: $skills"
}
if (!(Test-Path -LiteralPath $claude)) {
    New-Item -ItemType Directory -Path $claude | Out-Null
}
if ((Get-Item -LiteralPath $claude -Force).LinkType) {
    throw "Refusing to modify a redirected .claude directory: $claude"
}
$existing = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
if ($existing) {
    if ($existing.LinkType -ne 'Junction' -or $existing.Target -notcontains $skills) {
        throw "Existing path conflicts with the shared skill directory: $link"
    }
} else {
    New-Item -ItemType Junction -Path $link -Target $skills | Out-Null
}
Write-Host "Claude Code and Codex share $skills"

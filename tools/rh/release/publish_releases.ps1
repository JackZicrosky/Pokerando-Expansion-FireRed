﻿# Publishes every Pokérando Expansion FireRed (formerly FireRed Expansion Randomizer) version as a public GitHub Release.
# Run make_release_files.py first. Oldest first; only the newest is marked "Latest".
# Versions that already have a release are skipped.
$ErrorActionPreference = 'Continue'  # gh writes normal messages to stderr; check $LASTEXITCODE instead
$repo = 'JackZicrosky/Pokerando-Expansion-FireRed'
$versions = '0.1', '0.2', '0.3', '0.4', '0.5', '0.5.1', '0.5.2', '0.6', '0.6.1', '0.7', '0.7.1', '0.7.2', '0.7.3', '0.7.4', '0.7.5', '0.7.6'
$latest = $versions[-1]
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..\..')
$fireRed = Split-Path $root -Parent   # the project lives in ...\Fire Red\source
$staging = Join-Path $root 'build\release'
$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = 'C:\Program Files\GitHub CLI\gh.exe' }
foreach ($v in $versions) {
    $tag = "v$v"
    & $gh release view $tag --repo $repo *> $null
    if ($LASTEXITCODE -eq 0) { Write-Host "$tag already published, skipping"; continue }
    if ($v -eq $latest) { $flag = '--latest' } else { $flag = '--latest=false' }
    if ([version]$v -lt [version]'0.7.6') {
        $title = "FireRed Expansion Randomizer $tag"
        $patch = Join-Path $fireRed "FireRed Expansion Randomizer $tag.bps"
    } else {
        # Renamed in v0.7.6. GitHub may mangle the é in asset names, so upload an ASCII-named copy.
        $title = "Pokérando Expansion FireRed $tag"
        $patch = Join-Path $staging "Pokerando.Expansion.FireRed.$tag.bps"
        Copy-Item -LiteralPath (Join-Path $fireRed "Pokérando Expansion FireRed $tag.bps") -Destination $patch -Force
    }
    & $gh release create $tag --repo $repo --verify-tag $flag `
        --title $title `
        --notes-file (Join-Path $staging "notes $tag.md") `
        $patch (Join-Path $staging "README $tag.txt")
    if ($LASTEXITCODE -ne 0) { throw "Publishing $tag failed" }
    Write-Host "Published $tag"
}

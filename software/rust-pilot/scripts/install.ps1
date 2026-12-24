# One-line Windows x86_64 installer for RealWorldClaw `rwc-pilot`.
# Verifies SHA256SUMS before extracting or installing any binary.
#
# Usage:
#   irm https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.ps1 | iex
#   .\install.ps1 -Version v0.3.0 -DryRun

param(
    [string]$Version = "v0.3.0",
    [string]$InstallDir = "$env:LOCALAPPDATA\RealWorldClaw\bin",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$Repo = "brianzhibo-design/RealWorldClaw"
if (-not $Version.StartsWith("v")) {
    $Version = "v$Version"
}
if ($Version -notmatch '^[A-Za-z0-9._-]+$') {
    throw "Invalid version string: $Version"
}

$TargetLabel = "windows-x86_64"
$Tag = "rust-pilot-$Version"
$Archive = "rwc-pilot-$Version-$TargetLabel.zip"
$BaseUrl = "https://github.com/$Repo/releases/download/$Tag"
$ArchiveUrl = "$BaseUrl/$Archive"
$SumsUrl = "$BaseUrl/SHA256SUMS"
$ReleaseJsonUrl = "$BaseUrl/release.json"

if ($DryRun) {
    Write-Host "rwc-pilot Windows installer -DryRun (no network requests, no files written)"
    Write-Host "  platform:     $TargetLabel"
    Write-Host "  tag:          $Tag"
    Write-Host "  archive_url:  $ArchiveUrl"
    Write-Host "  checksums:    $SumsUrl"
    Write-Host "  release_json: $ReleaseJsonUrl"
    Write-Host "  install_dir:  $InstallDir"
    Write-Host "  verify_step:  Get-FileHash -Algorithm SHA256 matched against SHA256SUMS before Expand-Archive"
    exit 0
}

$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("rwc-pilot-install-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null

try {
    $ArchivePath = Join-Path $TmpDir $Archive
    $SumsPath = Join-Path $TmpDir "SHA256SUMS"

    Write-Host "Downloading $ArchiveUrl ..."
    Invoke-WebRequest -Uri $ArchiveUrl -OutFile $ArchivePath -UseBasicParsing
    Invoke-WebRequest -Uri $SumsUrl -OutFile $SumsPath -UseBasicParsing

    $ExpectedLine = Get-Content $SumsPath | Where-Object { $_ -match ("\s+" + [regex]::Escape($Archive) + "$") } | Select-Object -First 1
    if (-not $ExpectedLine) {
        throw "Archive '$Archive' not found in SHA256SUMS; aborting."
    }
    $ExpectedHash = ($ExpectedLine.Trim() -split '\s+')[0].ToLowerInvariant()
    $ActualHash = (Get-FileHash -Path $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($ActualHash -ne $ExpectedHash) {
        throw "SHA-256 mismatch for $Archive (expected $ExpectedHash, got $ActualHash)."
    }
    Write-Host "SHA-256 verified OK ($ActualHash)"

    $ExtractDir = Join-Path $TmpDir "extract"
    Expand-Archive -Path $ArchivePath -DestinationPath $ExtractDir -Force
    $PkgDir = Join-Path $ExtractDir "rwc-pilot-$Version-$TargetLabel"

    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    Copy-Item (Join-Path $PkgDir "rwc-pilot.exe") (Join-Path $InstallDir "rwc-pilot.exe") -Force
    Copy-Item (Join-Path $PkgDir "QUICKSTART.txt") (Join-Path $InstallDir "QUICKSTART.txt") -Force
    Write-Host "Installed: $(Join-Path $InstallDir 'rwc-pilot.exe')"
    Write-Host "Design stage / host simulation only — verify with: `"$(Join-Path $InstallDir 'rwc-pilot.exe')`" --version && --doctor"
}
finally {
    if (Test-Path $TmpDir) {
        Remove-Item -Recurse -Force $TmpDir
    }
}

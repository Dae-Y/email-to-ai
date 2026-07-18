param(
    [string]$SourceDirectory = "",
    [string]$DestinationDirectory = ""
)

# Force script to exit immediately if any command fails
$ErrorActionPreference = "Stop"

# Derive directories relative to script location
$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrEmpty($ScriptDir)) {
    $ScriptDir = Get-Location
}
$RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $ScriptDir "..\.."))

# Rejects running from WSL or non-Windows OS
if (-not $IsWindows -and $env:OS -ne "Windows_NT") {
    Write-Error "This script must be run on native Windows PowerShell."
    Exit 1
}

# Resolve default paths
if ([string]::IsNullOrEmpty($SourceDirectory)) {
    $SourceDirectory = Join-Path $ScriptDir "dist\email-to-ai-engine"
}
$NormalizedSource = [System.IO.Path]::GetFullPath($SourceDirectory).TrimEnd('\')

if ([string]::IsNullOrEmpty($DestinationDirectory)) {
    $DestinationDirectory = Join-Path $RepoRoot "desktop\src-tauri\resources\email-to-ai-engine"
}
$NormalizedDest = [System.IO.Path]::GetFullPath($DestinationDirectory).TrimEnd('\')

Write-Host "Source path:      $NormalizedSource"
Write-Host "Destination path: $NormalizedDest"

# Validate that the source exists
if (-not (Test-Path $NormalizedSource)) {
    Write-Error "Source engine directory does not exist at: $NormalizedSource"
    Exit 1
}

# Validate that the source contains expected contents
$SourceExe = Join-Path $NormalizedSource "email-to-ai-engine.exe"
$SourceInternal = Join-Path $NormalizedSource "_internal"

if (-not (Test-Path $SourceExe)) {
    Write-Error "Source executable is missing: $SourceExe"
    Exit 1
}
if (-not (Test-Path $SourceInternal -PathType Container)) {
    Write-Error "Source _internal/ directory is missing: $SourceInternal"
    Exit 1
}

# Validate that the executable is non-empty
$ExeItem = Get-Item $SourceExe
if ($ExeItem.Length -eq 0) {
    Write-Error "Source executable is empty."
    Exit 1
}

# Validate that _internal/ contains files
$InternalFiles = Get-ChildItem -Path $SourceInternal -Recurse -File
if ($InternalFiles.Count -eq 0) {
    Write-Error "Source _internal/ directory contains no files."
    Exit 1
}

# Reject source and destination equality
if ($NormalizedSource -eq $NormalizedDest) {
    Write-Error "Source and destination directories cannot be identical."
    Exit 1
}

# Reject destination outside the repository
$NormalizedRepo = [System.IO.Path]::GetFullPath($RepoRoot).TrimEnd('\')
if (-not $NormalizedDest.StartsWith($NormalizedRepo)) {
    Write-Error "Destination directory '$NormalizedDest' is outside the repository '$NormalizedRepo'."
    Exit 1
}

# Safe destination cleanup verification
$AllowedParent = [System.IO.Path]::GetFullPath((Join-Path $RepoRoot "desktop\src-tauri\resources")).TrimEnd('\')
if (-not $NormalizedDest.StartsWith($AllowedParent)) {
    Write-Error "Destination directory must be underneath '$AllowedParent/' for safety."
    Exit 1
}

$DestLeaf = Split-Path $NormalizedDest -Leaf
if ($DestLeaf -ne "email-to-ai-engine") {
    Write-Error "Destination directory final name must be exactly 'email-to-ai-engine', got '$DestLeaf'."
    Exit 1
}

# Safe cleanup of destination
if (Test-Path $NormalizedDest) {
    Write-Host "Safely cleaning up old staged directory..."
    Remove-Item -Recurse -Force $NormalizedDest -ErrorAction Stop
}

# Recreate destination directory
New-Item -ItemType Directory -Path $NormalizedDest -Force | Out-Null

# Copy source directory recursively
Write-Host "Copying engine folder recursively..."
Copy-Item -Path "$NormalizedSource\*" -Destination $NormalizedDest -Recurse -Force

# ---------------------------------------------------------------------------
# Staging Verification
# ---------------------------------------------------------------------------
Write-Host "Verifying staged resource layout..."

$StagedExe = Join-Path $NormalizedDest "email-to-ai-engine.exe"
$StagedInternal = Join-Path $NormalizedDest "_internal"

if (-not (Test-Path $StagedExe)) {
    Write-Error "Verification failed: staged executable does not exist."
    Exit 1
}
if (-not (Test-Path $StagedInternal -PathType Container)) {
    Write-Error "Verification failed: staged _internal/ directory does not exist."
    Exit 1
}

# Compare executable hashes
$SourceHash = (Get-FileHash $SourceExe -Algorithm SHA256).Hash
$StagedHash = (Get-FileHash $StagedExe -Algorithm SHA256).Hash
if ($SourceHash -ne $StagedHash) {
    Write-Error "Verification failed: executable SHA-256 hashes do not match."
    Exit 1
}

# Get all files and compare relative paths and sizes
$SourceFiles = Get-ChildItem -Path $NormalizedSource -Recurse -File
$StagedFiles = Get-ChildItem -Path $NormalizedDest -Recurse -File

$SourceRelMap = @{}
foreach ($file in $SourceFiles) {
    $RelPath = $file.FullName.Substring($NormalizedSource.Length + 1)
    $SourceRelMap[$RelPath] = $file.Length
}

$StagedRelMap = @{}
foreach ($file in $StagedFiles) {
    $RelPath = $file.FullName.Substring($NormalizedDest.Length + 1)
    $StagedRelMap[$RelPath] = $file.Length
}

if ($SourceRelMap.Keys.Count -ne $StagedRelMap.Keys.Count) {
    Write-Error "Verification failed: file counts mismatch (Source: $($SourceRelMap.Keys.Count), Staged: $($StagedRelMap.Keys.Count))."
    Exit 1
}

foreach ($key in $SourceRelMap.Keys) {
    if (-not $StagedRelMap.ContainsKey($key)) {
        Write-Error "Verification failed: staged directory is missing file '$key'."
        Exit 1
    }
    $SrcLen = $SourceRelMap[$key]
    $StgLen = $StagedRelMap[$key]
    if ($SrcLen -ne $StgLen) {
        Write-Error "Verification failed: file size mismatch for '$key' (Source: $SrcLen bytes, Staged: $StgLen bytes)."
        Exit 1
    }
}

# Verify no extra files exist at the staging root
$StagedRootItems = Get-ChildItem -Path $NormalizedDest
foreach ($item in $StagedRootItems) {
    $name = $item.Name
    if ($name -ne "email-to-ai-engine.exe" -and $name -ne "_internal") {
        Write-Error "Verification failed: unexpected item at staging root '$name'."
        Exit 1
    }
}

Write-Host "Executable hash: $StagedHash"
Write-Host "File count:      $($StagedFiles.Count)"
Write-Host "`nStaging successfully completed and verified!" -ForegroundColor Green
Write-Host "Next manual commands to verify or build the Tauri application:"
Write-Host "  .\installer\windows\verify_tauri_engine_stage.ps1"
Write-Host "  Remove-Item Env:EMAIL_TO_AI_PYTHON -ErrorAction SilentlyContinue"
Write-Host "  Remove-Item Env:EMAIL_TO_AI_ENGINE -ErrorAction SilentlyContinue"
Write-Host "  Set-Location .\desktop"
Write-Host "  npm run tauri dev"

param(
    [string]$InstallerPath
)

# Force script to exit immediately if any command fails
$ErrorActionPreference = "Stop"

# Derive directories relative to script location
$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrEmpty($ScriptDir)) {
    $ScriptDir = Get-Location
}
$RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $ScriptDir "..\.."))
$ReleaseDir = Join-Path $ScriptDir "release"

# Load metadata if InstallerPath is absent
if ([string]::IsNullOrEmpty($InstallerPath)) {
    $InfoPath = Join-Path $ReleaseDir "release-info.json"
    if (-not (Test-Path $InfoPath)) {
        Write-Error "InstallerPath was not supplied and release-info.json was not found at $InfoPath."
        Exit 1
    }
    
    $Info = Get-Content $InfoPath -Raw | ConvertFrom-Json
    $InstallerFilename = $Info.installer_filename
    $ResolvedPath = Join-Path $ReleaseDir $InstallerFilename
    
    # Path safety checks
    $NormalizedPath = [System.IO.Path]::GetFullPath($ResolvedPath)
    $NormalizedReleaseDir = [System.IO.Path]::GetFullPath($ReleaseDir).TrimEnd('\')
    if (-not $NormalizedPath.StartsWith($NormalizedReleaseDir)) {
        Write-Error "Safety violation: Resolved path '$NormalizedPath' escapes release folder '$NormalizedReleaseDir'."
        Exit 1
    }
    $InstallerPath = $NormalizedPath
} else {
    $InstallerPath = [System.IO.Path]::GetFullPath($InstallerPath)
}

# 1. Verify existence and type
if (-not (Test-Path $InstallerPath -PathType Leaf)) {
    Write-Error "FAIL: Installer does not exist or is not a file: $InstallerPath"
    Exit 1
}
Write-Host "PASS: installer exists" -ForegroundColor Green

# 2. Verify non-empty size
$Item = Get-Item $InstallerPath
if ($Item.Length -eq 0) {
    Write-Error "FAIL: Installer file size is zero."
    Exit 1
}
Write-Host "PASS: installer is non-empty" -ForegroundColor Green

# Calculate actual SHA-256 hash
$ActualHash = (Get-FileHash -Path $InstallerPath -Algorithm SHA256).Hash

# 3. Compare with checksum .sha256 file
$InstallerFilename = Split-Path $InstallerPath -Leaf
$ChecksumPath = Join-Path (Split-Path $InstallerPath) "$InstallerFilename.sha256"
if (Test-Path $ChecksumPath) {
    $ChecksumContent = [System.IO.File]::ReadAllText($ChecksumPath).Trim()
    $ExpectedChecksum = "$ActualHash  $InstallerFilename"
    if ($ChecksumContent -ne $ExpectedChecksum) {
        Write-Error "FAIL: Checksum content mismatch.`nExpected: '$ExpectedChecksum'`nActual:   '$ChecksumContent'"
        Exit 1
    }
    Write-Host "PASS: SHA-256 matches checksum file" -ForegroundColor Green
} else {
    Write-Host "WARNING: Checksum file not found at $ChecksumPath" -ForegroundColor Yellow
}

# 4. Compare with release-info.json metadata
$InfoPath = Join-Path (Split-Path $InstallerPath) "release-info.json"
if (Test-Path $InfoPath) {
    $Info = Get-Content $InfoPath -Raw | ConvertFrom-Json
    
    if ($Info.sha256 -ne $ActualHash) {
        Write-Error "FAIL: SHA-256 hash ($ActualHash) does not match release-info.json hash ($($Info.sha256))."
        Exit 1
    }
    if ($Info.byte_size -ne $Item.Length) {
        Write-Error "FAIL: Byte size ($($Item.Length)) does not match release-info.json size ($($Info.byte_size))."
        Exit 1
    }
    if ($Info.product_name -ne "email-to-ai") {
        Write-Error "FAIL: product_name mismatch: $($Info.product_name)"
        Exit 1
    }
    if ($Info.version -ne "0.1.1") {
        Write-Error "FAIL: version mismatch: $($Info.version)"
        Exit 1
    }
    if ($Info.architecture -ne "x64") {
        Write-Error "FAIL: architecture mismatch: $($Info.architecture)"
        Exit 1
    }
    if ($Info.rust_target -ne "x86_64-pc-windows-msvc") {
        Write-Error "FAIL: rust_target mismatch: $($Info.rust_target)"
        Exit 1
    }
    if ($Info.installer_filename -ne $InstallerFilename) {
        Write-Error "FAIL: filename mismatch: $($Info.installer_filename) vs $InstallerFilename"
        Exit 1
    }
    Write-Host "PASS: release metadata matches" -ForegroundColor Green
} else {
    Write-Host "WARNING: release-info.json file not found at $InfoPath" -ForegroundColor Yellow
}

# 5. Verify tauri.conf.json consistency
$TauriConfPath = Join-Path $RepoRoot "desktop\src-tauri\tauri.conf.json"
if (Test-Path $TauriConfPath) {
    $TauriConf = Get-Content $TauriConfPath -Raw | ConvertFrom-Json
    if ($TauriConf.productName -ne "email-to-ai" -or $TauriConf.version -ne "0.1.1") {
        Write-Error "FAIL: tauri.conf.json productName/version mismatch with release build values."
        Exit 1
    }
    Write-Host "PASS: metadata matches tauri.conf.json" -ForegroundColor Green
}

# 6. Authenticode signature checks
$Signature = Get-AuthenticodeSignature $InstallerPath
if ($Signature.Status -eq "Valid") {
    Write-Host "PASS: installer is signed and valid" -ForegroundColor Green
} elseif ($Signature.Status -eq "NotSigned") {
    Write-Host "WARNING: installer is unsigned" -ForegroundColor Yellow
} else {
    Write-Error "FAIL: Installer signature validation failed. Status: $($Signature.Status) ($($Signature.StatusMessage))"
    Exit 1
}

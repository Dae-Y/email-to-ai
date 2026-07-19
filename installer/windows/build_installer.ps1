param(
    [switch]$ReuseEngine,
    [switch]$SkipTests,
    [switch]$AllowDirty
)

# Force script to exit immediately if any command fails
$ErrorActionPreference = "Stop"

# Rejects running from WSL or non-Windows OS
if (-not $IsWindows -and $env:OS -ne "Windows_NT") {
    Write-Error "This script must be run on native Windows PowerShell."
    Exit 1
}

# Derive directories relative to script location
$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrEmpty($ScriptDir)) {
    $ScriptDir = Get-Location
}
$RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $ScriptDir "..\.."))

# ---------------------------------------------------------------------------
# Platform and Tool Validation
# ---------------------------------------------------------------------------
$RequiredTools = @("git", "node", "npm", "rustc", "cargo")
foreach ($tool in $RequiredTools) {
    try {
        Get-Command $tool -ErrorAction Stop | Out-Null
    } catch {
        Write-Error "Required tool '$tool' is not installed or not in the PATH."
        Write-Host "Please install it and ensure it is available in your environment before building the installer." -ForegroundColor Yellow
        Exit 1
    }
}

# Verify Rust Target Host (requires x64 MSVC on Windows)
$RustcInfo = rustc -vV
$HostLine = $RustcInfo | Where-Object { $_ -match "^host:\s+(.+)$" }
if ($HostLine -match "host:\s+(x86_64-pc-windows-msvc)") {
    $RustTarget = $Matches[1]
} else {
    Write-Error "Host architecture check failed. Expected 'x86_64-pc-windows-msvc', but got:`n$HostLine"
    Exit 1
}

# Verify branch is valid (reject detached HEAD)
$BranchLines = @(git rev-parse --abbrev-ref HEAD)
$GitBranchExitCode = $LASTEXITCODE
if ($GitBranchExitCode -ne 0 -or $BranchLines.Count -eq 0 -or [string]::IsNullOrEmpty($BranchLines[0])) {
    Write-Error "Failed to determine Git branch name. git rev-parse returned exit code $GitBranchExitCode."
    Exit 1
}
$BranchName = $BranchLines[0].Trim()
if ($BranchName -eq "HEAD") {
    Write-Error "Git is in a detached HEAD state. Detached HEAD is rejected."
    Exit 1
}

$CommitLines = @(git rev-parse HEAD)
$GitCommitExitCode = $LASTEXITCODE
if ($GitCommitExitCode -ne 0 -or $CommitLines.Count -eq 0 -or [string]::IsNullOrEmpty($CommitLines[0])) {
    Write-Error "Failed to determine Git commit hash. git rev-parse returned exit code $GitCommitExitCode."
    Exit 1
}
$CommitHash = $CommitLines[0].Trim()

# Verify Git working tree cleanliness (includes staged, modified, and untracked files)
$GitStatusLines = @(
    & git -C $RepoRoot status `
        --porcelain=v1 `
        --untracked-files=all
)
$GitStatusExitCode = $LASTEXITCODE

if ($GitStatusExitCode -ne 0) {
    $GitStatusDiagnostic = (
        $GitStatusLines |
        ForEach-Object { [string]$_ }
    ) -join [Environment]::NewLine

    throw "git status failed with exit code $GitStatusExitCode.`n$GitStatusDiagnostic"
}

$GitStatus = (
    $GitStatusLines |
    ForEach-Object { [string]$_ }
) -join [Environment]::NewLine

$GitStatus = $GitStatus.Trim()

$IsDirty = $false
if (-not [string]::IsNullOrEmpty($GitStatus)) {
    $IsDirty = $true
    if (-not $AllowDirty) {
        Write-Error "Git working tree is dirty. Tracked modifications or untracked files exist:`n$GitStatus"
        Exit 1
    } else {
        Write-Host "WARNING: Git working tree is dirty, but -AllowDirty was specified. Changed/untracked files:" -ForegroundColor Yellow
        Write-Host $GitStatus -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------------------
# Metadata and Version Consistency Checks
# ---------------------------------------------------------------------------
$TauriConfPath = Join-Path $RepoRoot "desktop\src-tauri\tauri.conf.json"
if (-not (Test-Path $TauriConfPath)) {
    Write-Error "tauri.conf.json not found at $TauriConfPath"
    Exit 1
}
$TauriConf = Get-Content $TauriConfPath -Raw | ConvertFrom-Json

# Check configured application icon paths exist
foreach ($icon in $TauriConf.bundle.icon) {
    $iconPath = Join-Path "$RepoRoot\desktop\src-tauri" $icon
    if (-not (Test-Path $iconPath)) {
        Write-Error "Icon configuration check failed. Icon file not found: $iconPath"
        Exit 1
    }
}

# Version compatibility validation
if ($TauriConf.version -ne "0.1.1" -or $TauriConf.productName -ne "email-to-ai" -or $TauriConf.identifier -ne "com.daey.emailtoai") {
    Write-Error "tauri.conf.json metadata mismatch. Must be product 'email-to-ai', version '0.1.1', identifier 'com.daey.emailtoai'."
    Exit 1
}

$CargoTomlPath = Join-Path $RepoRoot "desktop\src-tauri\Cargo.toml"
if (Test-Path $CargoTomlPath) {
    $CargoContent = Get-Content $CargoTomlPath
    $CargoVersionLine = $CargoContent | Where-Object { $_ -match "^version\s*=\s*`"0\.1\.1`"" }
    if (-not $CargoVersionLine) {
        Write-Error "Cargo.toml version is not '0.1.1'"
        Exit 1
    }
}

$PackageJsonPath = Join-Path $RepoRoot "desktop\package.json"
if (Test-Path $PackageJsonPath) {
    $Pkg = Get-Content $PackageJsonPath -Raw | ConvertFrom-Json
    if ($Pkg.version -ne "0.1.1") {
        Write-Error "package.json version is not '0.1.1', got '$($Pkg.version)'"
        Exit 1
    }
}

# ---------------------------------------------------------------------------
# Privacy and Bundle-Input Checks
# ---------------------------------------------------------------------------
Write-Host "Running privacy validation checks..."
$FilesToScan = @(
    $TauriConfPath,
    $CargoTomlPath,
    $PackageJsonPath,
    (Join-Path $ScriptDir "README.md"),
    (Join-Path $RepoRoot "docs\TAURI_DEVELOPMENT.md")
)
if (Test-Path "$RepoRoot\desktop\src") {
    $FilesToScan += (Get-ChildItem -Path "$RepoRoot\desktop\src" -Recurse -File | ForEach-Object { $_.FullName })
}
if (Test-Path "$RepoRoot\desktop\src-tauri\resources\email-to-ai-engine") {
    $FilesToScan += (Get-ChildItem -Path "$RepoRoot\desktop\src-tauri\resources\email-to-ai-engine" -Recurse -File | ForEach-Object { $_.FullName })
}

# Resolve dynamic current-machine path values for the active user session
$CurrentMachinePaths = @()

if (-not [string]::IsNullOrWhiteSpace($env:USERPROFILE)) {
    $CurrentMachinePaths += $env:USERPROFILE
}

try {
    $SpecialProfile = [Environment]::GetFolderPath([System.Environment+SpecialFolder]::UserProfile)
    if (-not [string]::IsNullOrWhiteSpace($SpecialProfile)) {
        $CurrentMachinePaths += $SpecialProfile
    }
} catch {}

if (-not [string]::IsNullOrWhiteSpace($env:HOMEDRIVE) -and -not [string]::IsNullOrWhiteSpace($env:HOMEPATH)) {
    $CombinedHome = "$($env:HOMEDRIVE)$($env:HOMEPATH)"
    if (-not [string]::IsNullOrWhiteSpace($CombinedHome)) {
        $CurrentMachinePaths += $CombinedHome
    }
}

if (-not [string]::IsNullOrWhiteSpace($env:HOME)) {
    $CurrentMachinePaths += $env:HOME
}

$OneDriveVars = @("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
foreach ($var in $OneDriveVars) {
    $val = [System.Environment]::GetEnvironmentVariable($var)
    if (-not [string]::IsNullOrWhiteSpace($val)) {
        $CurrentMachinePaths += $val
    }
}

# Normalise and deduplicate the list of machine-specific personal directories
$ResolvedPatterns = @()
foreach ($p in $CurrentMachinePaths) {
    $trimmed = $p.Trim()
    if ($trimmed.Length -le 3) { continue }
    if ($trimmed -eq "/" -or $trimmed -eq "/home" -or $trimmed -eq "/Users" -or $trimmed -eq "C:\Users") { continue }

    # Generate backslash and forward slash path variants
    $bs = $trimmed.Replace("/", "\")
    $fs = $trimmed.Replace("\", "/")

    $ResolvedPatterns += $bs.ToLower()
    $ResolvedPatterns += $fs.ToLower()
}
$DynamicPersonalPatterns = $ResolvedPatterns | Select-Object -Unique

# Regex templates for generic machine-independent path detection
$UnixHomeRegex = '(?i)/home/([a-zA-Z0-9_\-\<\>\$\%\{\}]+)(/|$)'
$WinUserRegex = '(?i)[a-z]:[/\\]users[/\\]([a-zA-Z0-9_\-\<\>\$\%\{\}]+)([/\\]|$)'

function Is-DocumentationPlaceholder ($user) {
    if ([string]::IsNullOrWhiteSpace($user)) { return $true }
    $lower = $user.ToLower()

    $Placeholders = @(
        "alice", "bob", "you", "user", "username", "yourname", "your-name",
        "your_name", "your-username", "your_username", "example", "sample",
        "test", "developer", "dev", "placeholder", "pattern", "regex",
        "tmpl", "template", "name", "candidate"
    )

    if ($Placeholders -contains $lower) { return $true }

    # Obvious templated or environment variable placeholders
    if ($lower.Contains("<") -or $lower.Contains(">")) { return $true }
    if ($lower.Contains("[") -or $lower.Contains("]")) { return $true }
    if ($lower.StartsWith("$")) { return $true }
    if ($lower.StartsWith("%") -and $lower.EndsWith("%")) { return $true }
    if ($lower.StartsWith("${") -and $lower.EndsWith("}")) { return $true }

    return $false
}

$MyScriptPath = ""
if ($MyInvocation -and $MyInvocation.MyCommand) {
    $MyScriptPath = [System.IO.Path]::GetFullPath($MyInvocation.MyCommand.Path)
}

foreach ($fp in $FilesToScan) {
    if (-not (Test-Path $fp)) { continue }
    if ($MyScriptPath -and [System.IO.Path]::GetFullPath($fp) -eq $MyScriptPath) { continue }
    $ext = [System.IO.Path]::GetExtension($fp).ToLower()
    if ($ext -eq ".exe" -or $ext -eq ".ico" -or $ext -eq ".png" -or $ext -eq ".icns") { continue }

    $content = Get-Content -Path $fp -Raw -ErrorAction SilentlyContinue
    if ($content) {
        $contentLower = $content.ToLower()

        # 1. Match dynamic machine paths
        foreach ($pat in $DynamicPersonalPatterns) {
            if ($contentLower.Contains($pat)) {
                $relativeName = $fp.Replace($RepoRoot, ".").Replace("\", "/")
                Write-Error "Privacy violation: dynamic personal path found in file: $relativeName"
                Exit 1
            }
        }

        # 2. Unix home paths generic regex check
        if ($content -match $UnixHomeRegex) {
            foreach ($match in [regex]::Matches($content, $UnixHomeRegex)) {
                $user = $match.Groups[1].Value.ToLower()
                if (-not (Is-DocumentationPlaceholder $user)) {
                    $relativeName = $fp.Replace($RepoRoot, ".").Replace("\", "/")
                    Write-Error "Privacy violation: generic Unix home path pattern matched in file: $relativeName"
                    Exit 1
                }
            }
        }

        # 3. Windows user profile paths generic regex check
        if ($content -match $WinUserRegex) {
            foreach ($match in [regex]::Matches($content, $WinUserRegex)) {
                $user = $match.Groups[1].Value.ToLower()
                if (-not (Is-DocumentationPlaceholder $user)) {
                    $relativeName = $fp.Replace($RepoRoot, ".").Replace("\", "/")
                    Write-Error "Privacy violation: generic Windows user path pattern matched in file: $relativeName"
                    Exit 1
                }
            }
        }
    }
}

# Validate staged engine directory contains only email-to-ai-engine.exe and _internal/
$StagedDir = Join-Path $RepoRoot "desktop\src-tauri\resources\email-to-ai-engine"
if (Test-Path $StagedDir) {
    $Children = Get-ChildItem -Path $StagedDir
    foreach ($child in $Children) {
        if ($child.Name -ne "email-to-ai-engine.exe" -and $child.Name -ne "_internal") {
            Write-Error "Staged resource validation failed: Unexpected item '$($child.Name)' in staged engine resources."
            Exit 1
        }
    }
}

# ---------------------------------------------------------------------------
# Capture & Save Original Environment Variables
# ---------------------------------------------------------------------------
$Vars = @("EMAIL_TO_AI_PYTHON", "EMAIL_TO_AI_ENGINE", "PYTHONPATH", "PYTHONHOME")
$EnvState = @{}
foreach ($v in $Vars) {
    if (-not (Test-Path "Env:\$v")) {
        $EnvState[$v] = @{ Status = "absent" }
    } else {
        $val = Get-Content "Env:\$v"
        if ($val -eq "") {
            $EnvState[$v] = @{ Status = "empty"; Value = "" }
          } else {
            $EnvState[$v] = @{ Status = "non-empty"; Value = $val }
        }
    }
}

function Restore-Environment {
    foreach ($v in $Vars) {
        $state = $EnvState[$v]
        if ($state.Status -eq "absent") {
            Remove-Item "Env:\$v" -ErrorAction SilentlyContinue
        } elseif ($state.Status -eq "empty") {
            Set-Content "Env:\$v" ""
        } else {
            Set-Content "Env:\$v" $state.Value
        }
    }
}

# ---------------------------------------------------------------------------
# Installer Snapshot Helpers
# ---------------------------------------------------------------------------
$NsisDir = Join-Path $RepoRoot "desktop\src-tauri\target\release\bundle\nsis"

function Get-NsisSnapshot {
    $snapshot = @{}
    if (Test-Path $NsisDir) {
        $files = Get-ChildItem -Path $NsisDir -Filter "*-setup.exe" -File
        foreach ($file in $files) {
            $hash = (Get-FileHash -Path $file.FullName -Algorithm SHA256).Hash
            $snapshot[$file.FullName] = @{
                Size = $file.Length
                Hash = $hash
            }
        }
    }
    return $snapshot
}

# ---------------------------------------------------------------------------
# Main Execution Sequence
# ---------------------------------------------------------------------------
try {
    # Remove process-level variables for the release build
    foreach ($v in $Vars) {
        Remove-Item "Env:\$v" -ErrorAction SilentlyContinue
    }

    # 1. Build Phase A engine (unless reused)
    if (-not $ReuseEngine) {
        Write-Host "[STAGE] Building standalone PyInstaller engine..."
        Push-Location $ScriptDir
        try {
            & .\build_engine.ps1
            if ($LASTEXITCODE -ne 0) { throw "build_engine.ps1 failed with exit code $LASTEXITCODE" }
        } finally {
            Pop-Location
        }
    } else {
        Write-Host "[STAGE] Reusing existing standalone PyInstaller engine..."
        $DistExe = Join-Path $ScriptDir "dist\email-to-ai-engine\email-to-ai-engine.exe"
        if (-not (Test-Path $DistExe)) {
            throw "Engine executable not found at $DistExe. Cannot reuse engine."
        }
    }

    # 2. Verify Phase A engine
    Write-Host "[STAGE] Verifying standalone PyInstaller engine..."
    Push-Location $ScriptDir
    try {
        & .\verify_engine.ps1
        if ($LASTEXITCODE -ne 0) { throw "verify_engine.ps1 failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }

    # 3. Stage Tauri engine
    Write-Host "[STAGE] Staging engine into Tauri resources..."
    Push-Location $ScriptDir
    try {
        & .\stage_tauri_engine.ps1
        if ($LASTEXITCODE -ne 0) { throw "stage_tauri_engine.ps1 failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }

    # 4. Verify staged engine
    Write-Host "[STAGE] Verifying staged engine..."
    Push-Location $ScriptDir
    try {
        & .\verify_tauri_engine_stage.ps1
        if ($LASTEXITCODE -ne 0) { throw "verify_tauri_engine_stage.ps1 failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }

    # 5. Pre-release tests (unless skipped)
    if (-not $SkipTests) {
        $VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
        if (-not (Test-Path $VenvPython)) {
            throw "Virtual environment Python not found at $VenvPython. Default build requires venv Python."
        }
        
        Write-Host "[STAGE] Running Python compileall..."
        & $VenvPython -m compileall -q (Join-Path $RepoRoot "src") (Join-Path $RepoRoot "tests")
        if ($LASTEXITCODE -ne 0) { throw "Python compileall check failed." }

        Write-Host "[STAGE] Running pytest suite..."
        & $VenvPython -m pytest
        if ($LASTEXITCODE -ne 0) { throw "pytest suite failed." }

        Write-Host "[STAGE] Running cargo fmt check..."
        cargo fmt --manifest-path (Join-Path $RepoRoot "desktop\src-tauri\Cargo.toml") --all -- --check
        if ($LASTEXITCODE -ne 0) { throw "cargo fmt check failed." }

        Write-Host "[STAGE] Running cargo check..."
        cargo check --manifest-path (Join-Path $RepoRoot "desktop\src-tauri\Cargo.toml")
        if ($LASTEXITCODE -ne 0) { throw "cargo check failed." }

        Write-Host "[STAGE] Running cargo test..."
        cargo test --manifest-path (Join-Path $RepoRoot "desktop\src-tauri\Cargo.toml")
        if ($LASTEXITCODE -ne 0) { throw "cargo test failed." }

        Write-Host "[STAGE] Running frontend build..."
        $DesktopDir = Join-Path $RepoRoot "desktop"
        Push-Location $DesktopDir
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) { throw "frontend npm build failed." }
        } finally {
            Pop-Location
        }
    } else {
        Write-Host "WARNING: Pre-release verification tests skipped (-SkipTests specified). This is a reduced-confidence build." -ForegroundColor Yellow
    }

    # 5a. Generate third-party notices
    Write-Host "[STAGE] Generating combined third-party license notices..."
    Push-Location $ScriptDir
    try {
        & .\generate_third_party_notices.ps1
        if ($LASTEXITCODE -ne 0) {
            throw "generate_third_party_notices.ps1 failed with exit code $LASTEXITCODE"
        }
    } finally {
        Pop-Location
    }

    # 6. Capture pre-build snapshot of setup files
    Write-Host "[STAGE] Capturing pre-build NSIS installer snapshot..."
    $PreBuildSnapshot = Get-NsisSnapshot

    # 7. Compile Tauri NSIS Installer
    Write-Host "[STAGE] Compiling Tauri NSIS release build..."
    $DesktopDir = Join-Path $RepoRoot "desktop"
    Push-Location $DesktopDir
    try {
        npm run tauri build -- --bundles nsis
        if ($LASTEXITCODE -ne 0) { throw "Tauri build command failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }

    # 8. Identify the new/changed setup executable
    Write-Host "[STAGE] Identifying built installer..."
    $PostBuildSnapshot = Get-NsisSnapshot
    $Candidates = @()
    if (Test-Path $NsisDir) {
        $files = Get-ChildItem -Path $NsisDir -Filter "*-setup.exe" -File
        foreach ($file in $files) {
            $fullName = $file.FullName
            $currentHash = (Get-FileHash -Path $fullName -Algorithm SHA256).Hash
            $currentSize = $file.Length
            
            $isNewOrChanged = $false
            if (-not $PreBuildSnapshot.ContainsKey($fullName)) {
                $isNewOrChanged = $true
            } else {
                $old = $PreBuildSnapshot[$fullName]
                if ($old.Hash -ne $currentHash -or $old.Size -ne $currentSize) {
                    $isNewOrChanged = $true
                }
            }

            if ($isNewOrChanged) {
                # Only filter candidates for product 'email-to-ai' and version '0.1.1'
                if ($file.Name -like "email-to-ai_0.1.1_*-setup.exe") {
                    $Candidates += $file
                }
            }
        }
    }

    if ($Candidates.Count -eq 0) {
        throw "No new or changed current-build installer setup executable found in $NsisDir."
    } elseif ($Candidates.Count -gt 1) {
        throw "Ambiguous built setup installers found. Multiple candidates match: $($Candidates | ForEach-Object { $_.Name } | Out-String)"
    }
    $BuiltInstaller = $Candidates[0]

    # 9. Verify Signature status
    Write-Host "[STAGE] Checking Authenticode signature status..."
    $Signature = Get-AuthenticodeSignature $BuiltInstaller.FullName
    $SigningStatus = if ($Signature.Status -eq "Valid") { "Signed" } else { "NotSigned" }

    # 10. Copy and verify destination in release folder
    $ReleaseDir = Join-Path $ScriptDir "release"
    if (-not (Test-Path $ReleaseDir)) {
        New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
    }
    $DestFilename = "email-to-ai_0.1.1_windows_x64_setup.exe"
    $DestPath = Join-Path $ReleaseDir $DestFilename

    if (Test-Path $DestPath) {
        $DestHash = (Get-FileHash -Path $DestPath -Algorithm SHA256).Hash
        $SrcHash = (Get-FileHash -Path $BuiltInstaller.FullName -Algorithm SHA256).Hash
        if ($DestHash -eq $SrcHash) {
            Write-Host "Setup installer already exists at destination with matching SHA-256. Reusing destination." -ForegroundColor Green
        } else {
            throw "Destination file '$DestFilename' already exists in release folder but has a different SHA-256 hash. Overwrite is blocked. Please increment version or manually remove the file."
        }
    } else {
        Write-Host "Copying installer setup executable to: $DestPath"
        Copy-Item -Path $BuiltInstaller.FullName -Destination $DestPath -Force
    }

    # 11. Generate Release checksum & metadata json
    $InstallerHash = (Get-FileHash -Path $DestPath -Algorithm SHA256).Hash
    $InstallerSize = (Get-Item $DestPath).Length
    $BuildTimestamp = [System.DateTime]::UtcNow.ToString("o")

    $StagedExe = Join-Path $StagedDir "email-to-ai-engine.exe"
    $EngineHash = ""
    if (Test-Path $StagedExe) {
        $EngineHash = (Get-FileHash -Path $StagedExe -Algorithm SHA256).Hash
    }
    $StagedFileCount = 0
    if (Test-Path $StagedDir) {
        $StagedFileCount = (Get-ChildItem -Path $StagedDir -Recurse -File).Count
    }

    $ReleaseInfo = [Ordered]@{
        "product_name" = "email-to-ai"
        "version" = "0.1.1"
        "installer_filename" = $DestFilename
        "architecture" = "x64"
        "rust_target" = $RustTarget
        "byte_size" = $InstallerSize
        "sha256" = $InstallerHash
        "git_commit" = $CommitHash
        "git_branch" = $BranchName
        "dirty" = $IsDirty
        "tests_skipped" = [bool]$SkipTests
        "build_timestamp_utc" = $BuildTimestamp
        "bundle_target" = "nsis"
        "signing_status" = $SigningStatus
        "webview_install_mode" = "downloadBootstrapper"
        "nsis_install_mode" = "currentUser"
        "engine_executable_sha256" = $EngineHash
        "staged_engine_file_count" = $StagedFileCount
    }

    # Convert to JSON
    $Json = $ReleaseInfo | ConvertTo-Json
    $InfoJsonPath = Join-Path $ReleaseDir "release-info.json"
    $ChecksumPath = Join-Path $ReleaseDir "$DestFilename.sha256"

    $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($InfoJsonPath, $Json, $Utf8NoBom)
    [System.IO.File]::WriteAllText($ChecksumPath, "$InstallerHash  $DestFilename`r`n", $Utf8NoBom)

    Write-Host "`n==================================================" -ForegroundColor Green
    Write-Host "NSIS Setup Installer Built Successfully!" -ForegroundColor Green
    Write-Host "Destination: $DestPath" -ForegroundColor Green
    Write-Host "SHA-256:     $InstallerHash" -ForegroundColor Green
    Write-Host "==================================================" -ForegroundColor Green

} catch {
    Write-Error "Build installer failed: $_"
    Exit 1
} finally {
    Restore-Environment
}

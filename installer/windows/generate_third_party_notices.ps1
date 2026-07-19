# generate_third_party_notices.ps1
#
# Generates THIRD_PARTY_NOTICES.txt combining Python, npm, and Rust dependencies.
# Note: The final release notice must be generated in the actual Windows release environment.

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrEmpty($ScriptDir)) {
    $ScriptDir = Get-Location
}
$RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $ScriptDir "..\.."))

# Resolve active Python and Scripts/bin directory
$PythonExe = "python"
if (-not [string]::IsNullOrWhiteSpace($env:EMAIL_TO_AI_PYTHON)) {
    $PythonExe = $env:EMAIL_TO_AI_PYTHON
} elseif (Test-Path (Join-Path $RepoRoot ".venv\Scripts\python.exe")) {
    $PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
} elseif (Test-Path (Join-Path $RepoRoot ".venv\bin\python")) {
    $PythonExe = Join-Path $RepoRoot ".venv\bin\python"
}

$PythonDir = Split-Path -Parent $PythonExe
$PipLicensesExe = Join-Path $PythonDir "pip-licenses.exe"
if (-not (Test-Path $PipLicensesExe)) {
    $PipLicensesExe = Join-Path $PythonDir "pip-licenses"
}

# 1. Ensure Python pip-licenses is installed in the active environment
if (-not (Test-Path $PipLicensesExe)) {
    Write-Host "Installing pip-licenses..."
    & $PythonExe -m pip install pip-licenses
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install pip-licenses."
    }
    # Re-check path after install
    $PipLicensesExe = Join-Path $PythonDir "pip-licenses.exe"
    if (-not (Test-Path $PipLicensesExe)) {
        $PipLicensesExe = Join-Path $PythonDir "pip-licenses"
    }
    if (-not (Test-Path $PipLicensesExe)) {
        $PipLicensesExe = "pip-licenses"
    }
}

# 2. Ensure NPM dependencies are prepared
Write-Host "Preparing desktop/node_modules..."
Push-Location -Path (Join-Path $RepoRoot "desktop")
try {
    npm ci
    if ($LASTEXITCODE -ne 0) {
        throw "npm ci failed"
    }
} finally {
    Pop-Location
}

# 3. Ensure cargo-about is installed and correct version (0.9.1)
$CargoAboutInstalled = $false
try {
    $VersionOut = (cargo about --version) 2>$null
    if ($VersionOut -and $VersionOut -match "0\.9\.1") {
        $CargoAboutInstalled = $true
    }
} catch {}

if (-not $CargoAboutInstalled) {
    Write-Host "Installing cargo-about version 0.9.1..."
    cargo install --locked cargo-about --version 0.9.1 --features cli
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install cargo-about version 0.9.1."
    }
}

# Allocate temp files for each generator
$PythonTempFile = [System.IO.Path]::GetTempFileName()
$NpmTempFile = [System.IO.Path]::GetTempFileName()
$RustTempFile = [System.IO.Path]::GetTempFileName()

try {
    # Generate Python notices
    Write-Host "Generating Python licenses notices using $PipLicensesExe..."
    & $PipLicensesExe `
        --from=mixed `
        --format=plain-vertical `
        --with-license-file `
        --with-notice-file `
        --no-license-path `
        --output-file $PythonTempFile
    if ($LASTEXITCODE -ne 0) {
        throw "pip-licenses failed with exit code $LASTEXITCODE"
    }

    # Generate NPM notices
    Write-Host "Generating NPM runtime licenses notices..."
    node (Join-Path $ScriptDir "generate_npm_notices.mjs") $NpmTempFile
    if ($LASTEXITCODE -ne 0) {
        throw "NPM licenses generator failed with exit code $LASTEXITCODE"
    }

    # Generate Rust notices
    Write-Host "Generating Rust licenses notices..."
    Push-Location -Path (Join-Path $RepoRoot "desktop\src-tauri")
    try {
        cargo about generate --locked --fail -c about.toml third_party_licenses.hbs -o $RustTempFile
        if ($LASTEXITCODE -ne 0) {
            throw "cargo-about generation failed with exit code $LASTEXITCODE"
        }
    } finally {
        Pop-Location
    }

    # Load and validate outputs are non-empty (read explicitly as UTF8)
    $PythonContent = Get-Content -Path $PythonTempFile -Raw -Encoding UTF8
    $NpmContent = Get-Content -Path $NpmTempFile -Raw -Encoding UTF8
    $RustContent = Get-Content -Path $RustTempFile -Raw -Encoding UTF8

    if ([string]::IsNullOrWhiteSpace($PythonContent)) {
        throw "Generated Python dependency notices are empty."
    }
    if ([string]::IsNullOrWhiteSpace($NpmContent)) {
        throw "Generated NPM runtime dependency notices are empty."
    }
    if ([string]::IsNullOrWhiteSpace($RustContent)) {
        throw "Generated Rust dependency notices are empty."
    }

    # Combine sections
    $OutputFile = Join-Path $RepoRoot "THIRD_PARTY_NOTICES.txt"
    $Header = "email-to-ai — Third-Party Licences and Notices`r`n`r`n"
    $PythonSec = "========================================================================`r`nPYTHON DEPENDENCIES`r`n========================================================================`r`n`r`n" + $PythonContent.Trim() + "`r`n`r`n"
    $NpmSec = "========================================================================`r`nNPM RUNTIME DEPENDENCIES`r`n========================================================================`r`n`r`n" + $NpmContent.Trim() + "`r`n`r`n"
    $RustSec = "========================================================================`r`nRUST DEPENDENCIES`r`n========================================================================`r`n`r`n" + $RustContent.Trim()

    $CombinedText = $Header + $PythonSec + $NpmSec + $RustSec

    # Write as UTF-8 without BOM
    $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($OutputFile, $CombinedText, $Utf8NoBom)

    $PythonSize = (Get-Item -Path $PythonTempFile).Length
    $NpmSize = (Get-Item -Path $NpmTempFile).Length
    $RustSize = (Get-Item -Path $RustTempFile).Length
    $FinalSize = (Get-Item -Path $OutputFile).Length

    Write-Host "Done! Generated THIRD_PARTY_NOTICES.txt successfully."
    Write-Host "Section Sizes:"
    Write-Host "  Python: $PythonSize bytes"
    Write-Host "  NPM:    $NpmSize bytes"
    Write-Host "  Rust:   $RustSize bytes"
    Write-Host "Total Output Size: $FinalSize bytes"

} finally {
    Remove-Item -Path $PythonTempFile -Force -ErrorAction SilentlyContinue
    Remove-Item -Path $NpmTempFile -Force -ErrorAction SilentlyContinue
    Remove-Item -Path $RustTempFile -Force -ErrorAction SilentlyContinue
}

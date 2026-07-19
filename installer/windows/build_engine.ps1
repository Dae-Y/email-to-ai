param(
    [string]$PythonExe = ""
)

# Force script to exit immediately if any command fails (equivalent to set -e)
$ErrorActionPreference = "Stop"

# Derive directories relative to script location
$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrEmpty($ScriptDir)) {
    $ScriptDir = Get-Location
}
$RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $ScriptDir "..\.."))
$SpecFile = Join-Path $ScriptDir "email_to_ai_engine.spec"
$BuildDir = Join-Path $ScriptDir "build"
$DistDir = Join-Path $ScriptDir "dist"

# Rejects running from WSL or non-Windows OS
if (-not $IsWindows -and $env:OS -ne "Windows_NT") {
    Write-Error "This script must be run on native Windows PowerShell."
    Exit 1
}

# ---------------------------------------------------------------------------
# Python Interpreter Resolution
# ---------------------------------------------------------------------------
$SelectedPython = ""

# 1. Explicit -PythonExe parameter
if (-not [string]::IsNullOrEmpty($PythonExe)) {
    if (Test-Path $PythonExe) {
        $SelectedPython = [System.IO.Path]::GetFullPath($PythonExe)
    } else {
        try {
            $SelectedPython = (Get-Command $PythonExe -ErrorAction Stop).Source
        } catch {
            Write-Error "Explicit PythonExe '$PythonExe' could not be resolved or found."
            Exit 1
        }
    }
}

# 2. Currently resolved native Windows python from environment
if ([string]::IsNullOrEmpty($SelectedPython)) {
    $ResolvedPython = Get-Command "python" -ErrorAction SilentlyContinue
    if ($ResolvedPython) {
        $CandidatePath = $ResolvedPython.Source
        if (Test-Path $CandidatePath) {
            # Fast verification check
            $IsWin = & $CandidatePath -c "import sys; print(sys.platform == 'win32')" 2>$null
            if ($IsWin -eq "True") {
                $SelectedPython = $CandidatePath
            }
        }
    }
}

# 3. Optional repository .venv Scripts folder fallback
if ([string]::IsNullOrEmpty($SelectedPython)) {
    $VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $VenvPython) {
        $SelectedPython = $VenvPython
    }
}

# 4. Fails with clean install/activation instructions
if ([string]::IsNullOrEmpty($SelectedPython)) {
    Write-Error "No suitable Python interpreter could be automatically resolved."
    Write-Host "Please provide the path to Python explicitly using -PythonExe or activate your virtual environment." -ForegroundColor Yellow
    Write-Host "Examples:" -ForegroundColor Yellow
    Write-Host "  .\installer\windows\build_engine.ps1 -PythonExe C:\Python312\python.exe" -ForegroundColor Yellow
    Write-Host "  .\.venv\Scripts\Activate.ps1; .\installer\windows\build_engine.ps1" -ForegroundColor Yellow
    Exit 1
}

# Absolute resolution and final platform check
$PythonPath = [System.IO.Path]::GetFullPath($SelectedPython)
if (-not (Test-Path $PythonPath)) {
    Write-Error "Resolved Python path does not exist: $PythonPath"
    Exit 1
}

$IsWindowsPython = & $PythonPath -c "import sys; print(sys.platform == 'win32')"
if ($IsWindowsPython -ne "True") {
    Write-Error "The selected Python interpreter ($PythonPath) is not a native Windows Python interpreter (sys.platform is not 'win32')."
    Exit 1
}

# ---------------------------------------------------------------------------
# Import Verifications
# ---------------------------------------------------------------------------
# Verify PyInstaller is importable
$HasPyInstaller = & $PythonPath -c "import importlib.util; print(importlib.util.find_spec('PyInstaller') is not None)"
if ($HasPyInstaller -ne "True") {
    Write-Host ""
    Write-Error "PyInstaller is not installed in the selected Python environment ($PythonPath)."
    Write-Host "Please install it by running:" -ForegroundColor Yellow
    Write-Host "  python -m pip install -e `".[ui,installer]`"" -ForegroundColor Yellow
    Write-Host "or using uv:" -ForegroundColor Yellow
    Write-Host "  uv sync --extra ui --extra installer" -ForegroundColor Yellow
    Write-Host ""
    Exit 1
}

# Verify email_to_ai is importable
$HasEmailToAi = & $PythonPath -c "import importlib.util; print(importlib.util.find_spec('email_to_ai') is not None)"
if ($HasEmailToAi -ne "True") {
    Write-Error "The 'email_to_ai' package is not importable from the selected Python environment. Ensure it is installed in editable mode."
    Exit 1
}

# ---------------------------------------------------------------------------
# Safe Cleanup Rule
# ---------------------------------------------------------------------------
function Safe-Clean-Directory {
    param (
        [string]$PathToClean
    )
    if (Test-Path $PathToClean) {
        $AbsoluteCleanPath = [System.IO.Path]::GetFullPath($PathToClean)
        $AbsoluteScriptDir = [System.IO.Path]::GetFullPath($ScriptDir)
        
        # Verify it is strictly below installer/windows/
        if (-not $AbsoluteCleanPath.StartsWith($AbsoluteScriptDir)) {
            Write-Error "Safety violation: Directory '$AbsoluteCleanPath' is not inside '$AbsoluteScriptDir'."
            Exit 1
        }
        
        # Verify final directory name is exactly build or dist
        $DirName = Split-Path $AbsoluteCleanPath -Leaf
        if ($DirName -ne "build" -and $DirName -ne "dist") {
            Write-Error "Safety violation: Directory name must be exactly 'build' or 'dist', but got '$DirName'."
            Exit 1
        }
        
        Write-Host "Cleaning directory safely: $AbsoluteCleanPath"
        Remove-Item -Recurse -Force $AbsoluteCleanPath -ErrorAction Stop
    }
}

# Safe clean of old build artifacts
Safe-Clean-Directory $BuildDir
Safe-Clean-Directory $DistDir

# ---------------------------------------------------------------------------
# Execute PyInstaller Build
# ---------------------------------------------------------------------------
Write-Host "Building onedir engine with PyInstaller..."
Write-Host "Command: & $PythonPath -m PyInstaller --noconfirm --clean --workpath $BuildDir --distpath $DistDir $SpecFile"

try {
    & $PythonPath -m PyInstaller --noconfirm --clean --workpath $BuildDir --distpath $DistDir $SpecFile
    if ($LASTEXITCODE -ne 0) {
        Write-Error "PyInstaller build failed with exit code $LASTEXITCODE"
        Exit 1
    }
} catch {
    Write-Error "An error occurred while executing PyInstaller: $_"
    Exit 1
}

# Verify output existence
$ExpectedBundle = Join-Path $DistDir "email-to-ai-engine"
$ExpectedExe = Join-Path $ExpectedBundle "email-to-ai-engine.exe"

if (-not (Test-Path $ExpectedExe)) {
    Write-Error "Build completed, but the expected executable was not found at: $ExpectedExe"
    Exit 1
}

# ---------------------------------------------------------------------------
# Success Reporting
# ---------------------------------------------------------------------------
Write-Host "`n==================================================" -ForegroundColor Green
Write-Host "PyInstaller onedir Engine Build Succeeded!" -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
Write-Host "Onedir bundle folder:  $ExpectedBundle"
Write-Host "Executable location:   $ExpectedExe"
Write-Host "Verification command:  .\installer\windows\verify_engine.ps1"
Write-Host "`n[IMPORTANT]" -ForegroundColor Yellow
Write-Host "The entire 'email-to-ai-engine' directory is required." -ForegroundColor Yellow
Write-Host "Moving or copying ONLY the .exe file will not work as it depends on the '_internal' folder." -ForegroundColor Yellow
Write-Host "=================================================="

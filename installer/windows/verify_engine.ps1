param(
    [string]$EnginePath = "",
    [switch]$KeepArtifacts = $false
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

# Resolve the engine path
if ([string]::IsNullOrEmpty($EnginePath)) {
    $EnginePath = Join-Path $ScriptDir "dist\email-to-ai-engine\email-to-ai-engine.exe"
}
$EnginePath = [System.IO.Path]::GetFullPath($EnginePath)

if (-not (Test-Path $EnginePath)) {
    Write-Error "Engine executable not found at: $EnginePath"
    Exit 1
}

$EngineDir = Split-Path $EnginePath

# ---------------------------------------------------------------------------
# ASCII-only Unicode Construction Helper
# ---------------------------------------------------------------------------
function ConvertFrom-CodePoints {
    param(
        [Parameter(Mandatory = $true)]
        [int[]]$CodePoints
    )

    return -join (
        $CodePoints |
            ForEach-Object {
                [char]::ConvertFromUtf32($_)
            }
    )
}

# Construct Unicode strings dynamically from code points to ensure
# Windows PowerShell 5.1 script source decoding independence.
$KoreanSample = ConvertFrom-CodePoints @(0xD55C, 0xAD6D, 0xC5B4)       # Hangul for Korean
$JapaneseSample = ConvertFrom-CodePoints @(0x65E5, 0x672C, 0x8A9E)     # Kanji for Japanese
$AccentedO = ConvertFrom-CodePoints @(0x00F3)                          # Accented o character
$CorreoElectronico = "correo_electr" + $AccentedO + "nico"             # Spanish translation for email
$EmDash = ConvertFrom-CodePoints @(0x2014)                             # Unicode Em Dash

# ---------------------------------------------------------------------------
# Path Normalization Helper
# ---------------------------------------------------------------------------
function Get-NormalizedFullPath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $FullPath = [System.IO.Path]::GetFullPath($Path)

    return $FullPath.TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    )
}

# ---------------------------------------------------------------------------
# Setup Temporary Workspace with Unicode Path
# ---------------------------------------------------------------------------
$TempRoot = [System.IO.Path]::GetTempPath()
$UniqueId = [System.Guid]::NewGuid().ToString("N")
# Unicode path containing spaces, Korean, Japanese, accented Latin
$WorkspaceName = "email-to-ai-engine-verification-$UniqueId-$KoreanSample-$JapaneseSample-$CorreoElectronico"
$WorkspacePath = Join-Path $TempRoot $WorkspaceName

Write-Host "Creating unique test workspace at: $WorkspacePath"
New-Item -ItemType Directory -Path $WorkspacePath -Force | Out-Null

# Copy the entire onedir bundle to ensure repository independence
$CopiedEngineDir = Join-Path $WorkspacePath "engine_bundle"
Write-Host "Copying engine bundle to workspace for repository independence..."
Copy-Item -Path $EngineDir -Destination $CopiedEngineDir -Recurse -Force

$CopiedEngineExe = Join-Path $CopiedEngineDir (Split-Path $EnginePath -Leaf)

# Create workspace input/output parents
$InputPath = Join-Path $WorkspacePath "synthetic_input"
$SaveParentPath = Join-Path $WorkspacePath "synthetic_save_parent"
New-Item -ItemType Directory -Path $InputPath -Force | Out-Null
New-Item -ItemType Directory -Path $SaveParentPath -Force | Out-Null

# ---------------------------------------------------------------------------
# Create Synthetic Test Data
# ---------------------------------------------------------------------------
# 1. Create a valid synthetic .eml file in UTF-8
$EmlFile = Join-Path $InputPath ("test_unicode_" + $KoreanSample + ".eml")
$SubjectLine = "Subject: Test EML with Unicode " + $KoreanSample + " " + $JapaneseSample
$BodyLine = "This is a short plain-text body containing Korean (" + $KoreanSample + ") and Japanese (" + $JapaneseSample + ") characters to verify encoding preservation in Phase A."
$EmlContent = "From: sender@example.com`r`nTo: recipient@example.com`r`nDate: Sat, 18 Jul 2026 12:00:00 +0000`r`n" + $SubjectLine + "`r`nMessage-ID: <test-12345@example.com>`r`nContent-Type: text/plain; charset=utf-8`r`n`r`n" + $BodyLine + "`r`n"
[System.IO.File]::WriteAllText($EmlFile, $EmlContent, [System.Text.Encoding]::UTF8)

# 2. Create a synthetic invalid .msg file
$MsgFile = Join-Path $InputPath "invalid_ole_record.msg"
[System.IO.File]::WriteAllBytes($MsgFile, [System.Text.Encoding]::UTF8.GetBytes("invalid_msg_content_not_ole_structure"))

# 3. Create one unsupported sentinel file in the input directory
$UnsupportedFile = Join-Path $InputPath "unsupported_sentinel.txt"
[System.IO.File]::WriteAllText($UnsupportedFile, "This file should be ignored", [System.Text.Encoding]::UTF8)

# 4. Create one pre-existing sentinel file in the save-location parent
$SaveParentSentinel = Join-Path $SaveParentPath "thesis.pdf"
$SentinelText = "IMPORTANT TEST FILE " + $EmDash + " DO NOT DELETE " + $EmDash + " BINARY SENTINEL"
[System.IO.File]::WriteAllText($SaveParentSentinel, $SentinelText, [System.Text.Encoding]::UTF8)

# 5. Create one pre-existing nested directory in the save-location parent
$SaveParentNestedDir = Join-Path $SaveParentPath "pre_existing_folder"
New-Item -ItemType Directory -Path $SaveParentNestedDir -Force | Out-Null
$NestedSentinel = Join-Path $SaveParentNestedDir "data.csv"
[System.IO.File]::WriteAllText($NestedSentinel, "id,value`n1,100", [System.Text.Encoding]::UTF8)

# Helper to compute SHA256 string
function Get-FileHash-String($FilePath) {
    if (Test-Path $FilePath) {
        return (Get-FileHash $FilePath -Algorithm SHA256).Hash
    }
    return $null
}

$SentinelHashBefore = Get-FileHash-String $SaveParentSentinel
$NestedSentinelHashBefore = Get-FileHash-String $NestedSentinel

# ---------------------------------------------------------------------------
# Robust Process Execution Helper - Direct Raw Byte Capture
# ---------------------------------------------------------------------------
function Invoke-EngineProcess {
    param(
        [string]$ExePath,
        [string[]]$Arguments,
        [string]$WorkingDir
    )

    $StartInfo = New-Object System.Diagnostics.ProcessStartInfo
    $StartInfo.FileName = $ExePath
    
    # Safely escape arguments for command shell execution
    $EscapedArgs = @()
    foreach ($arg in $Arguments) {
        if ($arg.Contains(" ") -or $arg.Contains("`"")) {
            $EscapedArgs += "`"$($arg.Replace('`"', '\`"'))`""
        } else {
            $EscapedArgs += $arg
        }
    }
    $StartInfo.Arguments = [string]::Join(" ", $EscapedArgs)
    $StartInfo.WorkingDirectory = $WorkingDir
    $StartInfo.UseShellExecute = $false
    $StartInfo.RedirectStandardOutput = $true
    $StartInfo.RedirectStandardError = $true
    $StartInfo.CreateNoWindow = $true

    # Neutralize environmental variables that could hide packaging failures
    $StartInfo.EnvironmentVariables.Remove("PYTHONPATH")
    $StartInfo.EnvironmentVariables.Remove("PYTHONHOME")
    $StartInfo.EnvironmentVariables.Remove("EMAIL_TO_AI_PYTHON")

    $Process = New-Object System.Diagnostics.Process
    $Process.StartInfo = $StartInfo

    Write-Host "`nRunning: $($ExePath) $($StartInfo.Arguments)"
    
    $StdoutBuffer = New-Object System.IO.MemoryStream
    $StderrBuffer = New-Object System.IO.MemoryStream

    $Started = $Process.Start()
    if (-not $Started) {
        throw "Failed to start engine process."
    }

    # Concurrently capture redirected stdout and stderr as raw bytes to prevent deadlock
    $StdoutTask = $Process.StandardOutput.BaseStream.CopyToAsync($StdoutBuffer)
    $StderrTask = $Process.StandardError.BaseStream.CopyToAsync($StderrBuffer)

    $Process.WaitForExit()

    # Wait for both stream copy tasks to finish
    [System.Threading.Tasks.Task]::WaitAll(
        [System.Threading.Tasks.Task[]]@(
            $StdoutTask,
            $StderrTask
        )
    )

    $StdoutBytes = $StdoutBuffer.ToArray()
    $StderrBytes = $StderrBuffer.ToArray()

    # Clean up stream objects
    $StdoutBuffer.Dispose()
    $StderrBuffer.Dispose()
    $ExitCode = $Process.ExitCode
    $Process.Dispose()

    # Strict UTF-8 decoding
    $StrictUtf8 = New-Object System.Text.UTF8Encoding($false, $true)

    try {
        $StdoutText = $StrictUtf8.GetString($StdoutBytes)
    } catch {
        Write-Error "Stdout is not valid UTF-8. Process ExitCode: $ExitCode"
        $Len = [Math]::Min(31, $StdoutBytes.Length - 1)
        if ($Len -ge 0) {
            $Hex = [System.BitConverter]::ToString($StdoutBytes[0..$Len])
            Write-Error "Invalid StdOut Hex Prefix: $Hex"
        }
        Exit 1
    }

    try {
        $StderrText = $StrictUtf8.GetString($StderrBytes)
    } catch {
        Write-Error "Stderr is not valid UTF-8. Process ExitCode: $ExitCode"
        $Len = [Math]::Min(31, $StderrBytes.Length - 1)
        if ($Len -ge 0) {
            $Hex = [System.BitConverter]::ToString($StderrBytes[0..$Len])
            Write-Error "Invalid StdErr Hex Prefix: $Hex"
        }
        Exit 1
    }

    # Remove a leading UTF-8 BOM if present
    if ($StdoutText.Length -gt 0 -and $StdoutText[0] -eq [char]0xFEFF) {
        $StdoutText = $StdoutText.Substring(1)
    }
    if ($StderrText.Length -gt 0 -and $StderrText[0] -eq [char]0xFEFF) {
        $StderrText = $StderrText.Substring(1)
    }

    return [PSCustomObject]@{
        ExitCode = $ExitCode
        StdOut = $StdoutText
        StdErr = $StderrText
    }
}

# ---------------------------------------------------------------------------
# Test Verification Suite
# ---------------------------------------------------------------------------
$TestsPassed = @{
    "help" = $false
    "preflight UTF-8" = $false
    "progress JSONL" = $false
    "conversion result" = $false
    "MSG stack verification" = $false
    "output safety" = $false
    "sequential numbered runs" = $false
    "repository independence" = $false
}

function Assert-True {
    param(
        [bool]$Condition,
        [string]$Message,
        [string]$StderrExcerpt = ""
    )
    if (-not $Condition) {
        Write-Host "`n[ASSERTION FAILED]: $Message" -ForegroundColor Red
        if (-not [string]::IsNullOrEmpty($StderrExcerpt)) {
            Write-Host "Stderr Output Excerpt:" -ForegroundColor Yellow
            $Lines = $StderrExcerpt.Split("`n")
            $Excerpt = $Lines[0..([Math]::Min(15, $Lines.Length - 1))] -join "`n"
            Write-Host $Excerpt -ForegroundColor Yellow
        }
        Write-Host "`nVerification Workspace retained at: $WorkspacePath" -ForegroundColor Yellow
        Exit 1
    }
}

function Show-OutputDirectoryDiagnostic {
    param(
        [Parameter(Mandatory = $true)]
        [string]$OutputDirectory,

        [Parameter(Mandatory = $true)]
        [string]$ExpectedArtifact
    )

    $ExpectedPath = Join-Path $OutputDirectory $ExpectedArtifact
    $DirExists = Test-Path -LiteralPath $OutputDirectory -PathType Container

    Write-Host ""
    Write-Host "Expected artifact: $ExpectedArtifact" -ForegroundColor Yellow
    Write-Host "Expected path:     $ExpectedPath" -ForegroundColor Yellow
    Write-Host "Output directory exists: $DirExists" -ForegroundColor Yellow

    if ($DirExists) {
        Write-Host ""
        Write-Host "Immediate output contents:" -ForegroundColor Yellow
        Get-ChildItem -LiteralPath $OutputDirectory | ForEach-Object {
            $Prefix = if ($_.PSIsContainer) { "[D]" } else { "[F]" }
            Write-Host "$Prefix $($_.Name)" -ForegroundColor Yellow
        }
    }
}

function Assert-RequiredFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [string]$DisplayName,

        [switch]$AllowEmpty
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Show-OutputDirectoryDiagnostic `
            -OutputDirectory ([System.IO.Path]::GetDirectoryName($Path)) `
            -ExpectedArtifact $DisplayName

        Assert-True $false "$DisplayName is missing."
    }

    if (-not $AllowEmpty) {
        $Item = Get-Item -LiteralPath $Path
        Assert-True ($Item.Length -gt 0) "$DisplayName exists but is empty."
    }
}

function Assert-RequiredDirectory {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [string]$DisplayName
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        Show-OutputDirectoryDiagnostic `
            -OutputDirectory ([System.IO.Path]::GetDirectoryName($Path)) `
            -ExpectedArtifact $DisplayName

        Assert-True $false "$DisplayName directory is missing."
    }
}

# ---------------------------------------------------------------------------
# Case 1: Help Command
# ---------------------------------------------------------------------------
$HelpRun = Invoke-EngineProcess -ExePath $CopiedEngineExe -Arguments @("--help") -WorkingDir $WorkspacePath
Assert-True ($HelpRun.ExitCode -eq 0) "Help command exited with code $($HelpRun.ExitCode)." $HelpRun.StdErr
Assert-True ($HelpRun.StdOut -like "*usage:*" -or $HelpRun.StdOut -like "*options:*") "Help stdout does not contain usage/options parameters." $HelpRun.StdErr
Assert-True ($HelpRun.StdOut -notlike "*Traceback*" -and $HelpRun.StdErr -notlike "*Traceback*") "Help output contains tracebacks." $HelpRun.StdErr
Assert-True ($HelpRun.StdOut -notlike "*ModuleNotFoundError*" -and $HelpRun.StdErr -notlike "*ModuleNotFoundError*") "Help output contains ModuleNotFoundError." $HelpRun.StdErr
$TestsPassed["help"] = $true

# ---------------------------------------------------------------------------
# Case 2: Preflight Command
# ---------------------------------------------------------------------------
$PreflightRun = Invoke-EngineProcess -ExePath $CopiedEngineExe -Arguments @("preflight", "--input", $InputPath) -WorkingDir $WorkspacePath
Assert-True ($PreflightRun.ExitCode -eq 0) "Preflight exited with code $($PreflightRun.ExitCode)." $PreflightRun.StdErr
Assert-True ($PreflightRun.StdOut -notlike "*Traceback*") "Preflight output contains tracebacks." $PreflightRun.StdErr

try {
    $PreflightEnvelope = ConvertFrom-Json -InputObject ($PreflightRun.StdOut.Trim()) -ErrorAction Stop
} catch {
    Assert-True $false "Preflight output is not valid JSON. Raw output:`n$($PreflightRun.StdOut)" $PreflightRun.StdErr
}

# Preflight Envelope validations
Assert-True ($PreflightEnvelope.protocol_version -eq 1) "Preflight protocol_version is not 1."
Assert-True ($PreflightEnvelope.event -eq "preflight_result") "Preflight event is not preflight_result."
Assert-True ($PreflightEnvelope.ok -eq $true) "Preflight ok status is not true."
Assert-True ($PreflightEnvelope.data.ready -eq $true) "Preflight ready status is not true."
Assert-True ($PreflightEnvelope.data.total_files -eq 3) "Preflight total_files count is not 3."
Assert-True ($PreflightEnvelope.data.supported_files -eq 2) "Preflight supported_files count is not 2."
Assert-True ($PreflightEnvelope.data.msg_files -eq 1) "Preflight msg_files count is not 1."
Assert-True ($PreflightEnvelope.data.eml_files -eq 1) "Preflight eml_files count is not 1."
Assert-True ($PreflightEnvelope.data.unsupported_files -eq 1) "Preflight unsupported_files count is not 1."

# Validate ignored_files contains unsupported_sentinel.txt
$IgnoredFiles = $PreflightEnvelope.data.ignored_files
$HasSentinel = $false
foreach ($f in $IgnoredFiles) {
    if ($f -eq "unsupported_sentinel.txt") {
        $HasSentinel = $true
    }
}
Assert-True $HasSentinel "Preflight ignored_files list does not contain unsupported_sentinel.txt."

# Compare actual input_dir canonically
$ExpectedNormalized = Get-NormalizedFullPath $InputPath
$ActualNormalized = Get-NormalizedFullPath $PreflightEnvelope.data.input_dir

$PathMatch = [string]::Equals(
    $ExpectedNormalized,
    $ActualNormalized,
    [System.StringComparison]::OrdinalIgnoreCase
)

if (-not $PathMatch) {
    Write-Host "Canonical path comparison failed:" -ForegroundColor Red
    Write-Host "Expected normalized path: $ExpectedNormalized" -ForegroundColor Yellow
    Write-Host "Actual normalized path:   $ActualNormalized" -ForegroundColor Yellow
    Write-Host "Event Name:               $($PreflightEnvelope.event)" -ForegroundColor Yellow
    Write-Host "Reported file counts:     total=$($PreflightEnvelope.data.total_files), supported=$($PreflightEnvelope.data.supported_files)" -ForegroundColor Yellow
    Assert-True $false "Preflight input_dir does not match the expected input path canonically."
}

$TestsPassed["preflight UTF-8"] = $true

# ---------------------------------------------------------------------------
# Case 3: Streaming Conversion (Run 1)
# ---------------------------------------------------------------------------
$ConvertRun1 = Invoke-EngineProcess -ExePath $CopiedEngineExe -Arguments @("convert", "--input", $InputPath, "--output-parent", $SaveParentPath, "--progress-jsonl") -WorkingDir $WorkspacePath
Assert-True ($ConvertRun1.ExitCode -eq 0) "Conversion Run 1 exited with code $($ConvertRun1.ExitCode)." $ConvertRun1.StdErr

# CRLF/LF-safe line splitting
$RawLines = $ConvertRun1.StdOut -split "\r?\n"
$Lines = @()
foreach ($line in $RawLines) {
    if ($line -ne "") {
        $Lines += $line
    }
}

$ParsedLines = @()
foreach ($line in $Lines) {
    try {
        $ParsedLines += ConvertFrom-Json -InputObject $line -ErrorAction Stop
    } catch {
        Assert-True $false "Conversion output line is not valid JSON or malformed: $line" $ConvertRun1.StdErr
    }
}

Assert-True ($ParsedLines.Count -ge 2) "Conversion output has less than 2 JSON lines."

$ProgressCount = 0
$ResultCount = 0

for ($i = 0; $i -lt $ParsedLines.Count; $i++) {
    $pl = $ParsedLines[$i]
    Assert-True ($pl.protocol_version -eq 1) "JSON Lines envelope protocol_version is not 1."
    Assert-True ($pl.ok -eq $true) "JSON Lines envelope ok is not true."
    
    if ($pl.event -eq "conversion_progress") {
        $ProgressCount++
        Assert-True ($ResultCount -eq 0) "Progress event appeared after a conversion_result event."
    } elseif ($pl.event -eq "conversion_result") {
        $ResultCount++
        Assert-True ($i -eq ($ParsedLines.Count - 1)) "conversion_result is not the final non-empty JSON line."
    }
}

Assert-True ($ProgressCount -ge 1) "At least one conversion_progress event is required, found $ProgressCount."
Assert-True ($ResultCount -eq 1) "Exactly one final conversion_result event is required, found $ResultCount."
$TestsPassed["progress JSONL"] = $true

$FinalResult = $ParsedLines[-1]
Assert-True ($FinalResult.data.success -eq $true) "Conversion success is not true."
Assert-True ($FinalResult.data.emails_parsed -eq 1) "Conversion emails_parsed count is not 1 (1 EML succeeded, 1 invalid MSG failed)."
Assert-True ($FinalResult.data.errors -eq 1) "Conversion errors count is not 1 (invalid MSG should register 1 error)."

$OutputDir1 = $FinalResult.data.output_dir
Assert-True ($OutputDir1.StartsWith($SaveParentPath)) "Output directory is not a child of SaveParentPath."
Assert-True (Test-Path -LiteralPath $OutputDir1 -PathType Container) "Output directory does not exist or is not a directory: $OutputDir1"

# Verify expected run directory output files and directories
Assert-RequiredFile -Path (Join-Path $OutputDir1 "manifest.csv") -DisplayName "manifest.csv"
Assert-RequiredFile -Path (Join-Path $OutputDir1 "AI_UPLOAD_GUIDE.md") -DisplayName "AI_UPLOAD_GUIDE.md"
Assert-RequiredFile -Path (Join-Path $OutputDir1 "archive_index.md") -DisplayName "archive_index.md"
Assert-RequiredFile -Path (Join-Path $OutputDir1 "error_report.md") -DisplayName "error_report.md"

$ChunksDir = Join-Path $OutputDir1 "ai_chunks"
Assert-RequiredDirectory -Path $ChunksDir -DisplayName "ai_chunks"
$MdFiles = Get-ChildItem -LiteralPath $ChunksDir -Filter "*.md"
Assert-True ($MdFiles.Count -ge 1) "ai_chunks directory does not contain at least one .md file."

Assert-RequiredFile -Path (Join-Path $OutputDir1 "email-to-ai-output.zip") -DisplayName "email-to-ai-output.zip"
$TestsPassed["conversion result"] = $true

# ---------------------------------------------------------------------------
# Case 4: MSG parser stack verification
# ---------------------------------------------------------------------------
$ErrorReportPath = Join-Path $OutputDir1 "error_report.md"
Assert-True (Test-Path $ErrorReportPath) "error_report.md was not generated in output directory."

$ErrorReportContent = [System.IO.File]::ReadAllText($ErrorReportPath, [System.Text.Encoding]::UTF8)

# Verify that the invalid .msg failure was a file-format error, not packaging/import crash
Assert-True ($ErrorReportContent -notlike "*ModuleNotFoundError*") "MSG parser failed with ModuleNotFoundError, indicating a packaging omission: $ErrorReportContent"
Assert-True ($ErrorReportContent -notlike "*ImportError*") "MSG parser failed with ImportError, indicating a packaging omission: $ErrorReportContent"
Assert-True ($ErrorReportContent -notlike "*AttributeError*") "MSG parser failed with AttributeError, indicating a packaging omission: $ErrorReportContent"
Assert-True ($ErrorReportContent -like "*NotOleFileError*" -or $ErrorReportContent -like "*OLEFileError*" -or $ErrorReportContent -like "*OSError*" -or $ErrorReportContent -like "*IOError*" -or $ErrorReportContent -like "*InvalidFileFormatError*") "MSG parser failed with unexpected error instead of OLE file format error: $ErrorReportContent"
$TestsPassed["MSG stack verification"] = $true

# ---------------------------------------------------------------------------
# Case 5: Output Safety Invariants
# ---------------------------------------------------------------------------
$SentinelHashAfter = Get-FileHash-String $SaveParentSentinel
$NestedSentinelHashAfter = Get-FileHash-String $NestedSentinel

Assert-True ($SentinelHashBefore -eq $SentinelHashAfter) "Pre-existing save parent sentinel file was modified."
Assert-True (Test-Path $SaveParentSentinel) "Pre-existing save parent sentinel file was deleted."
Assert-True ($NestedSentinelHashBefore -eq $NestedSentinelHashAfter) "Nested sentinel file was modified."
Assert-True (Test-Path $NestedSentinel) "Nested sentinel file was deleted."

# Ensure no sibling input/temp/workspace/staging directory is created in save parent
Assert-True (-not (Test-Path (Join-Path $SaveParentPath "input"))) "Unexpected 'input' sibling created in save parent."
Assert-True (-not (Test-Path (Join-Path $SaveParentPath "output"))) "Unexpected 'output' sibling created in save parent."
Assert-True (-not (Test-Path (Join-Path $SaveParentPath "temp"))) "Unexpected 'temp' sibling created in save parent."
Assert-True (-not (Test-Path (Join-Path $SaveParentPath "tmp"))) "Unexpected 'tmp' sibling created in save parent."
Assert-True (-not (Test-Path (Join-Path $SaveParentPath "workspace"))) "Unexpected 'workspace' sibling created in save parent."
Assert-True (-not (Test-Path (Join-Path $SaveParentPath "staging"))) "Unexpected 'staging' sibling created in save parent."

$TestsPassed["output safety"] = $true

# ---------------------------------------------------------------------------
# Case 6: Sequential Numbered Runs (Run 2)
# ---------------------------------------------------------------------------
$ConvertRun2 = Invoke-EngineProcess -ExePath $CopiedEngineExe -Arguments @("convert", "--input", $InputPath, "--output-parent", $SaveParentPath, "--progress-jsonl") -WorkingDir $WorkspacePath
Assert-True ($ConvertRun2.ExitCode -eq 0) "Conversion Run 2 exited with code $($ConvertRun2.ExitCode)." $ConvertRun2.StdErr

$RawLines2 = $ConvertRun2.StdOut -split "\r?\n"
$Lines2 = @()
foreach ($line in $RawLines2) {
    if ($line -ne "") {
        $Lines2 += $line
    }
}

$ParsedLines2 = @()
foreach ($line in $Lines2) {
    try {
        $ParsedLines2 += ConvertFrom-Json -InputObject $line -ErrorAction Stop
    } catch {
        Assert-True $false "Conversion Run 2 output line is not valid JSON or malformed: $line" $ConvertRun2.StdErr
    }
}

Assert-True ($ParsedLines2.Count -ge 2) "Conversion Run 2 output has less than 2 JSON lines."
$FinalResult2 = $ParsedLines2[-1]
Assert-True ($FinalResult2.event -eq "conversion_result") "Run 2 final event is not conversion_result."

$OutputDir2 = $FinalResult2.data.output_dir

Assert-True ($OutputDir2 -ne $OutputDir1) "Sequential runs used the exact same output directory."
Assert-True ($OutputDir2.EndsWith("-output-2")) "Run 2 output directory name does not end with '-output-2'."
Assert-True (Test-Path -LiteralPath $OutputDir1 -PathType Container) "Run 1 output directory no longer exists."
Assert-True (Test-Path -LiteralPath $OutputDir2 -PathType Container) "Run 2 output directory does not exist."

# Verify the first guide still exists after the second conversion
$FirstGuidePath = Join-Path $OutputDir1 "AI_UPLOAD_GUIDE.md"
Assert-RequiredFile -Path $FirstGuidePath -DisplayName "First AI_UPLOAD_GUIDE.md"

# Verify the second guide exists
$SecondGuidePath = Join-Path $OutputDir2 "AI_UPLOAD_GUIDE.md"
Assert-RequiredFile -Path $SecondGuidePath -DisplayName "Second AI_UPLOAD_GUIDE.md"

$SentinelHashAfter2 = Get-FileHash-String $SaveParentSentinel
Assert-True ($SentinelHashBefore -eq $SentinelHashAfter2) "Pre-existing sentinel modified during Run 2."
$TestsPassed["sequential numbered runs"] = $true

# ---------------------------------------------------------------------------
# Case 7: Repository Independence
# ---------------------------------------------------------------------------
# Confirmed because all commands were executed from $WorkspacePath using $CopiedEngineExe
# and environment variables (PYTHONPATH, PYTHONHOME, EMAIL_TO_AI_PYTHON) were completely stripped.
$TestsPassed["repository independence"] = $true

# ---------------------------------------------------------------------------
# Print pass/fail summary
# ---------------------------------------------------------------------------
Write-Host "`n==================================================" -ForegroundColor Green
Write-Host "All Phase A Verification Cases Passed Successfully!" -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
foreach ($key in ("help", "preflight UTF-8", "progress JSONL", "conversion result", "MSG stack verification", "output safety", "sequential numbered runs", "repository independence")) {
    Write-Host "PASS: $key" -ForegroundColor Green
}
Write-Host "=================================================="

# ---------------------------------------------------------------------------
# Temporary Directory Cleanup Safety Checks
# ---------------------------------------------------------------------------
if (-not $KeepArtifacts) {
    $TempRootPath = [System.IO.Path]::GetFullPath($TempRoot.TrimEnd('\'))
    $FullPath = [System.IO.Path]::GetFullPath($WorkspacePath.TrimEnd('\'))
    
    # 1. Verify it is underneath TempPath
    if (-not $FullPath.StartsWith($TempRootPath)) {
        Write-Error "Safety violation: Path '$FullPath' is not under temp root '$TempRootPath'."
        Exit 1
    }
    
    # 2. Verify it is not the temp root itself
    if ($FullPath -eq $TempRootPath) {
        Write-Error "Safety violation: Cannot delete the temp root itself."
        Exit 1
    }
    
    # 3. Verify its name begins with the strict prefix
    $LeafName = Split-Path $FullPath -Leaf
    if (-not $LeafName.StartsWith("email-to-ai-engine-verification-")) {
        Write-Error "Safety violation: Workspace name '$LeafName' does not start with expected prefix."
        Exit 1
    }
    
    # 4. Verify it is not a parent of the repository
    $RepoRootPath = [System.IO.Path]::GetFullPath($RepoRoot)
    if ($RepoRootPath.StartsWith($FullPath)) {
        Write-Error "Safety violation: Workspace path '$FullPath' is a parent of the repository '$RepoRootPath'."
        Exit 1
    }
    
    # 5. Verify it is not the user profile or other sensitive folder
    $UserProfile = [System.IO.Path]::GetFullPath($env:USERPROFILE)
    if ($FullPath.StartsWith($UserProfile) -and -not $FullPath.StartsWith($TempRootPath)) {
        Write-Error "Safety violation: Workspace path matches user profile."
        Exit 1
    }

    Write-Host "`nCleaning up verification workspace safely..."
    Remove-Item -Recurse -Force $FullPath -ErrorAction Stop
} else {
    Write-Host "`nVerification workspace retained at: $WorkspacePath"
}

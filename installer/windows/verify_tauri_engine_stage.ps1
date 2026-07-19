param(
    [string]$SourceDirectory = "",
    [string]$StagedDirectory = "",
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

# Resolve default paths if not provided
if ([string]::IsNullOrEmpty($SourceDirectory)) {
    $SourceDirectory = Join-Path $ScriptDir "dist\email-to-ai-engine"
}
$SourceDirectory = [System.IO.Path]::GetFullPath($SourceDirectory)

if ([string]::IsNullOrEmpty($StagedDirectory)) {
    $StagedDirectory = Join-Path $RepoRoot "desktop\src-tauri\resources\email-to-ai-engine"
}
$StagedDirectory = [System.IO.Path]::GetFullPath($StagedDirectory)

# Validate staged engine folder exists
if (-not (Test-Path $StagedDirectory)) {
    Write-Error "Staged engine directory does not exist at: $StagedDirectory"
    Exit 1
}

$StagedExe = Join-Path $StagedDirectory "email-to-ai-engine.exe"
if (-not (Test-Path $StagedExe)) {
    Write-Error "Staged engine executable does not exist at: $StagedExe"
    Exit 1
}

$StagedInternal = Join-Path $StagedDirectory "_internal"
if (-not (Test-Path $StagedInternal -PathType Container)) {
    Write-Error "Staged _internal directory is missing at: $StagedInternal"
    Exit 1
}

# Compare source and staged relative paths, sizes, counts, and hashes
if (Test-Path $SourceDirectory) {
    Write-Host "Comparing staged engine against source: $SourceDirectory"
    
    $SourceExe = Join-Path $SourceDirectory "email-to-ai-engine.exe"
    if (-not (Test-Path $SourceExe)) {
        Write-Error "Source engine executable not found: $SourceExe"
        Exit 1
    }

    # Compare hashes
    $SourceHash = (Get-FileHash $SourceExe -Algorithm SHA256).Hash
    $StagedHash = (Get-FileHash $StagedExe -Algorithm SHA256).Hash
    if ($SourceHash -ne $StagedHash) {
        Write-Error "Hash mismatch between source executable ($SourceHash) and staged executable ($StagedHash)."
        Exit 1
    }
    Write-Host "PASS: Executable SHA-256 hashes match ($StagedHash)." -ForegroundColor Green

    # Get all files and compare relative paths and sizes
    $SourceFiles = Get-ChildItem -Path $SourceDirectory -Recurse -File
    $StagedFiles = Get-ChildItem -Path $StagedDirectory -Recurse -File

    $SourceRelMap = @{}
    foreach ($file in $SourceFiles) {
        $RelPath = $file.FullName.Substring($SourceDirectory.Length + 1)
        $SourceRelMap[$RelPath] = $file.Length
    }

    $StagedRelMap = @{}
    foreach ($file in $StagedFiles) {
        $RelPath = $file.FullName.Substring($StagedDirectory.Length + 1)
        $StagedRelMap[$RelPath] = $file.Length
    }

    if ($SourceRelMap.Keys.Count -ne $StagedRelMap.Keys.Count) {
        Write-Error "Verification failed: file counts mismatch (Source: $($SourceRelMap.Keys.Count), Staged: $($StagedRelMap.Keys.Count))."
        Exit 1
    }
    Write-Host "PASS: File counts match ($($StagedFiles.Count) files)." -ForegroundColor Green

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
    Write-Host "PASS: Complete relative file-path set and sizes match exactly." -ForegroundColor Green
} else {
    Write-Host "Source directory not found. Skipping file comparison and hash verification." -ForegroundColor Yellow
}

# Setup temp workspace
$TempRoot = [System.IO.Path]::GetTempPath()
$UniqueId = [System.Guid]::NewGuid().ToString("N")
# Unicode path containing Korean characters
# Construct Unicode string dynamically to ensure encoding independence
$KoreanSample = -join (0xD55C, 0xAD6D, 0xC5B4 | ForEach-Object { [char]::ConvertFromUtf32($_) }) # Hangul for Korean
$WorkspaceName = "email-to-ai-staged-verification-$UniqueId-$KoreanSample"
$WorkspacePath = Join-Path $TempRoot $WorkspaceName

Write-Host "Creating unique test workspace outside repository at: $WorkspacePath"
New-Item -ItemType Directory -Path $WorkspacePath -Force | Out-Null

# Create synthetic input directory for preflight
$InputPath = Join-Path $WorkspacePath "synthetic_input"
New-Item -ItemType Directory -Path $InputPath -Force | Out-Null

$EmlFile = Join-Path $InputPath ("test_unicode_" + $KoreanSample + ".eml")
$EmlContent = "From: sender@example.com`r`nTo: recipient@example.com`r`nSubject: Test`r`nContent-Type: text/plain; charset=utf-8`r`n`r`nHello World`r`n"
[System.IO.File]::WriteAllText($EmlFile, $EmlContent, [System.Text.Encoding]::UTF8)

# Execute Process Helper
function Invoke-StagedProcess {
    param(
        [string]$ExePath,
        [string[]]$Arguments,
        [string]$WorkingDir
    )

    $StartInfo = New-Object System.Diagnostics.ProcessStartInfo
    $StartInfo.FileName = $ExePath
    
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

    # Clear environment variables
    $StartInfo.EnvironmentVariables.Remove("PYTHONPATH")
    $StartInfo.EnvironmentVariables.Remove("PYTHONHOME")
    $StartInfo.EnvironmentVariables.Remove("EMAIL_TO_AI_PYTHON")
    $StartInfo.EnvironmentVariables.Remove("EMAIL_TO_AI_ENGINE")

    $Process = New-Object System.Diagnostics.Process
    $Process.StartInfo = $StartInfo

    Write-Host "Running staged engine: $($ExePath) $($StartInfo.Arguments)"
    
    $StdoutBuffer = New-Object System.IO.MemoryStream
    $StderrBuffer = New-Object System.IO.MemoryStream

    if (-not $Process.Start()) {
        throw "Failed to start staged process."
    }

    $StdoutTask = $Process.StandardOutput.BaseStream.CopyToAsync($StdoutBuffer)
    $StderrTask = $Process.StandardError.BaseStream.CopyToAsync($StderrBuffer)

    $Process.WaitForExit()

    [System.Threading.Tasks.Task]::WaitAll(@($StdoutTask, $StderrTask))

    $StdoutBytes = $StdoutBuffer.ToArray()
    $StderrBytes = $StderrBuffer.ToArray()

    $StdoutBuffer.Dispose()
    $StderrBuffer.Dispose()
    $ExitCode = $Process.ExitCode
    $Process.Dispose()

    # Strictly decode UTF-8 output as raw bytes
    $StrictUtf8 = New-Object System.Text.UTF8Encoding($false, $true)
    $StdoutText = $StrictUtf8.GetString($StdoutBytes)
    $StderrText = $StrictUtf8.GetString($StderrBytes)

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

# Help check
$HelpResult = Invoke-StagedProcess -ExePath $StagedExe -Arguments @("--help") -WorkingDir $WorkspacePath
if ($HelpResult.ExitCode -ne 0) {
    Write-Error "Help command failed with code $($HelpResult.ExitCode). Stderr: $($HelpResult.StdErr)"
    Exit 1
}
if ($HelpResult.StdOut -notlike "*usage:*" -and $HelpResult.StdOut -notlike "*options:*") {
    Write-Error "Help output is missing usage/options patterns. Stdout: $($HelpResult.StdOut)"
    Exit 1
}
Write-Host "PASS: --help invoked successfully." -ForegroundColor Green

# Preflight check
$PreflightResult = Invoke-StagedProcess -ExePath $StagedExe -Arguments @("preflight", "--input", $InputPath) -WorkingDir $WorkspacePath
if ($PreflightResult.ExitCode -ne 0) {
    Write-Error "Preflight failed with code $($PreflightResult.ExitCode). Stderr: $($PreflightResult.StdErr)"
    Exit 1
}

# Parse JSON
try {
    $Envelope = ConvertFrom-Json -InputObject ($PreflightResult.StdOut.Trim()) -ErrorAction Stop
} catch {
    Write-Error "Preflight output is not valid JSON. Stdout: $($PreflightResult.StdOut)"
    Exit 1
}

if ($Envelope.protocol_version -ne 1 -or $Envelope.ok -ne $true -or $Envelope.event -ne "preflight_result") {
    Write-Error "Preflight response envelope does not match protocol contract. Envelope: $Envelope"
    Exit 1
}
if ($Envelope.data.supported_files -ne 1) {
    Write-Error "Preflight did not detect the synthetic EML file. Data: $($Envelope.data)"
    Exit 1
}
Write-Host "PASS: Synthetic preflight scan invoked and validated successfully." -ForegroundColor Green

# Cleanup Workspace
if (-not $KeepArtifacts) {
    $TempRootPath = [System.IO.Path]::GetFullPath($TempRoot.TrimEnd('\'))
    $FullPath = [System.IO.Path]::GetFullPath($WorkspacePath.TrimEnd('\'))
    
    if (-not $FullPath.StartsWith($TempRootPath) -or $FullPath -eq $TempRootPath) {
        Write-Error "Safety violation: Invalid cleanup path."
        Exit 1
    }
    
    $LeafName = Split-Path $FullPath -Leaf
    if (-not $LeafName.StartsWith("email-to-ai-staged-verification-")) {
        Write-Error "Safety violation: Leaf name mismatch."
        Exit 1
    }

    Write-Host "Cleaning up staged verification workspace safely..."
    Remove-Item -Recurse -Force $FullPath -ErrorAction Stop
} else {
    Write-Host "Verification workspace retained at: $WorkspacePath"
}

Write-Host "`n==================================================" -ForegroundColor Green
Write-Host "Staged Tauri Engine Verification Succeeded!" -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green

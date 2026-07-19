# Standalone Windows Engine - Phase A Packaging

This directory contains the packaging specifications, build tools, and verification scripts to bundle the native Python desktop bridge and its pipeline into a standalone Windows `onedir` engine.

## Purpose

Phase A packages the native Python desktop bridge into a self-contained, reproducible Windows `onedir` engine folder (`email-to-ai-engine/`). 
* The engine runs directly on target machines without requiring a Python installation, a virtual environment, the original source repository, or `PYTHONPATH` environment variables.
* **Tauri Integration**: During this Phase A, the engine is built and verified standalone. It is **not** yet connected to Tauri, and no `externalBin` configuration or process runner modifications are made (reserved for Phase B).

---

## Prerequisites (Native Windows)

1. **Native Windows OS**: PyInstaller builds must be run on native Windows, not in WSL.
2. **Supported Windows Python**: Python (>= 3.10) matching the project's requirement.
3. **Dependencies Installed**: Local `email-to-ai` project dependencies must be active.
4. **PyInstaller installed**: The `installer` extra package group containing PyInstaller 6.x must be installed.

---

## Build & Verification Commands

Execute these commands from a native Windows PowerShell console inside your repository clone:

### 1. Environment Setup

```powershell
# Set location to the repository clone directory
Set-Location "$HOME\projects\email-to-ai-desktop"

# Activate your local virtual environment
.\.venv\Scripts\Activate.ps1

# Install the application and packaging dependencies in editable mode
python -m pip install -e ".[ui,installer]"
```

### 2. Build the onedir Engine

```powershell
# Run the build script to generate the onedir engine
.\installer\windows\build_engine.ps1
```

### 3. Verify the Packaged Engine

```powershell
# Run the standalone verification script (neutralizes active environment variables)
.\installer\windows\verify_engine.ps1
```

---

## Packaging & Artifacts Structure

Upon a successful build, PyInstaller outputs the executable and its runtime dependencies into:
* **Output Path**: `installer/windows/dist/email-to-ai-engine/`

### Critical Packaging Rules

> [!IMPORTANT]
> * **The entire folder is the artifact**: Copying only `email-to-ai-engine.exe` to another location or machine will not work. The executable depends strictly on the `_internal/` directory containing the bundled Python interpreter, compiled C extensions, and dependencies.
> * **Keep `_internal` adjacent**: The `_internal/` folder must always remain in the same directory beside the `email-to-ai-engine.exe` executable.

Expected folder layout:
```text
installer/windows/dist/email-to-ai-engine/
├── email-to-ai-engine.exe   <-- Main executable
└── _internal/               <-- Standard library, packaged extensions, and data assets
```

---

## Manual Engine Execution Examples

You can call the built engine executable directly from PowerShell/cmd. 

### 1. View Help Context
Prints human-readable argument parsing syntax to `stdout`.
```powershell
.\installer\windows\dist\email-to-ai-engine\email-to-ai-engine.exe --help
```

### 2. Preflight Scan
Scans a target directory and returns a single UTF-8 JSON envelope detailing supported `.msg`/`.eml` file counts and sizes.
```powershell
.\installer\windows\dist\email-to-ai-engine\email-to-ai-engine.exe preflight --input "C:\path\to\emails"
```

### 3. Streaming Conversion
Processes the email directory, writing output files to a newly allocated unique numbered child folder under the specified parent, while streaming JSON Lines progress messages to `stdout`.
```powershell
.\installer\windows\dist\email-to-ai-engine\email-to-ai-engine.exe convert --input "C:\path\to\emails" --output-parent "C:\path\to\save\location" --progress-jsonl
```

---

## Phase B: Tauri Integration (Bundled PyInstaller onedir Engine Resource)

In Phase B, the validated Phase A `onedir` engine is integrated directly into the Tauri desktop application as a **bundled PyInstaller onedir engine resource** (Tauri `externalBin` is not used in this phase).

### 1. Staging the Engine
To package the engine into the Tauri resources directory, run the staging script from a native Windows PowerShell console:
```powershell
# Stages the engine recursively and verifies hashes/file structures
.\installer\windows\stage_tauri_engine.ps1
```
This copies the engine layout from `installer/windows/dist/email-to-ai-engine/` recursively to `desktop/src-tauri/resources/email-to-ai-engine/` and performs strict validation checks (relative file structure, sizes, file count, and executable hash).

### 2. Verifying the Staged Engine
Verify that the staged engine resource executes and behaves correctly outside the repository environment:
```powershell
# Runs preflight and help checks on the staged engine with cleared env vars
.\installer\windows\verify_tauri_engine_stage.ps1
```

### 3. Running the App
Once staged, you can launch the Tauri desktop application in development mode:
```powershell
# Clear environment overrides to run using the bundled resource engine
Remove-Item Env:EMAIL_TO_AI_PYTHON -ErrorAction SilentlyContinue
Remove-Item Env:EMAIL_TO_AI_ENGINE -ErrorAction SilentlyContinue

Set-Location .\desktop
npm run tauri dev
```

---

## Development Environment Overrides

For development/debug builds only, the Rust runner supports the following overrides:
* **`EMAIL_TO_AI_ENGINE`**: Points directly to a standalone engine executable (takes precedence, bypasses Python environment launch).
* **`EMAIL_TO_AI_PYTHON`**: Points to a virtual environment Python executable (launches the Python desktop bridge module).

> [!IMPORTANT]
> - These overrides are **development-only** and are strictly ignored in production/release builds.
> - Production builds only resolve the bundled PyInstaller onedir engine resource to prevent execution of untrusted binaries.

---

## Troubleshooting & Internals

### 1. Logging and Protocol Streams
* **`stdout`**: Reserved exclusively for machine-readable JSON/JSONL protocol messages (except when executing `--help`). Do not add human-readable print statements targeting `stdout` in the entry point or bridge.
* **`stderr`**: Reserved for logging, diagnostic, and error tracebacks. If the bridge starts but emits no JSON on `stdout`, check `stderr` for exception tracebacks.
* **`console=True`**: Required to keep standard I/O pipes open so Tauri's subprocess runner can read progress streams.

### 2. Phase B Common Issues
* **Staged Engine Missing / `_internal` missing**: Ensure you run `stage_tauri_engine.ps1` before launching the app. The adjacent `_internal/` folder must exist beside the executable.
* **Tauri Bundle Resource Missing**: Verify `desktop/src-tauri/tauri.conf.json` contains:
  ```json
  "resources": {
    "resources/email-to-ai-engine/": "email-to-ai-engine/"
  }
  ```
* **Overrides in Release Build**: If you set `EMAIL_TO_AI_PYTHON` or `EMAIL_TO_AI_ENGINE` in a release build, they will be ignored. This is expected security behavior.
* **Antivirus Quarantine**: Packaged executables can trigger antivirus heuristics. If the engine fails to launch, check your security logs.

---

## Phase C: Windows NSIS Installer Release

Phase C packages the desktop application along with the bundled PyInstaller `onedir` engine resource into a single native Windows NSIS installer setup executable:

```
installer/windows/release/
├── email-to-ai_0.1.1_windows_x64_setup.exe
├── email-to-ai_0.1.1_windows_x64_setup.exe.sha256
└── release-info.json
```

### 1. Build Commands
Run the orchestrator build script from a native Windows PowerShell console at the repository root:

* **Safest Reproducible Release Build (Rebuilds PyInstaller engine & runs all checks):**
  ```powershell
  .\installer\windows\build_installer.ps1
  ```
* **Acceptance Build (Reuses existing Phase A built engine, runs all tests, requires clean Git):**
  ```powershell
  .\installer\windows\build_installer.ps1 -ReuseEngine
  ```
* **Development Smoke Build (Fastest check while files are uncommitted):**
  ```powershell
  # Skipped tests reduce pre-build confidence, but tauri's internal beforeBuildCommand still compiles frontend assets
  .\installer\windows\build_installer.ps1 -ReuseEngine -SkipTests -AllowDirty
  ```

### 2. Verification Command
To verify the generated setup executable's integrity and metadata correctness without running it:
```powershell
.\installer\windows\verify_installer.ps1
```
This script validates:
* Installer existence and leaf file type.
* Non-empty file size.
* Matches calculated SHA-256 against `.sha256` and `release-info.json` values.
* Matches version (`0.1.1`), product name (`email-to-ai`), architecture (`x64`), and target (`x86_64-pc-windows-msvc`) against the Tauri settings.
* Validates Authenticode signature using `Get-AuthenticodeSignature` (succeeds with a warning on `NotSigned`, fails on corrupted signatures).

### 3. Installation Behaviour & Constraints
* **Installation Mode:** Explicitly uses `currentUser` mode. The installer does not request Administrator/UAC elevation and writes solely to the user's local directories.
* **WebView2 Runtime:** Uses `downloadBootstrapper` mode (silent). If the target computer lacks the Microsoft Edge WebView2 runtime, it will download and install it during setup (requires an internet connection).
* **Unsigned Status:** Because this private MVP installer is unsigned, Windows SmartScreen may display a warning depending on the computer, download origin, and reputation.
* **Release Exclusions:** Automatic updates, MSI installer target, custom NSIS branding, and code-signing integration are excluded from this MVP phase.

---

## Release Notes

### v0.1.1
*   Licensing compliance update.
*   Changed project licence to GNU GPL v3.0.
*   Added third-party licence notice support.
*   No functional changes.

### v0.1.0
*   Initial MVP private release.



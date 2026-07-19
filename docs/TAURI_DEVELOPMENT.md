# Tauri Desktop Development Guide

`email-to-ai` Phase 2 implements a native Windows desktop application using
Tauri 2, Vite, and Vanilla TypeScript.  The Python application layer is
invoked as a child process via the documented JSON bridge protocol.

---

## Architecture

```
Vanilla TypeScript frontend (Vite + TypeScript)
    ↓  invoke("preflight_directory" | "convert_directory")
Rust Tauri command layer   (src-tauri/src/lib.rs)
    ↓  std::process::Command  (spawn_blocking)
python -m email_to_ai.desktop_bridge
    ↓
email_to_ai.application  (scan_directory / run_conversion_to_new_directory)
    ↓  clear_output=False ALWAYS
email_to_ai.pipeline.process_directory()
    ↓
existing parsers / cleaners / exporters (unchanged)
```

### Key design decisions

| Concern | Decision |
|---|---|
| Python invocation | Rust `std::process::Command`, not JS shell execution |
| Stdout decoding | Strict UTF-8 bytes (`String::from_utf8`) |
| Blocking safety | Both commands use `spawn_blocking` — async thread never blocks |
| Python resolution | `EMAIL_TO_AI_PYTHON` env var, then `python` on PATH |
| Output safety | Unique numbered child directory; parent never cleared |
| Progress | Implemented with streaming JSON Lines and Tauri events |
| Sidecar | Not yet bundled (Phase 3) |

---

## Output-Directory Safety

> **P0 Safety Invariant**
>
> A user-selected output folder is a **PARENT SAVE LOCATION** only.
> The application must never clear, delete, or overwrite files in the
> parent directory.

### What the P0 repair changed

| Old behaviour | New behaviour |
|---|---|
| Frontend passed parent dir as exact output | Frontend passes parent as `output_parent_dir` |
| Rust `convert_directory(clear: bool)` | Rust `convert_directory(output_parent_dir)` — no `clear` |
| Bridge used `--output` + optional `--clear` | Bridge uses `--output-parent` only |
| `run_conversion(clear=True)` called | `run_conversion_to_new_directory()` called |
| Pipeline ran with `clear_output=True` | Pipeline always runs with `clear_output=False` |
| User data at risk of deletion | User data guaranteed safe |

### Numbered output directories

Each conversion creates a unique child directory:

```
C:\Users\Alice\Downloads\email-to-ai-2026-07-17-output-1\
C:\Users\Alice\Downloads\email-to-ai-2026-07-17-output-2\
```

The allocation is atomic (`mkdir(exist_ok=False)`) so concurrent calls
always receive distinct directories.

### UI wording change

| Old label | New label |
|---|---|
| "Output folder" | "Save location" |
| (no explanation) | "A new numbered output folder will be created here. Existing files will not be changed." |

### Open Output Folder behaviour

"Open Output Folder" opens `output_dir` (the actual created run directory),
**not** `output_parent_dir` (the save location the user selected).
This is intentional — it shows the user the results of this specific run.

---

## State Machine (Spinner Visibility)

The UI state machine has 6 states:

```
idle → scanning → ready → converting → success
                  ready → converting → error
```

Spinner visibility rules (enforced by the single `render()` function):

| State | Scanning indicator | Converting indicator |
|---|---|---|
| `idle` | hidden | hidden |
| `scanning` | **visible** | hidden |
| `ready` | hidden | hidden |
| `converting` | hidden | **visible** |
| `success` | hidden | hidden |
| `error` | hidden | hidden |

The root cause of the original spinner bugs was that `.scanning-note` and
`.converting-note` have `display: flex` in CSS, which overrode the HTML
`hidden` attribute.  The fix is a global CSS rule:

```css
[hidden] { display: none !important; }
```

---

## Prerequisites (Windows)

1. **Python** (≥ 3.10) — the email-to-ai package must be installed in an
   accessible virtual environment.
2. **Node.js** (≥ 18 LTS) — for the Vite frontend toolchain.
3. **Rust** (stable, ≥ 1.77) — via https://rustup.rs/
4. **Tauri prerequisites** — WebView2 (Windows 11 includes it; install
   from https://developer.microsoft.com/en-us/microsoft-edge/webview2/ if
   missing on Windows 10).
5. **Visual Studio Build Tools** — required by the Rust toolchain on Windows.

---

## Python Environment Setup

Activate the project virtual environment **before** launching the Tauri
development server:

```powershell
# From the repository root
Set-Location "$HOME\projects\email-to-ai"
.\.venv\Scripts\Activate.ps1

# Confirm the package is installed
python -m email_to_ai.desktop_bridge --version
# Expected output: protocol_version=1

# Move into the desktop sub-project
Set-Location .\desktop
```

### Optional: explicit Python override

```powershell
$env:EMAIL_TO_AI_PYTHON = "C:\Users\you\projects\email-to-ai\.venv\Scripts\python.exe"
```

---

## Build and Validation Commands

### Python tests (from repo root, not desktop/)

```powershell
Set-Location "$HOME\projects\email-to-ai"
.\.venv\Scripts\Activate.ps1
python -m compileall -q src tests
pytest
```

Expected: all tests pass (142+ as of P0 repair).

### TypeScript type-check + production bundle

```powershell
npm install
npm run build
```

Runs `tsc && vite build` and produces the frontend bundle in `dist/`.

### Rust check (no full compile)

```powershell
cargo check --manifest-path .\src-tauri\Cargo.toml
```

Validates types and Tauri macro expansion without a full build.

---

## Development Launch

After confirming all checks pass:

```powershell
# With venv active and inside desktop/
npm run tauri dev
```

> **Note:** This opens a native desktop window and cannot be run by the
> coding agent in WSL/headless mode.  Run it manually on native Windows.

---

## Debugging the Bridge Connection

### Test preflight directly (PowerShell)

```powershell
python -m email_to_ai.desktop_bridge preflight --input "C:\path\to\emails"
```

### Test safe conversion directly (PowerShell)

```powershell
python -m email_to_ai.desktop_bridge convert \
  --input "C:\path\to\emails" \
  --output-parent "C:\Users\You\Desktop"
```

Expected: creates `C:\Users\You\Desktop\email-to-ai-YYYY-MM-DD-output-1\`

### Common issues

| Symptom | Fix |
|---|---|
| "Python executable not found" | Activate venv; or set `$env:EMAIL_TO_AI_PYTHON` |
| Empty bridge response | `pip install -e .` in venv |
| `UnicodeEncodeError` in bridge | Do not use `chcp 65001` — bridge writes to `sys.stdout.buffer` |
| Spinner stuck after scan | Check `[hidden]` CSS rule is first in `styles.css` |

---

## Current Limitations (Phase B)

| Limitation | Planned fix |
|---|---|
| No conversion cancellation | Future |
| No auto-update | Future |
| Windows only tested | macOS/Linux follow from Tauri cross-platform support |

---

## Phase A: PyInstaller Standalone Engine

Phase A freezes the Python desktop bridge into a standalone Windows `onedir` engine. The engine runs independently of a Python installation or virtual environment.

For build instructions and troubleshooting details, see [installer/windows/README.md](../installer/windows/README.md).

### Build and Verification Commands

```powershell
# From the native Windows clone root
Set-Location "$HOME\projects\email-to-ai"
.\.venv\Scripts\Activate.ps1

# Install packaging dependencies
python -m pip install -e ".[ui,installer]"

# Run PyInstaller build
.\installer\windows\build_engine.ps1

# Execute verification suite
.\installer\windows\verify_engine.ps1
```

## Phase B: Tauri Integration (Bundled PyInstaller onedir Engine Resource)

Phase B integrates the validated `onedir` engine directory directly into the Tauri desktop application. The entire `email-to-ai-engine` folder (including its adjacent `_internal/` directory) is bundled under Tauri resources and resolved at runtime via the official Rust resource path resolver APIs.

### Staging and Verification Commands

```powershell
# Stages the engine recursively and verifies hashes/file structures
.\installer\windows\stage_tauri_engine.ps1

# Runs preflight and help checks on the staged engine with cleared env vars
.\installer\windows\verify_tauri_engine_stage.ps1
```

Once verified, run the Tauri development server with environment overrides cleared to test the resource resolution:

```powershell
Remove-Item Env:EMAIL_TO_AI_PYTHON -ErrorAction SilentlyContinue
Remove-Item Env:EMAIL_TO_AI_ENGINE -ErrorAction SilentlyContinue

Set-Location .\desktop
npm run tauri dev
```

### Development Environment Overrides

For development/testing, the Rust bridge execution layer supports:
- **`EMAIL_TO_AI_ENGINE`**: Points directly to a standalone engine executable.
- **`EMAIL_TO_AI_PYTHON`**: Points to a virtual environment Python executable.

These overrides are **strictly development-only** (only compiled in debug builds via `#[cfg(debug_assertions)]`) and are completely ignored in production release builds to prevent binary execution exploits.

## Phase C: Windows NSIS Installer Release

Phase C packages the desktop application along with the bundled PyInstaller `onedir` engine resource into a single native Windows NSIS installer setup executable:

```
installer/windows/release/
├── email-to-ai_0.1.1_windows_x64_setup.exe
├── email-to-ai_0.1.1_windows_x64_setup.exe.sha256
└── release-info.json
```

### 1. Staging & Build Orchestrator
Run the release build script from a native Windows PowerShell console:
```powershell
Set-Location "$HOME\projects\email-to-ai"

# Run a complete build (Compiles Phase A and stages/builds installer)
.\installer\windows\build_installer.ps1

# Run an acceptance build (Reuses pre-built engine, runs all check suites, requires clean Git)
.\installer\windows\build_installer.ps1 -ReuseEngine
```

* **Note:** The build script performs automated pre-release checks (Python `pytest`, cargo checks, frontend builds, privacy validations, and icon resolution checks) and ignores dev-only overrides.
* **Skipped tests:** Specifying `-SkipTests` (e.g. `.\installer\windows\build_installer.ps1 -ReuseEngine -SkipTests -AllowDirty`) skips verification checks for rapid iteration, but Tauri's internal build pipeline will still perform standard production bundle builds. Skip status is tracked in `release-info.json`.

### 2. Verification
Verify the built installer's integrity and configuration metadata without executing the setup binary:
```powershell
.\installer\windows\verify_installer.ps1
```
This utility validates hashes, metadata match (name, version, architecture, and MSVC host targets), and reports the Authenticode signature status.

### 3. Key Installer Constraints
* **Installation Mode:** Uses `currentUser` installation mode. It requires no Administrator/UAC elevation.
* **WebView2 Runtime:** Uses the `downloadBootstrapper` (silent) WebView2 install mode. Internet connectivity is assumed on the target PC if WebView2 is missing.
* **Unsigned Status:** Because this private MVP installer is unsigned, Windows SmartScreen may display a warning depending on the computer, download origin, and reputation.
* **Exclusions:** Code signing, MSI packages, automatic updater, and custom installer templates are excluded from this MVP phase.

## Desktop UX Behaviors

* **Native Folder Picker**: The folder picker works in directory-selection mode (folders only). Individual `.msg` and `.eml` files will not be shown within the selection window; select the containing directory itself.
* **Open Output Folder**: The "Open Output Folder" button launches Windows File Explorer directly into the newly generated atomic numbered run directory (`email-to-ai-YYYY-MM-DD-output-N`), not the parent folder.
* **Output Isolation**: A successful conversion adds exactly one new numbered child folder under the selected save location parent. No unexpected sibling staging folders (e.g. `input/`, `workspace/`) are ever created, and any pre-existing user folders with those names remain entirely untouched.

---

## File Map

| File | Purpose |
|---|---|
| `desktop/src-tauri/src/lib.rs` | Rust Tauri commands + bridge runner |
| `desktop/src-tauri/tauri.conf.json` | App metadata, window size, identifier |
| `desktop/src-tauri/capabilities/default.json` | Narrow Tauri permissions |
| `desktop/src/types.ts` | TypeScript protocol types (match Python bridge exactly) |
| `desktop/src/api.ts` | `invoke()` wrappers for Rust commands |
| `desktop/src/main.ts` | UI state machine + event handlers |
| `desktop/src/styles.css` | Desktop layout, system fonts, dark mode, `[hidden]` fix |
| `desktop/index.html` | HTML shell, semantic structure |
| `docs/DESKTOP_BRIDGE_PROTOCOL.md` | Bridge JSON protocol reference |
| `src/email_to_ai/desktop_bridge.py` | Python bridge (UTF-8 stdout, `--output-parent`) |
| `src/email_to_ai/application.py` | Framework-neutral API layer (allocator, safe conversion) |
| `tests/test_output_safety.py` | P0 data-safety regression tests |
| `installer/windows/build_installer.ps1` | Orchestrates the complete release installer build pipeline |
| `installer/windows/verify_installer.ps1` | Cryptographic/Authenticode verification of the built installer |
| `installer/windows/INSTALLER_TEST_CHECKLIST.md` | Manual installed-application QA checklist |


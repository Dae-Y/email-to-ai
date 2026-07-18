# Desktop Bridge Protocol — email-to-ai

This document defines the JSON protocol used between the Tauri desktop
frontend and the Python `desktop_bridge` module.

**Protocol version:** 1

---

## Output-Directory Safety Model

> **CRITICAL SAFETY INVARIANT**
>
> The user-selected save location is a **parent directory only**.
> The application must **NEVER** clear, delete, overwrite, or read
> existing files from the parent directory.

### How it works

1. The user selects a parent save location (e.g. `C:\Users\Alice\Downloads`).
2. The Tauri frontend passes that path as `output_parent_dir` to the Rust
   `convert_directory` command.
3. Rust passes `--output-parent <path>` to the Python bridge.
4. The bridge calls `run_conversion_to_new_directory()` in `application.py`.
5. That function calls `create_unique_run_directory()` which atomically
   creates a new numbered child directory:
   ```
   email-to-ai-YYYY-MM-DD-output-N
   ```
6. The pipeline is called with `clear_output=False` on this fresh child
   directory only.
7. The response includes both `output_parent_dir` (the parent the user
   selected) and `output_dir` (the actual newly created run directory).

### Naming convention

```
email-to-ai-YYYY-MM-DD-output-1
email-to-ai-YYYY-MM-DD-output-2
email-to-ai-YYYY-MM-DD-output-3
…
```

N starts at 1 and increments atomically (using `mkdir(exist_ok=False)`)
until an unused name is found. Concurrent calls receive distinct directories.

### What is guaranteed

| Guarantee | Mechanism |
|---|---|
| Parent directory never cleared | `--clear` flag does not exist in the bridge |
| Parent directory never read for cleanup | `run_conversion_to_new_directory()` never calls `clear_output_dir()` |
| Each run is isolated | Fresh child directory per run, `clear_output=False` |
| Pipeline never clears parent | `clear_output=False` always passed |
| No `shutil.rmtree` on user data | Only the newly created run dir is ever written |

---

## Encoding Contract (UTF-8 Stdout)

All bridge output is written as raw UTF-8 bytes via `sys.stdout.buffer`.

This bypasses the Python text-mode stdout layer, which uses whatever
encoding Windows assigned to the redirected pipe (CP949, CP932, CP1252, …).
The fix ensures correctness regardless of:

- Windows system locale
- Active console code page
- `PYTHONUTF8` / `PYTHONIOENCODING` settings
- `chcp` settings
- PowerShell profile

An example of what the old code would have crashed on:

```
UnicodeEncodeError: 'cp949' codec can't encode character '\u30fc'
```

The path `電子メール_アーカイブ` contains characters outside CP949's repertoire.
With the buffer fix, such paths serialise and round-trip correctly.

### Consumer requirements

**Tauri / Rust subprocess consumer:**
- Open the stdout pipe as a byte stream and decode it as UTF-8.
- Do **not** rely on the OS default encoding to decode the pipe.
- Do **not** rely on `PYTHONIOENCODING`, `PYTHONUTF8`, `chcp 65001`, or
  any PowerShell profile setting — these are not part of the contract.

**Test helpers:**
- Always pass `encoding="utf-8", errors="strict"` to `subprocess.run()`.
- Do not use `text=True` without an explicit `encoding=` argument.

### What the bridge does NOT depend on

| Setting | Status |
|---|---|
| `PYTHONUTF8=1` | Not required |
| `PYTHONIOENCODING=utf-8` | Not required |
| `chcp 65001` (Windows console) | Not required |
| Active code page (CP949, CP932, …) | Irrelevant — bypassed |
| PowerShell profile | Not required |

---

## stdout / stderr Rules

| Stream | Content |
|--------|---------|
| **stdout** | One UTF-8 JSON message per command, newline-terminated |
| **stderr** | Human-readable diagnostic logs; safe to discard in production |

- **stdout is reserved exclusively for protocol messages.**
  No log lines, progress text, or Python repr output may appear on stdout.
- **stderr is reserved for diagnostics.**
  Stack traces, `[bridge]` log lines, and Python warnings go to stderr.
- Stack traces are **never** included in the stdout JSON payload.

---

## Usage

### Preflight scan

Inspect an input directory before committing to a full conversion:

```bash
python -m email_to_ai.desktop_bridge preflight --input "/path/to/emails"
```

Windows example (passed from Tauri):

```bash
python -m email_to_ai.desktop_bridge preflight --input "C:\Users\Alice\Documents\Email Archive"
```

### Safe desktop conversion

Convert the archive, writing output to a NEW numbered child directory
under the parent save location:

```bash
python -m email_to_ai.desktop_bridge convert \
  --input "/path/to/emails" \
  --output-parent "/path/to/save/location"
```

This creates `email-to-ai-YYYY-MM-DD-output-N` inside `/path/to/save/location`
and runs the pipeline with `clear_output=False`.

**There is no `--clear` flag.  The parent is never modified.**

### Installed entry point (after `pip install`)

```bash
email-to-ai-bridge preflight --input "/path/to/emails"
email-to-ai-bridge convert --input "..." --output-parent "..."
```

---

## Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Command completed — check `ok` in the JSON payload |
| `1` | Command-level failure — a structured error JSON was emitted to stdout |
| `2` | Argument parsing failure — argparse writes to stderr; no stdout JSON |

> A `1` exit does **not** mean no JSON was emitted; the bridge attempts
> to emit a structured error response even when returning exit code 1.

---

## Success Response Shape

All responses are a single newline-terminated UTF-8 JSON object.

### Preflight

```json
{
  "protocol_version": 1,
  "event": "preflight_result",
  "ok": true,
  "data": {
    "input_dir": "/path/to/emails",
    "total_files": 1604,
    "supported_files": 1600,
    "msg_files": 1550,
    "eml_files": 50,
    "unsupported_files": 4,
    "total_supported_size": 123456789,
    "largest_supported_file_size": 9876543,
    "ignored_files": ["thumbs.db", "desktop.ini"],
    "ready": true
  }
}
```

`ready` is `true` when `supported_files >= 1`.

`ignored_files` is capped at 500 entries to avoid very large responses
on mixed archives.

### Conversion

```json
{
  "protocol_version": 1,
  "event": "conversion_result",
  "ok": true,
  "data": {
    "input_dir": "C:\\Users\\Alice\\Emails",
    "output_parent_dir": "C:\\Users\\Alice\\Downloads",
    "output_dir": "C:\\Users\\Alice\\Downloads\\email-to-ai-2026-07-17-output-1",
    "files_found": 1600,
    "emails_parsed": 1598,
    "attachments": 420,
    "ai_chunks": 15,
    "boilerplate_assets": 12,
    "warnings": 3,
    "errors": 2,
    "zip_path": "C:\\Users\\Alice\\Downloads\\email-to-ai-2026-07-17-output-1\\email-to-ai-output.zip",
    "error_report_path": "C:\\Users\\Alice\\Downloads\\email-to-ai-2026-07-17-output-1\\error_report.md",
    "success": true
  }
}
```

**Key fields:**

| Field | Description |
|---|---|
| `output_parent_dir` | The user-selected parent save location. Never modified or cleared. |
| `output_dir` | The actual newly created run directory. All output is inside here. |
| `zip_path` | Absolute path to the ZIP archive inside `output_dir`. `null` if not present. |
| `error_report_path` | Path to `error_report.md` inside `output_dir`. `null` if no errors. |
| `success` | `true` when pipeline completed without unhandled exception. Partial success (some emails failed) is still `true`. |

> **Important:** The consumer (frontend / Rust) must use `output_dir` to
> open the output folder, **not** `output_parent_dir`. Opening the parent
> would show the user an incorrect location.

---

## Error Response Shape

```json
{
  "protocol_version": 1,
  "event": "error",
  "ok": false,
  "error": {
    "type": "InputDirectoryNotFound",
    "message": "Input directory does not exist: /path/to/emails"
  }
}
```

### Known error types

| `error.type` | Cause |
|---|---|
| `InputDirectoryNotFound` | The `--input` path does not exist |
| `InputPathNotADirectory` | The `--input` path exists but is a file |
| `InvalidArgument` | An argument value was invalid |
| `<ExceptionClassName>` | Unhandled exception; message is generic |

Python stack traces are **never** included in the error JSON.

---

## Protocol Versioning

The `protocol_version` field is present in every response.

- Current version: **1**
- The Tauri layer should check this field and warn if it does not match.
- Version bumps are reserved for backward-incompatible schema changes.
- Additive fields (new keys in `data`) do not require a version bump.

---

## Removed / Deprecated (P0 Safety Change)

The following interface was **removed** in the P0 data-safety repair:

| Removed | Reason |
|---|---|
| `--output <path>` on `convert` | Accepted any existing directory; combined with `--clear` caused data loss |
| `--clear` flag on `convert` | Caused `shutil.rmtree` on user-selected directories |
| `clear: bool` Rust parameter | Exposed destructive clear to frontend |
| `clear=true` in TypeScript | Frontend was passing this on every conversion |

These were replaced by `--output-parent` + atomic child directory creation.

---

## Progress Events (JSON Lines)

Progress reporting is fully implemented and is enabled by passing the `--progress-jsonl` flag to the `convert` command.

During execution, progress updates are emitted as JSON Lines to stdout **before** the final `conversion_result` or `error` JSON object:

```json
{"protocol_version":1,"event":"conversion_progress","ok":true,"data":{"stage":"parsing","current":50,"total":1600,"filename":"email_50.msg","message":"Parsing email 50 of 1600"}}
{"protocol_version":1,"event":"conversion_result","ok":true,"data":{...}}
```

### Protocol Details
- **UTF-8 JSON Lines**: stdout is encoded as strict UTF-8 with exactly one JSON object per line.
- **Stage message**: The `message` field is designed for direct rendering in an accessible `aria-live` element on the frontend.
- **Counts**: The `current` and `total` fields are exact counts for the current stage.
- **Overall percentage estimation**: The frontend maps the stage and current/total progress values into a weighted overall percentage (0–100%), while keeping the displayed counts exact. No remaining time or ETA is claimed.
- **Indeterminate progress**: When total is temporarily unknown, the frontend shows an indeterminate progress bar.
- **Distinct events**: The final results (`conversion_result`) are separate and distinct from progress events.
- **No private info**: Private subject lines or body content are never emitted in progress events. Filename is only protocol metadata and is not displayed by default.
- **Forwarding on failure**: Progress current advances after every parse attempt, including failures, to ensure progress reaches 100%.

---

## Security and Local-First Assumptions

- The bridge does **not** make any network requests.
- The bridge does **not** open a browser or launch a UI window.
- All processing is local to the user's machine.
- No email content is sent to any external server or API.
- The bridge should be run with the same user permissions as the Tauri
  application — read access to the input directory, write access to the
  parent save location.

---

## Developer Notes

- The bridge can be tested in WSL with Linux paths; path handling is
  platform-neutral via `pathlib.Path`.
- On Windows, Tauri passes Windows paths; Python's `pathlib` handles them
  correctly on the Windows CPython interpreter.
- Do not add Tauri-specific, Node-specific, or Rust-specific imports to
  `desktop_bridge.py` or `application.py`.
- **Diagnostic tip:** if a Windows test fails with `UnicodeEncodeError`,
  do not use `chcp 65001` or `PYTHONUTF8=1` as a workaround. Verify that
  the subprocess stdout is decoded as explicit UTF-8 and that the bridge
  writes to `sys.stdout.buffer`.

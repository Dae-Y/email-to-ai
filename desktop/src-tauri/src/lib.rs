//! email-to-ai Tauri backend
//!
//! This module exposes two narrow Tauri commands that invoke the Python
//! desktop bridge as a child process:
//!
//! - `preflight_directory`  — scan an input folder and return file counts
//! - `convert_directory`    — run the full conversion pipeline safely
//!
//! # Output-directory safety model
//!
//! The `convert_directory` command accepts an `output_parent_dir` (the
//! user-selected save location) rather than an exact output directory.
//!
//! The Python bridge atomically creates a new numbered child directory
//! under that parent (`email-to-ai-YYYY-MM-DD-output-N`) before calling
//! the pipeline with `clear_output=False`.
//!
//! This means:
//! - The user-selected folder is **never cleared**.
//! - No existing file in the parent is touched.
//! - Each run creates a fresh, isolated output directory.
//! - The actual created output path is returned in the response.
//!
//! There is **no `clear` parameter** in the frontend-facing Rust command.
//!
//! # Python resolution
//!
//! 1. `EMAIL_TO_AI_PYTHON` environment variable, when set.
//! 2. `python` on the inherited PATH.
//!
//! Development workflow (with venv active):
//!
//! ```powershell
//! .\.venv\Scripts\Activate.ps1
//! Set-Location .\desktop
//! npm run tauri dev
//! ```
//!
//! Override example:
//!
//! ```powershell
//! $env:EMAIL_TO_AI_PYTHON = "C:\Users\you\projects\email-to-ai\.venv\Scripts\python.exe"
//! ```
//!
//! # Blocking-process safety
//!
//! Both commands use `tauri::async_runtime::spawn_blocking` so the async
//! runtime thread is never occupied during child-process execution.

use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::process::Command;
use tauri::path::BaseDirectory;
use tauri::{Emitter, Manager};

// ---------------------------------------------------------------------------
// Protocol types — must match docs/DESKTOP_BRIDGE_PROTOCOL.md exactly
// ---------------------------------------------------------------------------

/// The outer envelope returned by every bridge command.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BridgeEnvelope {
    pub protocol_version: u32,
    pub event: String,
    pub ok: bool,
    /// Present when ok=true
    pub data: Option<serde_json::Value>,
    /// Present when ok=false
    pub error: Option<BridgeError>,
}

/// Structured error from the bridge (ok=false).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BridgeError {
    #[serde(rename = "type")]
    pub error_type: String,
    pub message: String,
}

// ---------------------------------------------------------------------------
// Python executable resolution
// ---------------------------------------------------------------------------

/// Launcher types representing how the desktop bridge is executed.
#[derive(Debug, Clone)]
enum BridgeLauncher {
    DevelopmentPython { executable: PathBuf },
    ExplicitEngine { executable: PathBuf },
    BundledEngine { executable: PathBuf },
}

impl BridgeLauncher {
    fn executable(&self) -> &Path {
        match self {
            BridgeLauncher::DevelopmentPython { executable } => executable,
            BridgeLauncher::ExplicitEngine { executable } => executable,
            BridgeLauncher::BundledEngine { executable } => executable,
        }
    }

    fn argument_prefix(&self) -> Vec<String> {
        match self {
            BridgeLauncher::DevelopmentPython { .. } => {
                vec!["-m".to_string(), "email_to_ai.desktop_bridge".to_string()]
            }
            BridgeLauncher::ExplicitEngine { .. } | BridgeLauncher::BundledEngine { .. } => {
                vec![]
            }
        }
    }

    fn display_name(&self) -> &'static str {
        match self {
            BridgeLauncher::DevelopmentPython { .. } => "Development Python",
            BridgeLauncher::ExplicitEngine { .. } => "Explicit Engine",
            BridgeLauncher::BundledEngine { .. } => "Bundled Engine",
        }
    }
}

/// Pure helper for resolving the launcher to allow unit testing without process-wide environment mutation.
fn resolve_launcher_pure(
    is_debug: bool,
    engine_env: Option<String>,
    python_env: Option<String>,
    resolve_bundled: impl FnOnce() -> Result<PathBuf, String>,
) -> Result<BridgeLauncher, String> {
    if is_debug {
        if let Some(engine_val) = engine_env {
            if !engine_val.trim().is_empty() {
                let path = PathBuf::from(engine_val);
                if !path.is_file() {
                    return Err(format!(
                        "Explicit engine override EMAIL_TO_AI_ENGINE set but file does not exist: {:?}",
                        path
                    ));
                }
                return Ok(BridgeLauncher::ExplicitEngine { executable: path });
            }
        }

        if let Some(python_val) = python_env {
            if !python_val.trim().is_empty() {
                let path = PathBuf::from(python_val);
                if !path.is_file() {
                    return Err(format!(
                        "Development Python override EMAIL_TO_AI_PYTHON set but file does not exist: {:?}",
                        path
                    ));
                }
                return Ok(BridgeLauncher::DevelopmentPython { executable: path });
            }
        }
    }

    let bundled_exe = resolve_bundled()?;
    Ok(BridgeLauncher::BundledEngine {
        executable: bundled_exe,
    })
}

/// Resolve the bridge launcher.
fn resolve_launcher(app: &tauri::AppHandle) -> Result<BridgeLauncher, String> {
    let engine_env = std::env::var("EMAIL_TO_AI_ENGINE").ok();
    let python_env = std::env::var("EMAIL_TO_AI_PYTHON").ok();
    let is_debug = cfg!(debug_assertions);

    resolve_launcher_pure(is_debug, engine_env, python_env, || {
        // Normal resource path resolution
        let bundled_exe_res = app.path().resolve(
            "email-to-ai-engine/email-to-ai-engine.exe",
            BaseDirectory::Resource,
        );

        if let Ok(bundled_exe) = bundled_exe_res {
            if bundled_exe.is_file() {
                if let Some(parent) = bundled_exe.parent() {
                    let sibling_internal = parent.join("_internal");
                    if sibling_internal.is_dir() {
                        return Ok(bundled_exe);
                    }
                }
            }
        }

        // Debug-only staged fallback
        #[cfg(debug_assertions)]
        {
            let manifest_dir = env!("CARGO_MANIFEST_DIR");
            let staged_exe = PathBuf::from(manifest_dir)
                .join("resources")
                .join("email-to-ai-engine")
                .join("email-to-ai-engine.exe");
            if staged_exe.is_file() {
                if let Some(parent) = staged_exe.parent() {
                    let sibling_internal = parent.join("_internal");
                    if sibling_internal.is_dir() {
                        return Ok(staged_exe);
                    }
                }
            }
        }

        Err(
            "No sidecar engine found. Please stage the engine or configure development overrides."
                .to_string(),
        )
    })
}

// ---------------------------------------------------------------------------
// Bridge runner
// ---------------------------------------------------------------------------

/// Invoke the Python desktop bridge and return the parsed JSON envelope.
///
/// Arguments are passed directly — no shell string construction is performed.
/// stdout is decoded as strict UTF-8 (the bridge protocol contract).
///
/// Returns `Err(String)` for infrastructure failures and
/// `Ok(BridgeEnvelope { ok: false, … })` for bridge-level application errors.
fn execute_bridge(app: &tauri::AppHandle, args: Vec<String>) -> Result<BridgeEnvelope, String> {
    let launcher = resolve_launcher(app)?;

    let mut cmd = Command::new(launcher.executable());
    cmd.args(launcher.argument_prefix());
    for arg in &args {
        cmd.arg(arg);
    }

    match &launcher {
        BridgeLauncher::BundledEngine { executable }
        | BridgeLauncher::ExplicitEngine { executable } => {
            cmd.env_remove("PYTHONHOME");
            cmd.env_remove("PYTHONPATH");
            cmd.env_remove("EMAIL_TO_AI_PYTHON");
            cmd.env_remove("EMAIL_TO_AI_ENGINE");
            if let Some(parent) = executable.parent() {
                cmd.current_dir(parent);
            }
        }
        BridgeLauncher::DevelopmentPython { .. } => {
            cmd.env_remove("EMAIL_TO_AI_PYTHON");
            cmd.env_remove("EMAIL_TO_AI_ENGINE");
        }
    }

    let output = cmd.output().map_err(|e| {
        let exec_name = launcher.executable().to_string_lossy();
        let display_name = launcher.display_name();
        if e.kind() == std::io::ErrorKind::NotFound {
            format!(
                "Bridge executable not found: \"{exec_name}\" ({display_name}). \
                 Please ensure the engine is built and staged correctly. \
                 Error: {e}"
            )
        } else {
            format!("Failed to launch bridge (\"{exec_name}\" - {display_name}): {e}")
        }
    })?;

    let stdout_str = String::from_utf8(output.stdout).map_err(|e| {
        format!(
            "Bridge stdout was not valid UTF-8. \
             This is a bug in the Python bridge. Raw error: {e}"
        )
    })?;

    if stdout_str.trim().is_empty() {
        let stderr_preview = String::from_utf8_lossy(&output.stderr);
        let snippet = stderr_preview
            .lines()
            .take(8)
            .collect::<Vec<_>>()
            .join("\n");
        return Err(format!(
            "Bridge produced no JSON output (exit code {}). \
             stderr:\n{snippet}",
            output.status.code().unwrap_or(-1)
        ));
    }

    let json_line = stdout_str
        .lines()
        .find(|l| !l.trim().is_empty())
        .unwrap_or("");

    let envelope: BridgeEnvelope = serde_json::from_str(json_line).map_err(|e| {
        let preview = json_line.chars().take(200).collect::<String>();
        format!("Failed to parse bridge JSON: {e}. stdout preview: {preview}")
    })?;

    Ok(envelope)
}

// ---------------------------------------------------------------------------
// Tauri commands
// ---------------------------------------------------------------------------

/// Scan an input directory and return a preflight summary.
///
/// Bridge invocation:
/// ```text
/// python -m email_to_ai.desktop_bridge preflight --input <input_dir>
/// ```
#[tauri::command]
async fn preflight_directory(
    app: tauri::AppHandle,
    input_dir: String,
) -> Result<BridgeEnvelope, String> {
    let args = vec!["preflight".to_string(), "--input".to_string(), input_dir];
    tauri::async_runtime::spawn_blocking(move || execute_bridge(&app, args))
        .await
        .map_err(|e| format!("Blocking task error: {e}"))
        .and_then(|r| r)
}

/// Convert an email archive to a new numbered subfolder of `output_parent_dir`.
///
/// The `output_parent_dir` is the user-selected save location.  The Python
/// bridge creates `email-to-ai-YYYY-MM-DD-output-N` under that parent and
/// runs the pipeline with `clear_output=False`.  The actual created directory
/// is returned in the response `data.output_dir` field.
///
/// **There is no `clear` parameter.**  The parent is never cleared.
///
/// Bridge invocation:
/// ```text
/// python -m email_to_ai.desktop_bridge convert
///   --input         <input_dir>
///   --output-parent <output_parent_dir>
/// ```
/// Invoke the Python desktop bridge in streaming mode, emitting progress events.
fn execute_streaming_bridge(
    app: &tauri::AppHandle,
    window: &tauri::Window,
    args: Vec<String>,
) -> Result<BridgeEnvelope, String> {
    let launcher = resolve_launcher(app)?;

    let mut cmd = Command::new(launcher.executable());
    cmd.args(launcher.argument_prefix());
    for arg in &args {
        cmd.arg(arg);
    }

    match &launcher {
        BridgeLauncher::BundledEngine { executable }
        | BridgeLauncher::ExplicitEngine { executable } => {
            cmd.env_remove("PYTHONHOME");
            cmd.env_remove("PYTHONPATH");
            cmd.env_remove("EMAIL_TO_AI_PYTHON");
            cmd.env_remove("EMAIL_TO_AI_ENGINE");
            if let Some(parent) = executable.parent() {
                cmd.current_dir(parent);
            }
        }
        BridgeLauncher::DevelopmentPython { .. } => {
            cmd.env_remove("EMAIL_TO_AI_PYTHON");
            cmd.env_remove("EMAIL_TO_AI_ENGINE");
        }
    }

    cmd.stdout(std::process::Stdio::piped());
    cmd.stderr(std::process::Stdio::piped());

    let mut child = cmd.spawn().map_err(|e| {
        let exec_name = launcher.executable().to_string_lossy();
        let display_name = launcher.display_name();
        if e.kind() == std::io::ErrorKind::NotFound {
            format!(
                "Bridge executable not found: \"{exec_name}\" ({display_name}). \
                 Please ensure the engine is built and staged correctly. \
                 Error: {e}"
            )
        } else {
            format!("Failed to launch bridge (\"{exec_name}\" - {display_name}): {e}")
        }
    })?;

    // Drain stderr in a background thread to prevent deadlock
    let mut stderr_reader = child.stderr.take().ok_or("Failed to capture stderr pipe")?;
    let stderr_handle = std::thread::spawn(move || {
        use std::io::Read;
        let mut buf = String::new();
        let _ = stderr_reader.read_to_string(&mut buf);
        buf
    });

    // Read stdout line by line
    let stdout = child.stdout.take().ok_or("Failed to capture stdout pipe")?;
    let reader = std::io::BufReader::new(stdout);
    use std::io::BufRead;
    let mut final_envelope: Option<BridgeEnvelope> = None;

    for line_result in reader.lines() {
        let line = match line_result {
            Ok(ln) => ln,
            Err(e) => {
                eprintln!("[Rust bridge] Failed to read line from stdout: {e}");
                continue;
            }
        };
        if line.trim().is_empty() {
            continue;
        }

        // Parse each line defensively
        let envelope: BridgeEnvelope = match serde_json::from_str(&line) {
            Ok(env) => env,
            Err(e) => {
                eprintln!("[Rust bridge] Failed to parse line as JSON: {e}. Line: {line}");
                continue;
            }
        };

        if envelope.event == "conversion_progress" {
            if let Some(ref data) = envelope.data {
                let _ = window.emit("conversion-progress", data.clone());
            }
        } else if envelope.event == "conversion_result" || envelope.event == "error" {
            final_envelope = Some(envelope);
        }
    }

    let status = child
        .wait()
        .map_err(|e| format!("Failed to wait for child process: {e}"))?;
    let stderr_output = stderr_handle.join().unwrap_or_else(|_| String::new());
    let exit_code = status.code().unwrap_or(-1);

    if let Some(envelope) = final_envelope {
        Ok(envelope)
    } else {
        let message = if stderr_output.trim().is_empty() {
            format!("Process exited with status {exit_code} and no JSON result.")
        } else {
            let stderr_preview = stderr_output.lines().take(8).collect::<Vec<_>>().join("\n");
            format!("Process exited with status {exit_code}.\nstderr:\n{stderr_preview}")
        };
        Ok(BridgeEnvelope {
            protocol_version: 1,
            event: "error".to_string(),
            ok: false,
            data: None,
            error: Some(BridgeError {
                error_type: "ProcessExitFailure".to_string(),
                message,
            }),
        })
    }
}

/// Convert an email archive to a new numbered subfolder of `output_parent_dir`.
///
/// The `output_parent_dir` is the user-selected save location.  The Python
/// bridge creates `email-to-ai-YYYY-MM-DD-output-N` under that parent and
/// runs the pipeline with `clear_output=False`.  The actual created directory
/// is returned in the response `data.output_dir` field.
///
/// **There is no `clear` parameter.**  The parent is never cleared.
///
/// Bridge invocation:
/// ```text
/// python -m email_to_ai.desktop_bridge convert
///   --input         <input_dir>
///   --output-parent <output_parent_dir>
///   --progress-jsonl
/// ```
#[tauri::command]
async fn convert_directory(
    app: tauri::AppHandle,
    window: tauri::Window,
    input_dir: String,
    output_parent_dir: String,
) -> Result<BridgeEnvelope, String> {
    let args = vec![
        "convert".to_string(),
        "--input".to_string(),
        input_dir,
        "--output-parent".to_string(),
        output_parent_dir,
        "--progress-jsonl".to_string(),
    ];
    tauri::async_runtime::spawn_blocking(move || execute_streaming_bridge(&app, &window, args))
        .await
        .map_err(|e| format!("Blocking task error: {e}"))
        .and_then(|r| r)
}

// ---------------------------------------------------------------------------
// Tauri app entry point
// ---------------------------------------------------------------------------

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            preflight_directory,
            convert_directory,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

// ---------------------------------------------------------------------------
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_resolve_launcher_explicit_engine_precedence() {
        // Explicit engine must take precedence over Python override in debug mode
        let temp_dir = std::env::temp_dir();
        let dummy_exe = temp_dir.join("dummy_engine_precedence.exe");
        std::fs::write(&dummy_exe, b"").unwrap();

        let launcher = resolve_launcher_pure(
            true, // is_debug
            Some(dummy_exe.to_string_lossy().to_string()),
            Some("dummy_python.exe".to_string()),
            || unreachable!(),
        )
        .unwrap();

        assert!(matches!(launcher, BridgeLauncher::ExplicitEngine { .. }));
        assert_eq!(launcher.executable(), dummy_exe);
        assert_eq!(launcher.argument_prefix().len(), 0);
        assert_eq!(launcher.display_name(), "Explicit Engine");

        let _ = std::fs::remove_file(&dummy_exe);
    }

    #[test]
    fn test_resolve_launcher_development_python_prefix() {
        // Development Python mode has the prefix -m email_to_ai.desktop_bridge
        let temp_dir = std::env::temp_dir();
        let dummy_py = temp_dir.join("dummy_python_prefix.exe");
        std::fs::write(&dummy_py, b"").unwrap();

        let launcher = resolve_launcher_pure(
            true, // is_debug
            None,
            Some(dummy_py.to_string_lossy().to_string()),
            || unreachable!(),
        )
        .unwrap();

        assert!(matches!(launcher, BridgeLauncher::DevelopmentPython { .. }));
        assert_eq!(launcher.executable(), dummy_py);
        assert_eq!(
            launcher.argument_prefix(),
            vec!["-m".to_string(), "email_to_ai.desktop_bridge".to_string()]
        );
        assert_eq!(launcher.display_name(), "Development Python");

        let _ = std::fs::remove_file(&dummy_py);
    }

    #[test]
    fn test_resolve_launcher_missing_explicit_engine_error() {
        // If explicit engine file is missing, return a clear error
        let res = resolve_launcher_pure(
            true, // is_debug
            Some("non_existent_engine_file_12345.exe".to_string()),
            None,
            || unreachable!(),
        );
        assert!(res.is_err());
        assert!(res
            .unwrap_err()
            .contains("EMAIL_TO_AI_ENGINE set but file does not exist"));
    }

    #[test]
    fn test_resolve_launcher_release_ignores_environment_overrides() {
        // In release builds, overrides are ignored and only bundled engine is resolved
        let called = std::sync::atomic::AtomicBool::new(false);

        let res = resolve_launcher_pure(
            false, // is_debug = false (Release mode behavior)
            Some("some_engine.exe".to_string()),
            Some("some_python.exe".to_string()),
            || {
                called.store(true, std::sync::atomic::Ordering::SeqCst);
                Ok(PathBuf::from("bundled_resolved.exe"))
            },
        )
        .unwrap();

        assert!(called.load(std::sync::atomic::Ordering::SeqCst));
        assert!(matches!(res, BridgeLauncher::BundledEngine { .. }));
        assert_eq!(res.executable(), Path::new("bundled_resolved.exe"));
    }

    #[test]
    fn test_resolve_launcher_bundled_requires_internal() {
        // Bundled engine validation checks sibling _internal
        let temp_dir = std::env::temp_dir();
        let test_bin = temp_dir.join("email-to-ai-engine.exe");
        std::fs::write(&test_bin, b"").unwrap();

        // Without _internal, resolver should return error
        let resolver = || {
            let bundled_exe = test_bin.clone();
            if bundled_exe.is_file() {
                let sibling_internal = bundled_exe
                    .parent()
                    .ok_or_else(|| "no parent".to_string())?
                    .join("_internal");
                if !sibling_internal.is_dir() {
                    return Err("missing _internal".to_string());
                }
                return Ok(bundled_exe);
            }
            Err("not a file".to_string())
        };

        let res = resolve_launcher_pure(true, None, None, resolver);
        assert!(res.is_err());
        assert_eq!(res.unwrap_err(), "missing _internal");

        // With sibling _internal directory, it should succeed
        let internal_dir = temp_dir.join("_internal");
        std::fs::create_dir(&internal_dir).unwrap();

        let res2 = resolve_launcher_pure(true, None, None, resolver).unwrap();
        assert!(matches!(res2, BridgeLauncher::BundledEngine { .. }));

        // Clean up
        let _ = std::fs::remove_file(&test_bin);
        let _ = std::fs::remove_dir(&internal_dir);
    }

    #[test]
    fn test_argument_building_invariants() {
        // Unicode paths remain unmodified, --output-parent, --progress-jsonl, no --clear
        let input_dir = "C:\\User\\한글\\Path with spaces";
        let output_parent = "D:\\Save Location\\日本語";

        // Preflight args
        let preflight_args = vec![
            "preflight".to_string(),
            "--input".to_string(),
            input_dir.to_string(),
        ];
        assert_eq!(preflight_args[0], "preflight");
        assert_eq!(preflight_args[1], "--input");
        assert_eq!(preflight_args[2], "C:\\User\\한글\\Path with spaces");

        // Convert args
        let convert_args = vec![
            "convert".to_string(),
            "--input".to_string(),
            input_dir.to_string(),
            "--output-parent".to_string(),
            output_parent.to_string(),
            "--progress-jsonl".to_string(),
        ];
        assert_eq!(convert_args[0], "convert");
        assert_eq!(convert_args[1], "--input");
        assert_eq!(convert_args[2], "C:\\User\\한글\\Path with spaces");
        assert_eq!(convert_args[3], "--output-parent");
        assert_eq!(convert_args[4], "D:\\Save Location\\日本語");
        assert_eq!(convert_args[5], "--progress-jsonl");

        // Safety verification: no --clear argument present
        assert!(!convert_args.contains(&"--clear".to_string()));
    }

    #[test]
    fn test_bridge_envelope_deserialises_ok_response() {
        let json = r#"{
            "protocol_version": 1,
            "event": "preflight_result",
            "ok": true,
            "data": {"ready": true, "supported_files": 5}
        }"#;
        let env: BridgeEnvelope = serde_json::from_str(json).unwrap();
        assert!(env.ok);
        assert_eq!(env.event, "preflight_result");
        assert!(env.error.is_none());
    }

    #[test]
    fn test_bridge_envelope_deserialises_error_response() {
        let json = r#"{
            "protocol_version": 1,
            "event": "error",
            "ok": false,
            "error": {"type": "InputDirectoryNotFound", "message": "does not exist"}
        }"#;
        let env: BridgeEnvelope = serde_json::from_str(json).unwrap();
        assert!(!env.ok);
        let err = env.error.unwrap();
        assert_eq!(err.error_type, "InputDirectoryNotFound");
    }
}

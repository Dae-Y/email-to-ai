/**
 * Protocol types for the email-to-ai desktop bridge.
 *
 * These must match the Python bridge protocol exactly as documented in
 * docs/DESKTOP_BRIDGE_PROTOCOL.md (protocol_version 1).
 *
 * Do not invent or rename fields — the Rust layer deserialises the same
 * JSON that these types describe.
 */

// ---------------------------------------------------------------------------
// Bridge envelope — outer wrapper for every bridge response
// ---------------------------------------------------------------------------

export interface BridgeError {
  type: string;
  message: string;
}

export interface BridgeEnvelope {
  protocol_version: number;
  event: string;
  ok: boolean;
  /** Present when ok === true */
  data?: PreflightData | ConversionData | Record<string, unknown>;
  /** Present when ok === false */
  error?: BridgeError;
}

// ---------------------------------------------------------------------------
// Preflight result — event: "preflight_result"
// ---------------------------------------------------------------------------

export interface PreflightData {
  input_dir: string;
  total_files: number;
  supported_files: number;
  msg_files: number;
  eml_files: number;
  unsupported_files: number;
  total_supported_size: number;
  largest_supported_file_size: number;
  ignored_files: string[];
  ready: boolean;
}

// ---------------------------------------------------------------------------
// Conversion result — event: "conversion_result"
//
// output_parent_dir  the user-selected save location (parent)
// output_dir         the actual newly created numbered run directory
//
// Open Output Folder must use output_dir, not output_parent_dir.
// ---------------------------------------------------------------------------

export interface ConversionData {
  input_dir: string;
  /** The user-selected parent save location. Never cleared or modified. */
  output_parent_dir: string;
  /** The actual created run directory (email-to-ai-YYYY-MM-DD-output-N). */
  output_dir: string;
  files_found: number;
  emails_parsed: number;
  attachments: number;
  ai_chunks: number;
  boilerplate_assets: number;
  warnings: number;
  errors: number;
  zip_path: string | null;
  error_report_path: string | null;
  success: boolean;
}

// ---------------------------------------------------------------------------
// Conversion progress types
// ---------------------------------------------------------------------------

export type ConversionStage =
  | "discovering"
  | "parsing"
  | "exporting"
  | "packaging"
  | "complete";

export interface ConversionProgress {
  stage: ConversionStage;
  current: number | null;
  total: number | null;
  message: string;
}

// ---------------------------------------------------------------------------
// UI state machine
// ---------------------------------------------------------------------------

export type AppState =
  | "idle"          // no input folder selected
  | "scanning"      // preflight running
  | "ready"         // preflight done, awaiting Convert
  | "converting"    // conversion running
  | "success"       // conversion complete
  | "error";        // bridge or infrastructure error

export interface AppModel {
  state: AppState;
  inputDir: string | null;
  /** The user-selected parent save location */
  saveLocation: string | null;
  preflight: PreflightData | null;
  conversion: ConversionData | null;
  errorMessage: string | null;
  /** Monotonically increasing token used to discard stale preflight responses */
  preflightToken: number;
  progress: ConversionProgress | null;
}

/**
 * Tauri command wrappers for the email-to-ai desktop bridge.
 *
 * Safety: no `clear` parameter is exposed.  The Rust command constructs
 * `--output-parent` internally.  The Python bridge creates a unique
 * numbered child directory and calls the pipeline with clear=False.
 */

import { invoke } from "@tauri-apps/api/core";
import type { BridgeEnvelope } from "./types";

/**
 * Run a preflight scan on the given input directory.
 *
 * Rust: `preflight_directory(input_dir: String)`
 * Bridge: `python -m email_to_ai.desktop_bridge preflight --input <path>`
 */
export async function preflightDirectory(
  inputDir: string
): Promise<BridgeEnvelope> {
  return invoke<BridgeEnvelope>("preflight_directory", { inputDir });
}

/**
 * Convert an email archive.  The save location is a PARENT directory.
 * A new numbered subdirectory is created by Python before conversion.
 *
 * Rust: `convert_directory(input_dir, output_parent_dir)`
 * Bridge: `python -m email_to_ai.desktop_bridge convert --input … --output-parent …`
 *
 * No `clear` parameter exists.  The parent is never modified.
 */
export async function convertDirectory(
  inputDir: string,
  outputParentDir: string
): Promise<BridgeEnvelope> {
  return invoke<BridgeEnvelope>("convert_directory", {
    inputDir,
    outputParentDir,
  });
}

/**
 * email-to-ai desktop — main UI controller
 *
 * State machine:
 *   idle → scanning → ready → converting → success | error
 *
 * Spinner visibility rules (enforced by render() as single authority):
 *   scanning indicator: ONLY visible when state === "scanning"
 *   converting indicator: ONLY visible when state === "converting"
 *   neither indicator visible in: idle, ready, success, error
 *
 * Output-directory safety:
 *   model.saveLocation  = the user-selected PARENT directory (never cleared)
 *   conversion.output_dir = the actual new numbered run directory
 *   Open Output Folder opens conversion.output_dir, not saveLocation
 *
 * Stale-preflight prevention:
 *   Each chooseInputFolder() call increments model.preflightToken.
 *   The preflight completion handler checks that its token still matches
 *   the current model token before updating state.
 */

import { open } from "@tauri-apps/plugin-dialog";
import { openPath, openUrl } from "@tauri-apps/plugin-opener";
import { listen } from "@tauri-apps/api/event";
import { preflightDirectory, convertDirectory } from "./api";
import type {
  AppModel,
  PreflightData,
  ConversionData,
  ConversionProgress,
} from "./types";

// ---------------------------------------------------------------------------
// Byte formatter (no external dependency)
// ---------------------------------------------------------------------------

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 Bytes";
  const units = ["Bytes", "KB", "MB", "GB", "TB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  const value = bytes / Math.pow(1024, i);
  return i === 0 ? `${bytes} Bytes` : `${value.toFixed(1)} ${units[i]}`;
}

// ---------------------------------------------------------------------------
// App model
// ---------------------------------------------------------------------------

const model: AppModel = {
  state: "idle",
  inputDir: null,
  saveLocation: null,   // the user-selected parent directory
  preflight: null,
  conversion: null,
  errorMessage: null,
  preflightToken: 0,
  progress: null,
};

// Module-level variable to store the unlisten function
let unlistenProgress: (() => void) | null = null;

// ---------------------------------------------------------------------------
// DOM references
// ---------------------------------------------------------------------------

const btnChooseInput = document.getElementById("btn-choose-input") as HTMLButtonElement;
const inputDirDisplay = document.getElementById("input-dir-display")!;

const preflightPanel = document.getElementById("preflight-panel")!;
const preflightScanning = document.getElementById("preflight-scanning")!;
const preflightResults = document.getElementById("preflight-results")!;
const preflightNoFiles = document.getElementById("preflight-no-files")!;
const statSupported = document.getElementById("stat-supported")!;
const statMsg = document.getElementById("stat-msg")!;
const statEml = document.getElementById("stat-eml")!;
const statUnsupported = document.getElementById("stat-unsupported")!;
const statSize = document.getElementById("stat-size")!;
const ignoredSection = document.getElementById("ignored-section")!;
const ignoredList = document.getElementById("ignored-list")!;

const btnChooseOutput = document.getElementById("btn-choose-output") as HTMLButtonElement;
const saveLocationDisplay = document.getElementById("save-location-display")!;
const saveLocationNote = document.getElementById("save-location-note")!;

const btnConvert = document.getElementById("btn-convert") as HTMLButtonElement;
const convertStatus = document.getElementById("convert-status")!;

const resultPanel = document.getElementById("result-panel")!;
const resultSuccess = document.getElementById("result-success")!;
const resultError = document.getElementById("result-error")!;
const errorMessage = document.getElementById("error-message")!;
const resEmailsParsed = document.getElementById("res-emails-parsed")!;
const resAttachments = document.getElementById("res-attachments")!;
const resAiChunks = document.getElementById("res-ai-chunks")!;
const resBoilerplate = document.getElementById("res-boilerplate")!;
const resWarningsErrors = document.getElementById("res-warnings-errors")!;
const resOutputDir = document.getElementById("res-output-dir")!;
const resZipPath = document.getElementById("res-zip-path")!;
const resErrorReport = document.getElementById("res-error-report")!;
const btnOpenOutput = document.getElementById("btn-open-output") as HTMLButtonElement;
const btnConvertAnother = document.getElementById("btn-convert-another") as HTMLButtonElement;
const resOpenerError = document.getElementById("res-opener-error")!;

// Footer & Modal selectors
const btnAbout = document.getElementById("btn-about") as HTMLButtonElement;
const btnGithub = document.getElementById("btn-github") as HTMLButtonElement;
const btnSupport = document.getElementById("btn-support") as HTMLButtonElement;
const supportPanel = document.getElementById("support-panel")!;
const btnSupportLink = document.getElementById("btn-support-link") as HTMLButtonElement;
const footerError = document.getElementById("footer-error")!;
const aboutModal = document.getElementById("about-modal")!;
const btnCloseModal = document.getElementById("btn-close-modal") as HTMLButtonElement;
const btnLicenceTerms = document.getElementById("btn-licence-terms") as HTMLButtonElement;
const appShell = document.querySelector(".app-shell")!;

// Progress DOM references
const progressBar = document.getElementById("conversion-progress-bar") as HTMLProgressElement;
const progressPercent = document.getElementById("progress-percent")!;
const progressMessage = document.getElementById("progress-message")!;
const progressSubtext = document.getElementById("progress-subtext")!;

// ---------------------------------------------------------------------------
// Render — single authoritative state-to-DOM function
// ---------------------------------------------------------------------------

function render(): void {
  const { state, inputDir, saveLocation, preflight, conversion } = model;

  // --- Input dir ---
  inputDirDisplay.textContent = inputDir ?? "No folder selected";
  inputDirDisplay.classList.toggle("path-set", !!inputDir);

  // --- Preflight panel ---
  const showPreflight =
    state === "scanning" || state === "ready" ||
    state === "converting" || state === "success" || state === "error";
  preflightPanel.hidden = !showPreflight;

  if (showPreflight) {
    // Scanning indicator: ONLY when state === "scanning"
    preflightScanning.hidden = state !== "scanning";
    preflightResults.hidden = !preflight || state === "scanning";
    preflightNoFiles.hidden = !preflight || preflight.supported_files > 0;

    if (preflight) {
      statSupported.textContent = String(preflight.supported_files);
      statMsg.textContent = String(preflight.msg_files);
      statEml.textContent = String(preflight.eml_files);
      statUnsupported.textContent = String(preflight.unsupported_files);
      statSize.textContent = formatBytes(preflight.total_supported_size);

      if (preflight.ignored_files.length > 0) {
        ignoredSection.hidden = false;
        ignoredList.innerHTML = "";
        const toShow = preflight.ignored_files.slice(0, 50);
        toShow.forEach((name) => {
          const li = document.createElement("li");
          li.textContent = name;
          ignoredList.appendChild(li);
        });
        if (preflight.ignored_files.length > 50) {
          const li = document.createElement("li");
          li.textContent = `… and ${preflight.ignored_files.length - 50} more`;
          li.className = "ignored-more";
          ignoredList.appendChild(li);
        }
      } else {
        ignoredSection.hidden = true;
      }
    }
  }

  // --- Save location (parent directory) ---
  saveLocationDisplay.textContent = saveLocation ?? "No location selected";
  saveLocationDisplay.classList.toggle("path-set", !!saveLocation);
  saveLocationNote.hidden = !saveLocation;

  // --- Convert button ---
  const canConvert = !!preflight?.ready && !!saveLocation && state === "ready";
  btnConvert.disabled = !canConvert;

  // Converting indicator: ONLY when state === "converting"
  convertStatus.hidden = state !== "converting";

  if (state === "converting") {
    if (model.progress) {
      const { stage, current, total, message } = model.progress;
      let percent = 0;
      let isIndeterminate = false;

      if (stage === "discovering") {
        percent = 2;
      } else if (stage === "parsing") {
        if (total === null || total === 0) {
          percent = 5;
          isIndeterminate = true;
        } else {
          percent = Math.round(5 + ((current ?? 0) / total) * 85);
        }
      } else if (stage === "exporting") {
        percent = 94;
      } else if (stage === "packaging") {
        percent = 98;
      } else if (stage === "complete") {
        percent = 100;
      }

      percent = Math.max(0, Math.min(100, percent));

      if (isIndeterminate) {
        progressBar.removeAttribute("value");
        progressBar.removeAttribute("aria-valuenow");
        progressPercent.textContent = "";
      } else {
        progressBar.setAttribute("value", String(percent));
        progressBar.setAttribute("aria-valuenow", String(percent));
        progressPercent.textContent = `${percent}%`;
      }

      progressMessage.textContent = message ?? "";

      if (stage === "parsing" && total !== null && total > 0) {
        progressSubtext.textContent = `${(current ?? 0).toLocaleString()} / ${total.toLocaleString()} emails processed`;
        progressSubtext.hidden = false;
      } else {
        progressSubtext.hidden = true;
        progressSubtext.textContent = "";
      }
    } else {
      progressBar.removeAttribute("value");
      progressBar.removeAttribute("aria-valuenow");
      progressPercent.textContent = "";
      progressMessage.textContent = "Starting conversion…";
      progressSubtext.hidden = true;
      progressSubtext.textContent = "";
    }
  }

  // --- Result panel ---
  const showResult = state === "success" || state === "error";
  resultPanel.hidden = !showResult;

  if (showResult) {
    resultSuccess.hidden = state !== "success";
    resultError.hidden = state !== "error";

    if (state === "error") {
      errorMessage.textContent =
        model.errorMessage ?? "An unknown error occurred.";
    }

    if (state === "success" && conversion) {
      renderConversionResult(conversion);
    }
  }

  // Disable folder pickers while busy
  const busy = state === "scanning" || state === "converting";
  btnChooseInput.disabled = busy;
  btnChooseOutput.disabled = busy;
}

function renderConversionResult(data: ConversionData): void {
  resOpenerError.hidden = true;
  resOpenerError.textContent = "";

  resEmailsParsed.textContent = `${data.emails_parsed} / ${data.files_found}`;
  const cardEmailsParsed = document.getElementById("card-emails-parsed");
  if (cardEmailsParsed) {
    cardEmailsParsed.setAttribute("title", `${data.emails_parsed} parsed out of ${data.files_found} discovered email files`);
  }

  resAttachments.textContent = String(data.attachments);
  resAiChunks.textContent = String(data.ai_chunks);
  resBoilerplate.textContent = String(data.boilerplate_assets);

  resWarningsErrors.textContent = `${data.warnings} / ${data.errors}`;
  const cardWarningsErrors = document.getElementById("card-warnings-errors");
  if (cardWarningsErrors) {
    cardWarningsErrors.setAttribute("title", `${data.warnings} warnings / ${data.errors} errors`);
  }

  // Show the ACTUAL run directory (not the parent save location)
  resOutputDir.textContent = `Created: ${data.output_dir}`;
  resOutputDir.hidden = false;

  if (data.zip_path) {
    resZipPath.hidden = false;
    resZipPath.textContent = `ZIP: ${data.zip_path}`;
  } else {
    resZipPath.hidden = true;
  }

  if (data.errors > 0 && data.error_report_path) {
    resErrorReport.hidden = false;
    resErrorReport.textContent = `See error_report.md: ${data.error_report_path}`;
  } else {
    resErrorReport.hidden = true;
  }

  // Open Output Folder opens the RUN directory, not the parent
  btnOpenOutput.disabled = !data.output_dir;
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------

async function chooseInputFolder(): Promise<void> {
  const selected = await open({
    directory: true,
    multiple: false,
    title: "Choose Email Folder",
  });
  if (!selected) return; // cancelled

  const path = typeof selected === "string" ? selected : (selected as string[])[0];
  if (!path) return;

  // Increment token BEFORE the async preflight call so stale completions
  // can be detected and discarded.
  model.preflightToken += 1;
  const myToken = model.preflightToken;

  model.inputDir = path;
  model.preflight = null;
  model.conversion = null;
  model.errorMessage = null;
  model.progress = null;
  // Force "scanning" state immediately — this hides old results and shows spinner
  model.state = "scanning";
  render();

  try {
    const envelope = await preflightDirectory(path);

    // Discard stale response if the user already selected a different folder
    if (model.preflightToken !== myToken) return;

    if (!envelope.ok || !envelope.data) {
      model.errorMessage =
        envelope.error?.message ?? "Preflight failed with no error detail.";
      model.state = "error";
    } else {
      model.preflight = envelope.data as PreflightData;
      model.state = "ready";
    }
  } catch (err) {
    if (model.preflightToken !== myToken) return;
    model.errorMessage = err instanceof Error ? err.message : String(err);
    model.state = "error";
  }

  render();
}

async function chooseSaveLocation(): Promise<void> {
  const selected = await open({
    directory: true,
    multiple: false,
    title: "Choose Save Location",
  });
  if (!selected) return; // cancelled

  const path = typeof selected === "string" ? selected : (selected as string[])[0];
  if (!path) return;

  model.saveLocation = path;
  // Changing the save location does NOT trigger preflight
  render();
}

function scrollResultIntoView(): void {
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  requestAnimationFrame(() => {
    resultPanel.scrollIntoView({
      behavior: prefersReducedMotion ? "auto" : "smooth",
      block: "start",
    });
  });
}

function scrollProgressIntoView(): void {
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  requestAnimationFrame(() => {
    const rect = convertStatus.getBoundingClientRect();
    const comfortablyVisible =
      rect.top >= 0 &&
      rect.bottom <= window.innerHeight;

    if (!comfortablyVisible) {
      convertStatus.scrollIntoView({
        behavior: prefersReducedMotion ? "auto" : "smooth",
        block: "center",
      });
    }
  });
}

function resetToAnotherConversion(): void {
  // Invalidate stale requests by incrementing token
  model.preflightToken += 1;

  // Reset all model fields
  model.state = "idle";
  model.inputDir = null;
  model.saveLocation = null;
  model.preflight = null;
  model.conversion = null;
  model.errorMessage = null;
  model.progress = null;

  // Render idle UI
  render();

  // Reset ignored-file expansion details tag
  const ignoredSectionDetails = document.getElementById("ignored-section") as HTMLDetailsElement | null;
  if (ignoredSectionDetails) {
    ignoredSectionDetails.open = false;
  }

  // Reset onboarding details tags
  const onboardingNotNeeded = document.getElementById("onboarding-not-needed") as HTMLDetailsElement | null;
  if (onboardingNotNeeded) {
    onboardingNotNeeded.open = false;
  }
  const onboardingStarterPrompt = document.getElementById("onboarding-starter-prompt") as HTMLDetailsElement | null;
  if (onboardingStarterPrompt) {
    onboardingStarterPrompt.open = false;
  }

  // Scroll back to top
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  requestAnimationFrame(() => {
    window.scrollTo({
      top: 0,
      behavior: prefersReducedMotion ? "auto" : "smooth",
    });
  });
}

async function runConversion(): Promise<void> {
  if (!model.inputDir || !model.saveLocation || !model.preflight?.ready) return;

  model.conversion = null;
  model.errorMessage = null;
  model.progress = null;
  model.state = "converting";
  render();
  scrollProgressIntoView();

  try {
    const envelope = await convertDirectory(
      model.inputDir,
      model.saveLocation   // parent — no clear flag
    );

    if (!envelope.ok || !envelope.data) {
      model.errorMessage =
        envelope.error?.message ?? "Conversion failed with no error detail.";
      model.state = "error";
      model.progress = null;
    } else {
      model.conversion = envelope.data as ConversionData;
      model.state = "success";
      render();
      scrollResultIntoView();
      return;
    }
  } catch (err) {
    model.errorMessage = err instanceof Error ? err.message : String(err);
    model.state = "error";
    model.progress = null;
  }

  // Always render after completion — clears busy indicators
  render();
  scrollResultIntoView();
}

async function openOutputFolder(): Promise<void> {
  // Open the ACTUAL run directory returned by the bridge, not saveLocation
  const runDir = model.conversion?.output_dir;
  if (!runDir) return;

  // Opening the output folder does NOT change scanning/converting state
  try {
    resOpenerError.hidden = true;
    resOpenerError.textContent = "";
    await openPath(runDir);
  } catch (err) {
    console.error("Failed to open output folder:", err);
    resOpenerError.textContent = `Failed to open output folder: ${err instanceof Error ? err.message : String(err)}`;
    resOpenerError.hidden = false;
  }
}

// ---------------------------------------------------------------------------
// About & Support actions
// ---------------------------------------------------------------------------

const PAYPAL_SUPPORT_URL = "https://paypal.me/daey1";
const PUBLIC_REPOSITORY_URL = "https://github.com/Dae-Y/email-to-ai";
const LICENCE_TERMS_URL = "https://polyformproject.org/licenses/noncommercial/1.0.0";

function openAboutModal(): void {
  aboutModal.hidden = false;
  appShell.setAttribute("inert", "");
  btnCloseModal.focus();
}

function closeAboutModal(): void {
  aboutModal.hidden = true;
  appShell.removeAttribute("inert");
  btnAbout.focus();
}

function toggleSupportPanel(): void {
  supportPanel.hidden = !supportPanel.hidden;
  if (!supportPanel.hidden) {
    footerError.hidden = true;
    footerError.textContent = "";
  }
}

async function handleExternalLink(url: string, errorElement: HTMLElement): Promise<void> {
  // Validate HTTPS and exact URL match
  if (url !== PAYPAL_SUPPORT_URL && url !== PUBLIC_REPOSITORY_URL && url !== LICENCE_TERMS_URL) {
    errorElement.textContent = "Error: Navigation to untrusted or insecure host is blocked.";
    errorElement.hidden = false;
    return;
  }

  try {
    errorElement.hidden = true;
    errorElement.textContent = "";
    await openUrl(url);
  } catch (err) {
    console.error("Failed to open external link:", err);
    errorElement.textContent = `Error: Could not open browser. ${err instanceof Error ? err.message : String(err)}`;
    errorElement.hidden = false;
  }
}

// ---------------------------------------------------------------------------
// Event listeners
// ---------------------------------------------------------------------------

window.addEventListener("DOMContentLoaded", () => {
  btnChooseInput.addEventListener("click", () => void chooseInputFolder());
  btnChooseOutput.addEventListener("click", () => void chooseSaveLocation());
  btnConvert.addEventListener("click", () => void runConversion());
  btnOpenOutput.addEventListener("click", () => void openOutputFolder());
  btnConvertAnother.addEventListener("click", () => void resetToAnotherConversion());

  // Modal and Support listeners
  btnAbout.addEventListener("click", () => openAboutModal());
  btnGithub.addEventListener("click", () => void handleExternalLink(PUBLIC_REPOSITORY_URL, footerError));
  btnCloseModal.addEventListener("click", () => closeAboutModal());
  btnLicenceTerms.addEventListener("click", () => void handleExternalLink(LICENCE_TERMS_URL, footerError));
  btnSupport.addEventListener("click", () => toggleSupportPanel());
  btnSupportLink.addEventListener("click", () => void handleExternalLink(PAYPAL_SUPPORT_URL, footerError));

  aboutModal.addEventListener("click", (e) => {
    if (e.target === aboutModal) {
      closeAboutModal();
    }
  });

  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !aboutModal.hidden) {
      closeAboutModal();
    }
  });

  // Listen to conversion-progress exactly once
  if (!unlistenProgress) {
    void listen<ConversionProgress>("conversion-progress", (event: { payload: ConversionProgress }) => {
      // ignore progress events when no conversion is active
      if (model.state !== "converting") return;

      model.progress = event.payload;
      render();
    }).then((unlistenFn: () => void) => {
      unlistenProgress = unlistenFn;
    });
  }

  // Initial render — must not show any spinner
  render();
});

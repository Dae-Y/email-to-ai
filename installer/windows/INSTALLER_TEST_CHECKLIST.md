# Manual Installed-App Verification Checklist

This checklist is for validating the built NSIS installer and the installed application in a native Windows environment.

## 1. Before Installation
- [ ] Close all Tauri developer window instances.
- [ ] Confirm no background `email-to-ai` or `email-to-ai-engine` processes are running.
- [ ] Check the installer details:
  - Path: `installer/windows/release/email-to-ai_0.1.1_windows_x64_setup.exe`
  - Record the calculated SHA-256 hash from `email-to-ai_0.1.1_windows_x64_setup.exe.sha256`.
- [ ] Note: Because this private MVP installer is unsigned, Windows SmartScreen may display a warning depending on the computer, download origin, and reputation. Choose "More info" -> "Run anyway" when prompted during the test. Do not disable SmartScreen or antivirus globally.
- [ ] Ensure that no pre-existing files in the target test output directories are irreplaceable.

---

## 2. Installation Test
- [ ] Double-click `email-to-ai_0.1.1_windows_x64_setup.exe`.
- [ ] Handle the Windows SmartScreen warning (if prompted) by selecting "More info" and "Run anyway".
- [ ] Verify that the installation completes successfully *without* prompting for Administrator/UAC elevation.
- [ ] Confirm that `email-to-ai` appears in the Windows Start menu.
- [ ] Launch `email-to-ai` from the Start menu.
- [ ] Verify that:
  - The main GUI window opens successfully.
  - No companion console/terminal window is visible.
  - No Python runtime errors or ModuleNotFound errors appear.
  - The application functions independently of the Git repository clone (no venv active, no developer environment overrides set).
  - The application resources folder includes `LICENSE` and `THIRD_PARTY_NOTICES.txt` (which covers Python, npm runtime, and Windows-target Rust dependencies).

---

## 3. Synthetic Conversion Test
- [ ] Prepare an input folder with a small synthetic EML file.
- [ ] Select a dedicated empty folder to serve as the save parent.
- [ ] Click **Scan Folder** to run a preflight checks run. Verify the file count is accurate.
- [ ] Click **Convert Folder** to execute the conversion.
- [ ] Verify:
  - The progress indicator updates normally.
  - The conversion completes successfully.
  - Clicking **Open Output Folder** opens the exact atomic numbered child directory (e.g. `email-to-ai-YYYY-MM-DD-output-1`) in File Explorer.
  - The child folder contains `manifest.csv`, `AI_UPLOAD_GUIDE.md`, `archive_index.md`, `error_report.md`, `ai_chunks/`, and the output ZIP file.
  - The sibling folders or other files in the save parent directory remain completely untouched.

---

## 4. Real Private Corpus Test
- [ ] Select the private 40-MSG archive directory as input.
- [ ] Verify that the preflight scan reports exactly **40** files found.
- [ ] Run the conversion process.
- [ ] Verify the final conversion result metrics match exactly:
  - Emails parsed: **40**
  - Attachments extracted: **117**
  - AI chunks generated: **2**
  - Boilerplate assets: **25**
  - Warnings: **0**
  - Errors: **0**
  - Output ZIP created successfully.
- [ ] Click **Open Output Folder** to verify contents.
- [ ] Click **Convert Another Folder** in the UI and verify that the UI resets cleanly.
- [ ] Run a second conversion on the same folder. Verify that a new numbered run folder is created (e.g., ending in `-output-2`) without modifying or overwriting the first one.

---

## 5. Restart Validation Test
- [ ] Close the application.
- [ ] Relaunch the application from the Start menu.
- [ ] Verify that it starts normally and can perform a fresh scan/preflight check successfully.

---

## 6. Uninstall Test
- [ ] Close the application.
- [ ] Navigate to Windows Settings -> Apps -> Installed Apps.
- [ ] Locate `email-to-ai` and click **Uninstall**.
- [ ] Verify that:
  - The uninstallation process completes without administrative requirements.
  - The Start menu shortcut and installed application files are removed.
  - The user's input emails and any generated output runs/ZIP folders are left entirely intact.

---

## 7. Reinstall Test
- [ ] Reinstall using the same installer setup executable.
- [ ] Launch the application again.
- [ ] Verify that it functions normally.

---

## 8. Target Computer Test (No Dev Tools)
- [ ] Copy `email-to-ai_0.1.1_windows_x64_setup.exe` to a clean target Windows computer (e.g., father's computer) that lacks development tools (no Git, Node.js, npm, Python, virtual environments, or Rust).
- [ ] Install using the executable.
- [ ] Launch `email-to-ai` from the Start menu.
- [ ] Perform a synthetic conversion first to verify system compatibility.
- [ ] Run the actual MSG archive conversion only after the synthetic test succeeds.

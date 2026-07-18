<p align="center">
  <img
    src="desktop/src-tauri/icons/icon.png"
    width="110"
    alt="email-to-ai application icon"
  />
</p>

<h1 align="center">email-to-ai</h1>

<p align="center">
  <strong>
    Turn Outlook email archives into clean, structured, AI-ready files —
    entirely on your computer.
  </strong>
</p>

<p align="center">
  <a href="https://github.com/Dae-Y/email-to-ai/releases/latest">
    <img
      src="https://img.shields.io/github/v/release/Dae-Y/email-to-ai?label=download&style=flat-square"
      alt="Latest release"
    />
  </a>
  <img
    src="https://img.shields.io/badge/desktop-Windows%20x64-0078D4?style=flat-square&logo=windows11&logoColor=white"
    alt="Windows x64"
  />
  <img
    src="https://img.shields.io/badge/processing-100%25%20local-2ea44f?style=flat-square"
    alt="Local processing"
  />
  <img
    src="https://img.shields.io/badge/telemetry-none-2ea44f?style=flat-square"
    alt="No telemetry"
  />
  <img
    src="https://img.shields.io/badge/licence-PolyForm%20Noncommercial-7c3aed?style=flat-square"
    alt="PolyForm Noncommercial licence"
  />
</p>

---

**email-to-ai** converts Outlook `.msg` and standard `.eml` email
archives into organised Markdown, CSV, extracted attachments, and other files
that are easier to review with ChatGPT, Claude, Gemini, local LLMs, search
tools, or your own scripts.

> [!IMPORTANT]
> email-to-ai does **not** use an AI model and does **not** upload your email
> data. Parsing, cleaning, attachment extraction, and output generation are
> performed locally on your computer.

## Download for Windows

Download the latest Windows x64 installer from:

### [Download the latest release](https://github.com/Dae-Y/email-to-ai/releases/latest)

The desktop application:

- installs for the current Windows user;
- does not require administrator privileges;
- includes the Python conversion engine;
- does not require Python, Node.js, or Rust to be installed.

> [!NOTE]
> The current installer is unsigned. Windows SmartScreen may therefore display
> a warning. Review the downloaded file and its SHA-256 checksum before
> continuing.

To calculate the installer checksum in PowerShell:

```powershell
Get-FileHash `
  .\email-to-ai_*_windows_x64_setup.exe `
  -Algorithm SHA256
```

Compare the result with the `.sha256` file attached to the GitHub release.

## Preview

### Select your email archive

`<screenshot: Main application window showing the selected email folder, save location, and Convert Archive button>`

Recommended filename:

```text
docs/images/main-window.png
```

Replace the placeholder above with:

```md
![Main application window](docs/images/main-window.png)
```

### Review the preflight scan

`<screenshot: Preflight result showing the number of MSG and EML files found before conversion>`

Recommended filename:

```text
docs/images/preflight-scan.png
```

Replace the placeholder above with:

```md
![Preflight scan](docs/images/preflight-scan.png)
```

### Follow conversion progress

`<screenshot: Conversion in progress or completed state showing progress, summary counts, and Open Output Folder button>`

Recommended filename:

```text
docs/images/conversion-complete.png
```

Replace the placeholder above with:

```md
![Conversion completed](docs/images/conversion-complete.png)
```

### Explore the generated output

`<screenshot: Windows File Explorer showing AI_UPLOAD_GUIDE.md, archive_index.md, ai_chunks, attachments, manifests, and the generated zip file>`

Recommended filename:

```text
docs/images/generated-output.png
```

Replace the placeholder above with:

```md
![Generated output files](docs/images/generated-output.png)
```

## Quick Start

1. Download and install the latest Windows release.
2. Open **email-to-ai**.
3. Select a folder containing `.msg` or `.eml` files.
4. Select a parent folder where the results should be saved.
5. Review the preflight file count.
6. Click **Convert Archive**.
7. Open the newly generated output folder.

Every conversion creates a unique child directory:

```text
email-to-ai-YYYY-MM-DD-output-1
email-to-ai-YYYY-MM-DD-output-2
email-to-ai-YYYY-MM-DD-output-3
```

The selected parent folder is never cleared, overwritten, or deleted.

## What It Does

```text
MSG / EML archive
        │
        ▼
  Preflight scan
        │
        ▼
 Parse email content
        │
        ▼
Clean signatures and boilerplate
        │
        ▼
Extract and classify attachments
        │
        ▼
Create structured AI-ready output
```

Key capabilities include:

- Outlook `.msg` and standard `.eml` parsing;
- local, rule-based text cleaning;
- recurring signature and boilerplate detection;
- attachment extraction and classification;
- sender profile generation;
- email and attachment metadata manifests;
- Markdown chunk generation;
- preflight file-count validation;
- progress reporting;
- duplicate-aware archive processing;
- safe, uniquely numbered output directories;
- packaged ZIP output for storage or transfer.

## Generated Files

Depending on the contents of the selected archive, email-to-ai may create:

| Output | Purpose |
|---|---|
| `AI_UPLOAD_GUIDE.md` | Explains which generated files are most useful for different AI-assisted tasks. |
| `archive_index.md` | Human-readable index of the processed email archive. |
| `ai_chunks/` | Cleaned email text split into manageable Markdown chunks. |
| `manifest.csv` | Email metadata including IDs, dates, subjects, senders, and recipients. |
| `attachment_manifest.csv` | Maps extracted attachments back to their source emails. |
| `sender_profiles.md` | Summarises recurring senders and signature patterns. |
| `attachments/` | Extracted PDFs, documents, spreadsheets, images, and other files. |
| `raw_emails/` | Raw extracted email bodies retained for troubleshooting and comparison. |
| `email-to-ai-output.zip` | Complete packaged copy of the generated output. |
| `error_report.md` | Details files that could not be parsed successfully. |

Some files and directories are generated only when relevant content exists.

## Why Use It?

Large email archives are difficult to inspect manually and are usually not
structured in a way that works well with AI context windows.

email-to-ai helps by:

- removing repetitive email signatures and boilerplate;
- separating attachments from email text;
- preserving links between emails and their attachments;
- splitting long archives into manageable Markdown files;
- creating searchable CSV metadata;
- providing clear guidance about what to upload;
- retaining local control over the original email data.

Possible uses include:

- reviewing a long project or support history;
- preparing evidence for a report or timeline;
- searching old correspondence;
- summarising recurring issues;
- examining attachments alongside related messages;
- preparing an archive for a local LLM;
- organising emails before migration or long-term storage.

## Privacy by Design

email-to-ai is designed around local processing:

- **No automatic uploads**<br>
  Email bodies, attachments, and metadata remain on your computer.

- **No telemetry or analytics**<br>
  The application does not track usage or send analytics events.

- **No account required**<br>
  There is no registration, login, or cloud account.

- **No bundled AI provider**<br>
  The application does not send content to ChatGPT, Claude, Gemini, or any
  other model.

- **User-controlled sharing**<br>
  You decide which generated files, if any, are uploaded elsewhere.

Read the full policies:

- [Privacy Policy](PRIVACY.md)
- [Disclaimer](DISCLAIMER.md)

## Responsible AI Use

email-to-ai prepares structured files, but it does not verify the factual
accuracy of conclusions produced by an AI service.

Before uploading generated files to a third-party platform:

- check whether the archive contains private or sensitive information;
- review the platform's privacy and data-retention settings;
- upload only the files needed for your task;
- verify important conclusions against the original emails;
- avoid relying solely on automated summaries for legal, medical, financial,
  employment, or other high-impact decisions.

You may also use the generated files with a local LLM to keep further analysis
on your own computer.

## Command-Line Interface

The core conversion engine can also be used directly from Python.

```bash
email-to-ai <input_dir> <output_parent_dir>
```

Or:

```bash
python -m email_to_ai.cli <input_dir> <output_parent_dir>
```

Example:

```bash
email-to-ai "./input/emails" "./output"
```

A new numbered child folder is created inside the output parent directory.

## Build from Source

The desktop application uses:

- **Tauri** for the native desktop shell;
- **TypeScript** for the frontend;
- **Rust** for the command and process bridge;
- **Python** for email parsing, cleaning, extraction, and export;
- **PyInstaller onedir** for the bundled Windows conversion engine.

### Prerequisites

- Python 3.10 or newer
- Node.js 18 or newer
- npm
- Rust and Cargo
- Windows WebView2 runtime

### Python Setup

```bash
python -m venv .venv
```

Activate the environment.

Linux or macOS:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install the project:

```bash
python -m pip install --upgrade pip
python -m pip install -e .
```

Run the Python test suite:

```bash
pytest
```

Detailed desktop development and packaging instructions are available in:

- [Tauri Development Guide](docs/TAURI_DEVELOPMENT.md)
- [Windows Installer Guide](installer/windows/README.md)
- [Desktop Bridge Protocol](docs/DESKTOP_BRIDGE_PROTOCOL.md)

## Known Limitations

- Rule-based cleaning may occasionally remove useful text or retain unwanted
  signature content.
- Heavily corrupted or non-standard `.msg` files may fail to parse.
- Some embedded or unusual attachment formats may require manual inspection.
- Output should be reviewed before it is used for important decisions.
- The packaged desktop installer currently targets Windows x64.
- The Windows installer is currently unsigned and may trigger SmartScreen.

When parsing fails, email-to-ai attempts to continue processing the remaining
files and records relevant details in `error_report.md`.

## Contributing

Bug reports, reproducible test cases, documentation improvements, and focused
pull requests are welcome.

Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a contribution.

For bugs or feature requests, use
[GitHub Issues](https://github.com/Dae-Y/email-to-ai/issues).

## Support Development

email-to-ai is available free of charge for permitted noncommercial use.

Development can be supported through:

### [Support through PayPal](https://paypal.me/daey1)

Support is voluntary and does not change the software licence or create an
entitlement to technical support.

## Licence

email-to-ai is **source-available** under the
[PolyForm Noncommercial License 1.0.0](LICENSE).

You may use, modify, and redistribute the project only for purposes permitted
by that licence.

Commercial use requires a separate commercial licence. See:

- [Commercial Licensing](COMMERCIAL.md)

The PolyForm Noncommercial licence applies to the original email-to-ai project
code. Third-party libraries and components remain subject to their respective
licence terms.

---

<p align="center">
  Built for local, private, and structured email archive processing.
</p>

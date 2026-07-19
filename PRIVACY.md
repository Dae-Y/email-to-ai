# Privacy Policy

email-to-ai is designed with a strong focus on data privacy and local processing. This document explains how your data is handled.

## 1. Local Processing
All email processing, parsing, extraction, and file bundling are performed **entirely locally** on your computer. 

*   email-to-ai does **not** upload your email contents, attachments, metadata, or output packages to any cloud service, to the developer, or to any other third-party servers.
*   The application does not use a large language model (LLM) or any internet-connected artificial intelligence APIs to process your emails. All email parsing and cleaning are rule-based.

## 2. Telemetry and Analytics
The application does **not** contain any telemetry, tracking, or analytics libraries. No usage statistics, conversion metrics, folder paths, file names, or debug logs are transmitted over the network.

## 3. Account and Registration
No account registration, login, or personal profile is required to use email-to-ai.

## 4. Output Storage and Retention
All generated files (including Markdown chunks, CSV indexes, extracted attachments, and ZIP packages) are written directly into a folder under the parent save location that you select in the application. These files remain under your sole control.

## 5. Third-Party AI Services
If you choose to upload the generated context files or email chunks to third-party AI services (such as OpenAI's ChatGPT, Anthropic's Claude, Google's Gemini, or any other cloud or local model providers), those transmissions are initiated entirely by you outside of email-to-ai. Your data is then governed by the respective privacy policies, data-retention options, and terms of service of those third-party providers.

## 6. External Links
The application contains links to the public GitHub repository, the PayPal support page, and the GNU GPL v3.0 licence terms page.
*   These external links open only after an explicit click by the user. The application will never launch or connect to these external URLs automatically.
*   No email paths, filenames, content, or metadata are transmitted or appended to these URLs when opened.

## 7. WebView2 Installation
During installation, the setup process may download the Microsoft Edge WebView2 runtime from official Microsoft servers if it is not already present on your system. This download is managed by Windows/Tauri installer systems and is completely separate from email processing in email-to-ai.

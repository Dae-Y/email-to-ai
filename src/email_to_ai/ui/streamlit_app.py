import streamlit as st
import tempfile
from pathlib import Path
from email_to_ai.pipeline import process_directory, SUPPORTED_EXTENSIONS
from email_to_ai.ui.upload_helpers import (
    filter_and_save_files,
    read_conversion_outputs,
    build_preflight_scan,
    format_bytes,
    list_ignored_files,
    read_output_summary,
)

# Set Page Config
st.set_page_config(
    page_title="email-to-ai Converter",
    page_icon="✉️",
    layout="wide"
)

# App Title & Hero
st.title("✉️ email-to-ai Converter")
st.markdown("### **Turn exported Outlook email archives into clean, traceable AI-ready Markdown packages.**")
st.markdown(
    "Convert `.msg` and `.eml` email folders into structured Markdown, CSV manifests, "
    "attachment maps, and AI-friendly chunks for ChatGPT, Claude, Gemini, and other AI assistants."
)

# Privacy Notice
st.info("🔒 **Privacy First:** email-to-ai runs locally on your computer. No cloud upload, no API key, and no LLM call is required.")

st.divider()

# 3-Step Workflow Section
col1, col2, col3 = st.columns(3)
with col1:
    st.markdown("### 1️⃣ Choose email folder")
    st.markdown("Select a folder containing exported `.msg` or `.eml` files.")
with col2:
    st.markdown("### 2️⃣ Convert locally")
    st.markdown("email-to-ai extracts messages, metadata, attachments, and repeated sender/signature context.")
with col3:
    st.markdown("### 3️⃣ Download AI-ready ZIP")
    st.markdown("Upload the generated Markdown and CSV files to your AI assistant.")

st.divider()

def render_sidebar_panels():
    st.markdown("### 📋 Supported Formats")
    st.markdown(
        """
        **Supported now:**
        * **`.msg`** — Microsoft Outlook message files
        * **`.eml`** — standard email message files
        
        **Possible later:**
        * **`.mbox`** — mailbox archive format
        * PST import helper / guide
        
        **Not recommended directly:**
        * **`.ost`** — Outlook offline cache files
        """
    )
    
    st.markdown("---")
    
    with st.expander("📦 Have a `.pst` Outlook archive?", expanded=True):
        st.markdown(
            """
            email-to-ai currently supports `.msg` and `.eml` files directly.
            
            **Recommended workflow:**
            1. Open the `.pst` file in Outlook.
            2. Select the emails you want to analyse.
            3. Save or drag them into a normal folder as `.msg` or `.eml` files.
            4. Upload that folder here using Beginner mode.
            
            ⚠️ **Security tip:** Avoid uploading sensitive `.pst` files to unknown online converters. Email archives may contain private, legal, financial, or business information.
            """
        )

def render_upload_guide_and_prompt(is_beginner: bool):
    if "summary" not in st.session_state:
        return
        
    summary = st.session_state["summary"]
    st.subheader("📊 Conversion Summary")
    
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Emails Parsed", summary["emails_parsed"])
    col2.metric("Attachments", summary["attachments"])
    col3.metric("AI Chunks", summary.get("ai_chunks_count", 0))
    col4.metric("Boilerplate Separated", summary.get("boilerplate_count", 0))
    col5.metric("Errors", summary["errors"])
    
    if summary["errors"] == 0:
        st.success("✅ All supported email files were parsed successfully.")
    else:
        if is_beginner:
            st.warning("⚠️ Some emails could not be parsed. See `error_report.md` in the downloaded ZIP.")
        else:
            st.warning("⚠️ Some emails could not be parsed. See `error_report.md` in the output folder.")
        
    if not is_beginner:
        out_dir_path = Path(summary["output_dir"]).resolve()
        st.markdown(f"**Output Directory:** `{out_dir_path}`")
        st.markdown(f"**ZIP Archive Path:** `{Path(summary['zip_path']).resolve()}`")
        
    st.divider()
    
    st.subheader("📋 Next Step Guidance")
    if is_beginner:
        st.markdown(
            "Download the ZIP, extract it, and upload `AI_UPLOAD_GUIDE.md`, `archive_index.md`, "
            "`ai_chunks/`, `manifest.csv`, `attachment_manifest.csv`, and `sender_profiles.md` to your AI assistant first. "
            "Upload files from `attachments/` only when the AI asks for a specific attachment or your question "
            "requires document contents."
        )
    else:
        st.markdown(
            "Upload `AI_UPLOAD_GUIDE.md`, `archive_index.md`, `ai_chunks/`, `manifest.csv`, "
            "`attachment_manifest.csv`, and `sender_profiles.md` from the output directory to your AI assistant first. "
            "Upload files from `attachments/` only when the AI asks for a specific attachment or your question "
            "requires document contents."
        )
        
    st.divider()
    
    st.subheader("💬 Recommended AI Prompt")
    st.markdown("Copy and paste this prompt after uploading the files above:")
    
    prompt_text = """I uploaded an email archive prepared by email-to-ai.

Please use:
* archive_index.md to understand the structure
* ai_chunks/*.md as the main email content
* manifest.csv for email metadata
* attachment_manifest.csv for attachment relationships
* sender_profiles.md for repeated sender/signature context

Please answer:
1. What is this email archive mainly about?
2. Who are the key people and organisations?
3. Create a chronological timeline of what happened.
4. What are the important requests, decisions, dates, and action items?
5. Which attachments seem important, and which emails reference them?
6. Are there any unresolved follow-up items?
7. Which email IDs or attachment files should I inspect next?

When making claims, refer to the email ID, date, sender, and subject where possible."""

    st.code(prompt_text, language="text")

# Tabs for Mode selection
tab_beginner, tab_advanced = st.tabs([
    "🟢 Beginner Mode",
    "⚙️ Advanced Mode"
])

with tab_beginner:
    left_col, right_col = st.columns([3, 2])
    with left_col:
        st.markdown("### 🟢 Beginner Mode")
        st.markdown("**Recommended for most users, especially on Windows.**")
        st.markdown(
            "Choose a folder of exported `.msg` or `.eml` files. "
            "email-to-ai will process them in a temporary local workspace and generate a ZIP package for download."
        )
        
        uploaded_files = st.file_uploader(
            "Choose a folder containing .msg and .eml files",
            accept_multiple_files="directory"
        )
        
        st.markdown("💡 **Tip:** Select the folder itself. You do not need to open the folder and select files one by one.")
        st.markdown("💡 **Have a .pst file?** Open it in Outlook first and save or drag the emails into a folder as `.msg` or `.eml` files.")
        
        if uploaded_files:
            preflight = build_preflight_scan(uploaded_files)
            
            st.markdown("### 📊 Preflight Scan")
            st.markdown(
                f"""
                * **Supported email files:** {preflight['supported_count']}
                * **Outlook `.msg`:** {preflight['msg_count']}
                * **`.eml`:** {preflight['eml_count']}
                * **Unsupported files ignored:** {preflight['unsupported_count']}
                * **Total supported size:** {format_bytes(preflight['total_supported_size'])}
                * **Largest email file:** {format_bytes(preflight['largest_supported_size'])}
                """
            )
            
            if preflight['supported_count'] == 0:
                st.warning("⚠️ **No `.msg` or `.eml` files were found.** Please choose a folder containing exported Outlook messages.")
            else:
                st.success("✅ **Ready to convert**")
                
            if preflight['unsupported_count'] > 0:
                st.info(f"💡 Ignored {preflight['unsupported_count']} unsupported files. This is normal if the folder contains notes, images, PDFs, or system files.")
                with st.expander("Show ignored files"):
                    for name in preflight['ignored_files'][:100]:
                        st.write(f"- `{name}`")
                    if len(preflight['ignored_files']) > 100:
                        st.write(f"... and {len(preflight['ignored_files']) - 100} more files.")
            
            convert_disabled = (preflight['supported_count'] == 0)
            
            if st.button("Convert Archive", type="primary", key="convert_btn_beginner", disabled=convert_disabled):
                supported_files = [f for f in uploaded_files if f.name.lower().endswith(('.msg', '.eml'))]
                with st.spinner("Converting archive locally..."):
                    try:
                        with tempfile.TemporaryDirectory() as temp_in_dir, tempfile.TemporaryDirectory() as temp_out_dir:
                            temp_in_path = Path(temp_in_dir)
                            temp_out_path = Path(temp_out_dir)
                            
                            filter_and_save_files(supported_files, temp_in_path)
                            
                            summary = process_directory(
                                input_dir=temp_in_path,
                                output_dir=temp_out_path,
                                clear_output=True
                            )
                            
                            outputs = read_conversion_outputs(temp_out_path, Path(summary["zip_path"]))
                            extra_counts = read_output_summary(temp_out_path)
                            summary.update(extra_counts)
                            
                            # Cache in session state
                            st.session_state["summary"] = summary
                            st.session_state["zip_bytes"] = outputs["zip_bytes"]
                            st.session_state["guide_text"] = outputs["guide_text"]
                            st.session_state["show_results_beginner"] = True
                            st.session_state["show_results_advanced"] = False
                            
                            st.success("🎉 Archive converted successfully!")
                    except Exception as e:
                        st.error(f"❌ An error occurred during conversion: {e}")
                            
        # Display download buttons & results for beginner mode
        if st.session_state.get("show_results_beginner", False):
            st.subheader("📦 Download Converted Archive")
            
            # Download ZIP button
            if st.session_state.get("zip_bytes"):
                st.download_button(
                    label="⬇️ Download email-to-ai-output.zip",
                    data=st.session_state["zip_bytes"],
                    file_name="email-to-ai-output.zip",
                    mime="application/zip",
                    type="primary"
                )
                
            # Download guide button
            if st.session_state.get("guide_text"):
                st.download_button(
                    label="⬇️ Download AI_UPLOAD_GUIDE.md",
                    data=st.session_state["guide_text"],
                    file_name="AI_UPLOAD_GUIDE.md",
                    mime="text/markdown"
                )
                
            render_upload_guide_and_prompt(is_beginner=True)
            
    with right_col:
        render_sidebar_panels()

with tab_advanced:
    left_col, right_col = st.columns([3, 2])
    with left_col:
        st.markdown("### ⚙️ Advanced Mode")
        st.markdown("**Use this if you are comfortable typing local folder paths directly.**")
        
        st.markdown(
            """
            **For Windows examples:**
            * `C:\\Users\\YourName\\Documents\\email-input`
            * `C:\\Users\\YourName\\Documents\\email-output`
            """
        )
        
        input_dir_str = st.text_input(
            "Input Directory Path",
            value="input",
            help="Enter the path to the folder containing your .msg and .eml files.",
            key="input_dir_path_advanced"
        )

        output_dir_str = st.text_input(
            "Output Directory Path",
            value="output",
            help="Enter the path to the folder where the converted markdown files should be written.",
            key="output_dir_path_advanced"
        )

        clear_output = st.checkbox(
            "Clear output folder before running",
            value=True,
            help="If checked, the output folder's existing contents (except .gitkeep) will be deleted.",
            key="clear_output_advanced"
        )
        
        if st.button("Convert Archive", type="primary", key="convert_btn_advanced"):
            if not input_dir_str.strip():
                st.error("⚠️ Input path is missing. Please specify a directory.")
            elif not Path(input_dir_str).exists():
                st.error(f"⚠️ Input path does not exist: {input_dir_str}")
            elif not Path(input_dir_str).is_dir():
                st.error(f"⚠️ Input path is not a directory: {input_dir_str}")
            elif not output_dir_str.strip():
                st.error("⚠️ Output path is missing. Please specify a directory.")
            else:
                input_path = Path(input_dir_str)
                output_path = Path(output_dir_str)

                msg_files = []
                if input_path.exists():
                    for p in input_path.rglob("*"):
                        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS:
                            msg_files.append(p)

                if not msg_files:
                    st.warning(f"⚠️ No `.msg` or `.eml` files found in: {input_path}")
                else:
                    with st.spinner("Processing email archive..."):
                        try:
                            summary = process_directory(
                                input_dir=input_path,
                                output_dir=output_path,
                                clear_output=clear_output
                            )
                            
                            extra_counts = read_output_summary(output_path)
                            summary.update(extra_counts)
                            
                            st.session_state["summary"] = summary
                            st.session_state["show_results_advanced"] = True
                            st.session_state["show_results_beginner"] = False
                            
                            st.success("🎉 Archive converted successfully!")
                        except Exception as e:
                            st.error(f"❌ An error occurred during conversion: {e}")
                            
        # Display results for advanced mode
        if st.session_state.get("show_results_advanced", False):
            render_upload_guide_and_prompt(is_beginner=False)
            
    with right_col:
        render_sidebar_panels()

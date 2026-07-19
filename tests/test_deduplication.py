import csv
from pathlib import Path
from email_to_ai.pipeline import process_directory

EML_TEMPLATE = """From: sender@example.com
To: recipient@example.com
Subject: {subject}
Date: Mon, 26 May 2026 22:12:49 +0800
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="boundary"

--boundary
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit

Body of the email.

--boundary
Content-Type: {content_type}; name="{filename}"
Content-Transfer-Encoding: base64
Content-Disposition: {disposition}; filename="{filename}"
{content_id_header}

{base64_data}
--boundary--
"""

def test_attachment_deduplication(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # The attachment data (same PNG base64)
    base64_data = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

    email_1_content = EML_TEMPLATE.format(
        subject="Email 1",
        content_type="image/png",
        filename="test.png",
        disposition="attachment",
        content_id_header="",
        base64_data=base64_data,
    )

    email_2_content = EML_TEMPLATE.format(
        subject="Email 2",
        content_type="image/png",
        filename="test.png",
        disposition="attachment",
        content_id_header="",
        base64_data=base64_data,
    )

    (input_dir / "email1.eml").write_text(email_1_content, encoding="utf-8")
    (input_dir / "email2.eml").write_text(email_2_content, encoding="utf-8")

    summary = process_directory(input_dir, output_dir, clear_output=True)

    assert summary["files_found"] == 2
    assert summary["emails_parsed"] == 2

    # Check physical files
    attachments_dir = output_dir / "attachments"
    assert attachments_dir.exists()
    
    physical_files = list(attachments_dir.iterdir())
    assert len(physical_files) == 1

    canonical_filename = physical_files[0].name
    # The file should be named like <sha12>_<safe_original_filename>
    # e.g., fbeea..._test.png
    assert canonical_filename.endswith("test.png")

    # Verify attachment_manifest.csv exists and has 2 relation rows
    manifest_path = output_dir / "attachment_manifest.csv"
    assert manifest_path.exists()

    with manifest_path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["stored_filename"] == canonical_filename
    assert rows[1]["stored_filename"] == canonical_filename
    assert rows[0]["content_hash"] == rows[1]["content_hash"]
    assert rows[0]["stored_relative_path"] == f"attachments/{canonical_filename}"
    assert rows[1]["stored_relative_path"] == f"attachments/{canonical_filename}"

    # Verify all_emails.md references the canonical stored filename
    all_emails_md = (output_dir / "all_emails.md").read_text(encoding="utf-8")
    assert canonical_filename in all_emails_md


def test_distinct_attachments(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Two different base64 values
    base64_data_1 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    base64_data_2 = "SGVsbG8gd29ybGQ=" # "Hello world"

    email_1_content = EML_TEMPLATE.format(
        subject="Email 1",
        content_type="image/png",
        filename="test.png",
        disposition="attachment",
        content_id_header="",
        base64_data=base64_data_1,
    )

    email_2_content = EML_TEMPLATE.format(
        subject="Email 2",
        content_type="text/plain",
        filename="hello.txt",
        disposition="attachment",
        content_id_header="",
        base64_data=base64_data_2,
    )

    (input_dir / "email1.eml").write_text(email_1_content, encoding="utf-8")
    (input_dir / "email2.eml").write_text(email_2_content, encoding="utf-8")

    summary = process_directory(input_dir, output_dir, clear_output=True)

    assert summary["files_found"] == 2
    assert summary["emails_parsed"] == 2

    # Check physical files - there should be 2 distinct files
    attachments_dir = output_dir / "attachments"
    assert attachments_dir.exists()

    physical_files = sorted(list(attachments_dir.iterdir()), key=lambda p: p.name)
    assert len(physical_files) == 2

    # Verify attachment_manifest.csv exists and has 2 distinct rows
    manifest_path = output_dir / "attachment_manifest.csv"
    assert manifest_path.exists()

    with manifest_path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["stored_filename"] != rows[1]["stored_filename"]
    assert rows[0]["content_hash"] != rows[1]["content_hash"]

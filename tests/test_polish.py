import csv
from pathlib import Path
from email_to_ai.pipeline import process_directory

EML_TEMPLATE_POLISH = """From: {sender}
To: recipient@example.com
Subject: {subject}
Date: Mon, 26 May 2026 22:12:49 +0800
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit

{body}
"""

def test_raw_emails_and_sender_profiles(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Create two emails with signatures from the same sender to test occurrences count
    email_body_1 = (
        "Hello this is a test email.\n"
        "\n"
        "Kind regards,\n"
        "Alex Smith\n"
        "Example University\n"
        "Email | alex.smith@example.com\n"
        "cricos provider code 00301J"
    )

    email_body_2 = (
        "Hello this is a second test email.\n"
        "\n"
        "Kind regards,\n"
        "Alex Smith\n"
        "Example University\n"
        "Email | alex.smith@example.com\n"
        "cricos provider code 00301J"
    )

    email_1_content = EML_TEMPLATE_POLISH.format(
        sender="Alex Smith <alex.smith@example.com>",
        subject="test email 1",
        body=email_body_1
    )

    email_2_content = EML_TEMPLATE_POLISH.format(
        sender="Alex Smith <alex.smith@example.com>",
        subject="test email 2",
        body=email_body_2
    )

    (input_dir / "email1.eml").write_text(email_1_content, encoding="utf-8")
    (input_dir / "email2.eml").write_text(email_2_content, encoding="utf-8")

    summary = process_directory(input_dir, output_dir, clear_output=True)

    assert summary["files_found"] == 2
    assert summary["emails_parsed"] == 2

    # 1. Assert raw_emails directory and files exist
    raw_emails_dir = output_dir / "raw_emails"
    assert raw_emails_dir.exists()
    assert raw_emails_dir.is_dir()

    raw_files = sorted(list(raw_emails_dir.glob("*_raw.md")), key=lambda p: p.name)
    assert len(raw_files) == 2

    # Assert raw body contains the signature/footer text
    raw_content_1 = raw_files[0].read_text(encoding="utf-8")
    assert "Kind regards," in raw_content_1
    assert "alex.smith@example.com" in raw_content_1

    # Assert clean all_emails.md does not include the removed footer text
    all_emails_md = (output_dir / "all_emails.md").read_text(encoding="utf-8")
    assert "Example University" not in all_emails_md

    # 2. Assert sender_profiles.md exists and contains expected content
    sender_profiles_path = output_dir / "sender_profiles.md"
    assert sender_profiles_path.exists()

    profiles_content = sender_profiles_path.read_text(encoding="utf-8")
    assert "Alex Smith <alex.smith@example.com>" in profiles_content
    assert "Occurrences: 2" in profiles_content
    assert "Seen in subjects:" in profiles_content
    assert "- test email 1" in profiles_content
    assert "- test email 2" in profiles_content
    assert "Kind regards," in profiles_content

    # 3. Assert manifest.csv has correct columns and values
    manifest_path = output_dir / "manifest.csv"
    assert manifest_path.exists()

    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 2
    assert "body_raw_chars" in rows[0]
    assert "body_clean_chars" in rows[0]
    assert "removed_inline_refs" in rows[0]
    assert "removed_signature_chars" in rows[0]
    assert "cleaning_notes" in rows[0]

    # Verify that clean chars is less than raw chars
    assert int(rows[0]["body_clean_chars"]) < int(rows[0]["body_raw_chars"])
    assert int(rows[0]["removed_signature_chars"]) > 0


def test_cleaning_notes_deduplication(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Create a fake eml that triggers cid reference and signature removal
    email_body = (
        "Hello check this image out:\n"
        "[cid:image001.png@01D7893A.B9D38D30]\n"
        "\n"
        "Kind regards,\n"
        "Alex Smith\n"
        "Example University\n"
        "Email | alex.smith@example.com\n"
        "cricos provider code 00301J"
    )

    email_content = EML_TEMPLATE_POLISH.format(
        sender="Alex Smith <alex.smith@example.com>",
        subject="sample with cid and signature",
        body=email_body
    )

    (input_dir / "cid_email.eml").write_text(email_content, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    all_emails_md = (output_dir / "all_emails.md").read_text(encoding="utf-8")

    # Assert notes section does not contain duplicate cleaning notes
    notes_section_start = all_emails_md.find("## Cleaning notes")
    warnings_section_start = all_emails_md.find("## Warnings")
    assert notes_section_start != -1
    assert warnings_section_start != -1

    notes_text = all_emails_md[notes_section_start:warnings_section_start]
    
    # We want exactly one of each note, no duplicates!
    cid_note_count = notes_text.count("Removed 1 inline cid/image reference line(s).")
    sig_note_count = notes_text.count("Removed probable signature/footer block after sign-off marker.")

    assert cid_note_count == 1
    assert sig_note_count == 1

import csv
import zipfile
import base64
from pathlib import Path
from email_to_ai.pipeline import process_directory
from email_to_ai.utils import get_image_dimensions

# Standard EML template with attachment boundaries
EML_TEMPLATE_FEATURES = """From: sender@example.com
To: recipient@example.com
Subject: {subject}
Date: {date}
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

def test_image_dimension_utility():
    # 1. 1x1 PNG bytes
    png_data = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    width, height = get_image_dimensions(png_data)
    assert width == 1
    assert height == 1

    # 2. 1x1 GIF bytes
    gif_data = b"GIF89a\x01\x00\x01\x00\x80\x00\x00"
    width, height = get_image_dimensions(gif_data)
    assert width == 1
    assert height == 1

    # 3. Invalid data
    width, height = get_image_dimensions(b"random-bytes")
    assert width is None
    assert height is None


def test_feature_a_document_override(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Create an email with a PDF file marked disposition="inline" and having a Content-ID
    pdf_base64 = base64.b64encode(b"%PDF-1.4 ... some pdf content").decode("utf-8")
    email_content = EML_TEMPLATE_FEATURES.format(
        subject="Email with PDF",
        date="Mon, 26 May 2026 22:12:49 +0800",
        content_type="application/pdf",
        filename="report.pdf",
        disposition="inline",
        content_id_header="Content-ID: <report_pdf_cid>",
        base64_data=pdf_base64
    )
    (input_dir / "pdf_email.eml").write_text(email_content, encoding="utf-8")

    # Create another email with a PNG file marked disposition="inline".
    # We make this PNG large (> 3KB) and non-image payload to avoid triggering boilerplate rules.
    large_png_data = base64.b64encode(b"PNG header and fake data" * 200).decode("utf-8")
    png_email_content = EML_TEMPLATE_FEATURES.format(
        subject="Email with PNG",
        date="Mon, 26 May 2026 22:13:00 +0800",
        content_type="image/png",
        filename="photo.png",
        disposition="inline",
        content_id_header="Content-ID: <photo_png_cid>",
        base64_data=large_png_data
    )
    (input_dir / "png_email.eml").write_text(png_email_content, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # 1. Assert report.pdf was saved in attachments/ and NOT inline_assets/
    assert (output_dir / "attachments").exists()
    pdf_files = list((output_dir / "attachments").glob("*report.pdf"))
    assert len(pdf_files) == 1
    assert not list((output_dir / "inline_assets").glob("*report.pdf"))

    # 2. Assert photo.png was saved in inline_assets/ and NOT attachments/
    assert (output_dir / "inline_assets").exists()
    png_files = list((output_dir / "inline_assets").glob("*photo.png"))
    assert len(png_files) == 1
    assert not list((output_dir / "attachments").glob("*photo.png"))

    # 3. Verify manifest columns exist and classification matches
    manifest_path = output_dir / "attachment_manifest.csv"
    assert manifest_path.exists()
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = sorted(list(reader), key=lambda r: r["original_filename"])

    assert len(rows) == 2
    
    # Check PDF row
    pdf_row = rows[1]
    assert pdf_row["original_filename"] == "report.pdf"
    assert pdf_row["parser_is_inline"] == "true"
    assert pdf_row["final_is_inline"] == "false"
    assert pdf_row["asset_category"] == "attachment"
    assert pdf_row["ai_visible"] == "true"

    # Check PNG row
    png_row = rows[0]
    assert png_row["original_filename"] == "photo.png"
    assert png_row["parser_is_inline"] == "true"
    assert png_row["final_is_inline"] == "true"
    assert png_row["asset_category"] == "inline_asset"
    assert png_row["ai_visible"] == "true"


def test_feature_b_boilerplate_inline_suppression(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Email 1: A tiny social icon with facebook in filename, inline, size < 3KB (1x1 PNG)
    fb_png_base64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    email1 = EML_TEMPLATE_FEATURES.format(
        subject="Email 1",
        date="Mon, 26 May 2026 22:12:49 +0800",
        content_type="image/png",
        filename="facebook-icon.png",
        disposition="inline",
        content_id_header="Content-ID: <fb_cid>",
        base64_data=fb_png_base64
    )
    (input_dir / "email1.eml").write_text(email1, encoding="utf-8")

    # Email 2: A small regular image with no boilerplate terms, size > 3KB to avoid size triggers
    normal_png_base64 = base64.b64encode(b"Some unique diagram image payload" * 200).decode("utf-8")
    email2 = EML_TEMPLATE_FEATURES.format(
        subject="Email 2",
        date="Mon, 26 May 2026 22:13:00 +0800",
        content_type="image/png",
        filename="special-diagram.png",
        disposition="inline",
        content_id_header="Content-ID: <diagram_cid>",
        base64_data=normal_png_base64
    )
    (input_dir / "email2.eml").write_text(email2, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # Check physical presence - both have different hashes and should exist
    assert len(list((output_dir / "boilerplate_assets").glob("*facebook-icon.png"))) == 1
    assert len(list((output_dir / "inline_assets").glob("*special-diagram.png"))) == 1

    # Verify attachment manifest entries
    manifest_path = output_dir / "attachment_manifest.csv"
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = sorted(list(reader), key=lambda r: r["original_filename"])

    assert len(rows) == 2
    fb_row = rows[0]
    diag_row = rows[1]

    # Facebook row should be boilerplate
    assert fb_row["original_filename"] == "facebook-icon.png"
    assert fb_row["asset_category"] == "boilerplate_inline_asset"
    assert fb_row["ai_visible"] == "false"
    assert int(fb_row["boilerplate_score"]) >= 6
    assert fb_row["stored_relative_path"].startswith("boilerplate_assets/")

    # Regular diagram should NOT be boilerplate
    assert diag_row["original_filename"] == "special-diagram.png"
    assert diag_row["asset_category"] == "inline_asset"
    assert diag_row["ai_visible"] == "true"
    assert int(diag_row["boilerplate_score"]) < 6
    assert diag_row["stored_relative_path"].startswith("inline_assets/")

    # Verify all_emails.md has diagram but HIDES facebook
    all_emails_md = (output_dir / "all_emails.md").read_text(encoding="utf-8")
    assert "special-diagram.png" in all_emails_md
    assert "facebook-icon.png" not in all_emails_md


def test_feature_c_chunking_and_index(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    import email_to_ai.exporters.markdown_exporter as m_exp
    original_lines = m_exp.DEFAULT_CHUNK_LINES
    m_exp.DEFAULT_CHUNK_LINES = 15  # Extremely small line limit so that each email forms its own chunk

    try:
        # Create three small emails
        for i in range(1, 4):
            email_content = EML_TEMPLATE_FEATURES.format(
                subject=f"Email Subject Number {i}",
                date=f"Mon, 26 May 2026 22:12:0{i} +0800",
                content_type="text/plain",
                filename="dummy.txt",
                disposition="attachment",
                content_id_header="",
                base64_data="SGVsbG8gd29ybGQ="
            )
            (input_dir / f"email_{i}.eml").write_text(email_content, encoding="utf-8")

        process_directory(input_dir, output_dir, clear_output=True)

        # 1. Assert chunk directory exists and holds chunks
        chunks_dir = output_dir / "ai_chunks"
        assert chunks_dir.exists()
        chunk_files = sorted(list(chunks_dir.glob("all_emails_part_*.md")))
        assert len(chunk_files) >= 2  # Split across multiple chunk parts!

        # Check content of part 1
        part1_md = chunk_files[0].read_text(encoding="utf-8")
        assert "# Email Archive Export - Part 001" in part1_md
        assert "[Slim/Clean Archive Segment]" in part1_md

        # 2. Assert archive_index.md exists and contains expected layouts
        index_path = output_dir / "archive_index.md"
        assert index_path.exists()
        index_content = index_path.read_text(encoding="utf-8")
        assert "# Email Archive Index" in index_content
        assert "Total parsed emails" in index_content
        assert "Total parts/chunks" in index_content
        assert "Email Range" in index_content
        assert "Email Subject Number 1" in index_content
        assert "Email Subject Number 2" in index_content
        assert "Email Subject Number 3" in index_content

        # 3. Assert ZIP contains everything
        zip_path = output_dir / "email-to-ai-output.zip"
        assert zip_path.exists()
        with zipfile.ZipFile(zip_path, "r") as zf:
            namelist = zf.namelist()
            assert "archive_index.md" in namelist
            assert any(f.startswith("ai_chunks/all_emails_part_") for f in namelist)
            assert "all_emails.md" in namelist

    finally:
        # Restore original chunk lines
        m_exp.DEFAULT_CHUNK_LINES = original_lines

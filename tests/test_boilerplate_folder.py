import csv
import zipfile
import base64
from pathlib import Path
from email_to_ai.pipeline import process_directory

EML_TEMPLATE_BOILERPLATE = """From: sender@example.com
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

def test_boilerplate_assets_physical_separation(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # 1. Boilerplate asset: size < 3KB (1x1 pixel PNG), filename "facebook-icon.png", inline disposition
    # This will get size < 3KB (+3) and filename contains "facebook" (+3), total = 6 (boilerplate)
    fb_png_base64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    email1 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 1",
        content_type="image/png",
        filename="facebook-icon.png",
        disposition="inline",
        content_id_header="Content-ID: <fb_cid>",
        base64_data=fb_png_base64
    )
    (input_dir / "email1.eml").write_text(email1, encoding="utf-8")

    # 2. Meaningful asset: size > 3KB (large text payload), filename "meaningful.png", inline disposition
    # This will not match size (<3KB) or filename keywords. Score will be 0.
    large_png_data = base64.b64encode(b"PNG header and fake data" * 200).decode("utf-8")
    email2 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 2",
        content_type="image/png",
        filename="meaningful.png",
        disposition="inline",
        content_id_header="Content-ID: <meaningful_cid>",
        base64_data=large_png_data
    )
    (input_dir / "email2.eml").write_text(email2, encoding="utf-8")

    # 3. Document attachment: PDF document, marked inline (disposition=inline), but suffix .pdf
    # This triggers document override and remains in attachments/
    pdf_base64 = base64.b64encode(b"%PDF-1.4 ... some pdf content").decode("utf-8")
    email3 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 3",
        content_type="application/pdf",
        filename="report.pdf",
        disposition="inline",
        content_id_header="Content-ID: <report_pdf_cid>",
        base64_data=pdf_base64
    )
    (input_dir / "email3.eml").write_text(email3, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # Assert physical file locations
    # facebook-icon should be in boilerplate_assets/
    assert (output_dir / "boilerplate_assets").exists()
    fb_files = list((output_dir / "boilerplate_assets").glob("*facebook-icon.png"))
    assert len(fb_files) == 1
    # inline_assets should not contain facebook-icon
    assert not list((output_dir / "inline_assets").glob("*facebook-icon.png"))

    # meaningful.png should be in inline_assets/
    assert (output_dir / "inline_assets").exists()
    meaningful_files = list((output_dir / "inline_assets").glob("*meaningful.png"))
    assert len(meaningful_files) == 1
    # boilerplate_assets should not contain meaningful.png
    assert not list((output_dir / "boilerplate_assets").glob("*meaningful.png"))

    # report.pdf should be in attachments/
    assert (output_dir / "attachments").exists()
    pdf_files = list((output_dir / "attachments").glob("*report.pdf"))
    assert len(pdf_files) == 1

    # Assert asset_report.md exists and contains boilerplate assets list
    report_path = output_dir / "asset_report.md"
    assert report_path.exists()
    report_text = report_path.read_text(encoding="utf-8")
    assert "# Asset Processing Report" in report_text
    assert "Some repeated company logos" in report_text
    assert "- **Normal attachments**: 1" in report_text
    assert "- **Meaningful inline assets**: 1" in report_text
    assert "- **Boilerplate inline assets**: 1" in report_text
    assert "facebook-icon.png" in report_text
    assert "meaningful.png" in report_text
    assert "report.pdf" not in report_text # normal attachments should have a link/summary, not table listing

    # Assert attachment_manifest.csv contains updated fields and correct stored_relative_paths
    manifest_path = output_dir / "attachment_manifest.csv"
    assert manifest_path.exists()
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = sorted(list(reader), key=lambda r: r["original_filename"])

    assert len(rows) == 3
    # Headers check
    fieldnames = reader.fieldnames
    assert "visual_hash" in fieldnames
    assert "visual_group_id" in fieldnames
    assert "asset_note" in fieldnames

    # Check stored paths
    fb_row = rows[0]
    assert fb_row["original_filename"] == "facebook-icon.png"
    assert fb_row["stored_relative_path"].startswith("boilerplate_assets/")
    assert fb_row["asset_category"] == "boilerplate_inline_asset"
    assert fb_row["ai_visible"] == "false"

    meaningful_row = rows[1]
    assert meaningful_row["original_filename"] == "meaningful.png"
    assert meaningful_row["stored_relative_path"].startswith("inline_assets/")
    assert meaningful_row["asset_category"] == "inline_asset"
    assert meaningful_row["ai_visible"] == "true"

    pdf_row = rows[2]
    assert pdf_row["original_filename"] == "report.pdf"
    assert pdf_row["stored_relative_path"].startswith("attachments/")
    assert pdf_row["asset_category"] == "attachment"
    assert pdf_row["ai_visible"] == "true"

    # Assert ZIP contains new directories and files
    zip_path = output_dir / "email-to-ai-output.zip"
    assert zip_path.exists()
    with zipfile.ZipFile(zip_path, "r") as zf:
        namelist = zf.namelist()
        assert "asset_report.md" in namelist
        assert any(f.startswith("boilerplate_assets/") for f in namelist)


def test_mixed_classification_safety(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Shared image data (same content hash), size < 3KB (100x100 mock PNG to avoid dimension scoring)
    shared_png_base64 = "iVBORw0KGgoAAAANSUhEUgAAAGQAAABk"

    # Email 1: filename matches boilerplate terms ("facebook-icon.png") -> score >= 6
    email1 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 1",
        content_type="image/png",
        filename="facebook-icon.png",
        disposition="inline",
        content_id_header="Content-ID: <fb_cid>",
        base64_data=shared_png_base64
    )
    (input_dir / "email1.eml").write_text(email1, encoding="utf-8")

    # Email 2: filename does NOT match boilerplate terms ("important-chart.png") -> score < 6
    email2 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 2",
        content_type="image/png",
        filename="important-chart.png",
        disposition="inline",
        content_id_header="Content-ID: <chart_cid>",
        base64_data=shared_png_base64
    )
    (input_dir / "email2.eml").write_text(email2, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # Physical file check: It should stay in inline_assets/ because of mixed classification!
    assert (output_dir / "inline_assets").exists()
    # The file should be saved with the name of the first time it was seen (facebook-icon.png)
    inline_files = list((output_dir / "inline_assets").glob("*facebook-icon.png"))
    assert len(inline_files) == 1
    # And boilerplate_assets should be empty or not contain it
    assert not list((output_dir / "boilerplate_assets").glob("*"))

    # Manifest verification
    manifest_path = output_dir / "attachment_manifest.csv"
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = sorted(list(reader), key=lambda r: r["original_filename"])

    assert len(rows) == 2
    # Check that they both point to the inline_assets/ path
    row1 = rows[0]
    assert row1["original_filename"] == "facebook-icon.png"
    assert row1["stored_relative_path"].startswith("inline_assets/")
    assert row1["asset_category"] == "boilerplate_inline_asset"
    assert row1["asset_note"] == "mixed classification; physical file kept in inline_assets"

    row2 = rows[1]
    assert row2["original_filename"] == "important-chart.png"
    assert row2["stored_relative_path"].startswith("inline_assets/")
    assert row2["asset_category"] == "inline_asset"
    assert row2["asset_note"] == "mixed classification; physical file kept in inline_assets"


def test_repeated_brand_logo_group_upgrade(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # 100x100 PNG base64
    logo_base64 = "iVBORw0KGgoAAAANSUhEUgAAAGQAAABk"

    # Email 1: facebook-icon.png -> score >= 6 individually (boilerplate_inline_asset)
    email1 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 1",
        content_type="image/png",
        filename="facebook-icon.png",
        disposition="inline",
        content_id_header="Content-ID: <fb_cid>",
        base64_data=logo_base64
    )
    (input_dir / "email1.eml").write_text(email1, encoding="utf-8")

    # Email 2: generic-image.png -> score < 6 individually (inline_asset)
    email2 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 2",
        content_type="image/png",
        filename="generic-image.png",
        disposition="inline",
        content_id_header="Content-ID: <gen_cid>",
        base64_data=logo_base64
    )
    (input_dir / "email2.eml").write_text(email2, encoding="utf-8")

    # Email 3: another-generic.png -> score < 6 individually (inline_asset)
    email3 = EML_TEMPLATE_BOILERPLATE.format(
        subject="Email 3",
        content_type="image/png",
        filename="another-generic.png",
        disposition="inline",
        content_id_header="Content-ID: <another_cid>",
        base64_data=logo_base64
    )
    (input_dir / "email3.eml").write_text(email3, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # Whole group should be upgraded to boilerplate_inline_asset and moved to boilerplate_assets/
    assert (output_dir / "boilerplate_assets").exists()
    brand_files = list((output_dir / "boilerplate_assets").glob("*facebook-icon.png"))
    assert len(brand_files) == 1

    # Check manifest relative path and category
    manifest_path = output_dir / "attachment_manifest.csv"
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = sorted(list(reader), key=lambda r: r["original_filename"])

    assert len(rows) == 3
    for row in rows:
        assert row["stored_relative_path"].startswith("boilerplate_assets/")
        assert row["asset_category"] == "boilerplate_inline_asset"
        assert "group-level repeated brand" in row["asset_note"]

    # Verify report lists it in Repeated Brand table
    report_path = output_dir / "asset_report.md"
    assert report_path.exists()
    report_text = report_path.read_text(encoding="utf-8")
    assert "## Repeated Brand/Logo-like Assets Table" in report_text
    assert "facebook-icon.png" in report_text
    assert "100x100" in report_text


def test_large_repeated_photo_remains_meaningful(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # 600x400 PNG + large payload (> 150KB)
    large_photo_base64 = "iVBORw0KGgoAAAANSUhEUgAAAlgAAAGQ" + base64.b64encode(b"A" * 200000).decode('utf-8')

    # Repeated across 3 emails, named like a camera photo
    for i in range(1, 4):
        email = EML_TEMPLATE_BOILERPLATE.format(
            subject=f"Email {i}",
            content_type="image/png",
            filename=f"IMG_000{i}.png",
            disposition="inline",
            content_id_header=f"Content-ID: <img_cid_{i}>",
            base64_data=large_photo_base64
        )
        (input_dir / f"email{i}.eml").write_text(email, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # Should NOT be moved to boilerplate_assets/ (photo guardrail triggered)
    assert not (output_dir / "boilerplate_assets").exists()
    assert (output_dir / "inline_assets").exists()
    photo_files = list((output_dir / "inline_assets").glob("*IMG_0001.png"))
    assert len(photo_files) == 1

    # Check manifest categories are inline_asset
    manifest_path = output_dir / "attachment_manifest.csv"
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 3
    for row in rows:
        assert row["stored_relative_path"].startswith("inline_assets/")
        assert row["asset_category"] == "inline_asset"


def test_documents_remain_attachments_brand(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    pdf_base64 = base64.b64encode(b"%PDF-1.4 ... some pdf content").decode("utf-8")

    # PDF repeated across 3 emails
    for i in range(1, 4):
        email = EML_TEMPLATE_BOILERPLATE.format(
            subject=f"Email {i}",
            content_type="application/pdf",
            filename="invoice.pdf",
            disposition="inline",
            content_id_header=f"Content-ID: <pdf_cid_{i}>",
            base64_data=pdf_base64
        )
        (input_dir / f"email{i}.eml").write_text(email, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    # PDF should remain in attachments/
    assert (output_dir / "attachments").exists()
    assert not (output_dir / "boilerplate_assets").exists()
    pdf_files = list((output_dir / "attachments").glob("*invoice.pdf"))
    assert len(pdf_files) == 1


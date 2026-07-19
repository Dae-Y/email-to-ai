import shutil
from pathlib import Path

from email_to_ai.attachments import AttachmentStore
from email_to_ai.exporters import export_markdown_bundle, make_output_zip
from email_to_ai.models import ProcessingError
from email_to_ai.parsers import get_parser_for_file
from email_to_ai.utils import get_image_dimensions
from email_to_ai.asset_classification import finalize_repeated_brand_classification
from email_to_ai.progress import ProgressCallback, ProgressEvent


SUPPORTED_EXTENSIONS = {".msg", ".eml"}


def finalize_attachment_classification(emails):
    # 1. Count occurrences of each hash across all emails
    hash_counts = {}
    for email in emails:
        for attachment in email.attachments:
            h = attachment.content_hash
            if h:
                hash_counts[h] = hash_counts.get(h, 0) + 1

    # 2. Score inline assets
    boilerplate_terms = {
        "image001", "image002", "image003", "logo", "icon",
        "facebook", "instagram", "linkedin", "youtube", "twitter",
        "x-logo", "mailtrack", "pixel"
    }
    
    tracking_domains = {
        "facebook.com", "instagram.com", "linkedin.com", "youtube.com",
        "twitter.com", "x.com", "mailtrack.io"
    }

    for email in emails:
        for attachment in email.attachments:
            # Sane category updates for document-like files or explicitly non-inline attachments
            if not attachment.is_inline:
                attachment.asset_category = "attachment"
                attachment.ai_visible = True
                attachment.boilerplate_score = 0
                attachment.boilerplate_reasons = []
                attachment.final_is_inline = False
                continue

            # Inline asset classification
            score = 0
            reasons = []

            # Signal 1: size < 3KB
            if attachment.size_bytes < 3072:
                score += 3
                reasons.append(f"File size {attachment.size_bytes} B < 3KB (+3)")

            # Signal 2: filename matches boilerplate terms
            lower_name = attachment.original_filename.lower()
            matched_terms = [term for term in boilerplate_terms if term in lower_name]
            if matched_terms:
                score += 3
                reasons.append(f"Filename contains terms: {', '.join(matched_terms)} (+3)")

            # Retrieve dimensions (dependency-free)
            width, height = None, None
            if Path(attachment.stored_path).exists():
                try:
                    img_bytes = Path(attachment.stored_path).read_bytes()
                    width, height = get_image_dimensions(img_bytes)
                except Exception:
                    pass

            # Signal 3: Image dimensions very small (width <= 64 and height <= 64)
            if width is not None and height is not None:
                if width <= 64 and height <= 64:
                    score += 3
                    reasons.append(f"Image dimensions {width}x{height} <= 64x64 (+3)")

            # Signal 4: Source URL/domain/Content-ID matches social/tracking domains
            lower_cid = attachment.content_id.lower()
            matched_domains = [d for d in tracking_domains if d in lower_cid]
            if matched_domains:
                score += 3
                reasons.append(f"Content ID references domain: {', '.join(matched_domains)} (+3)")
            elif any(term in lower_cid for term in boilerplate_terms):
                score += 3
                reasons.append("Content ID contains boilerplate terms (+3)")

            # Signal 5: Tracking pixel (width <= 5 and height <= 5)
            if width is not None and height is not None:
                if width <= 5 and height <= 5:
                    score += 3
                    reasons.append(f"Image dimensions {width}x{height} <= 5x5 resemble tracking pixel (+3)")

            # Signal 6: Repeated across multiple emails
            h_count = hash_counts.get(attachment.content_hash, 0)
            if h_count >= 2:
                score += 2
                reasons.append(f"Repeated across {h_count} emails (+2)")

            attachment.boilerplate_score = score
            attachment.boilerplate_reasons = reasons

            # Score Threshold
            if score >= 6:
                attachment.asset_category = "boilerplate_inline_asset"
                attachment.ai_visible = False
            else:
                attachment.asset_category = "inline_asset"
                attachment.ai_visible = True

            attachment.final_is_inline = True


def relocate_boilerplate_assets(emails, output_dir: Path):
    hash_groups = {}
    for email in emails:
        for attachment in email.attachments:
            h = attachment.content_hash
            if not h:
                continue
            if h not in hash_groups:
                hash_groups[h] = []
            hash_groups[h].append(attachment)

    for h, group_attachments in hash_groups.items():
        if not group_attachments:
            continue

        ref = group_attachments[0]
        current_path = Path(ref.stored_path)
        categories = {att.asset_category for att in group_attachments}

        # Decide target folder name
        if "attachment" in categories:
            target_dir_name = "attachments"
        elif "inline_asset" in categories and "boilerplate_inline_asset" in categories:
            target_dir_name = "inline_assets"
            for att in group_attachments:
                att.asset_note = "mixed classification; physical file kept in inline_assets"
        elif "boilerplate_inline_asset" in categories:
            target_dir_name = "boilerplate_assets"
        elif "inline_asset" in categories:
            target_dir_name = "inline_assets"
        else:
            # Fallback based on reference category
            target_dir_name = "attachments" if ref.asset_category == "attachment" else "inline_assets"

        target_dir = output_dir / target_dir_name
        dest_path = target_dir / ref.stored_filename

        # Move physical file if needed and if it actually exists
        if current_path.exists() and current_path.resolve() != dest_path.resolve():
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(current_path, dest_path)

        # Update references for ALL attachments in the hash group
        for att in group_attachments:
            att.stored_path = str(dest_path)
            att.stored_relative_path = f"{target_dir_name}/{att.stored_filename}"

    # Clean up empty directories
    for dir_name in ["inline_assets", "attachments", "boilerplate_assets"]:
        d = output_dir / dir_name
        if d.exists() and d.is_dir() and not any(d.iterdir()):
            try:
                d.rmdir()
            except OSError:
                pass


def process_directory(
    input_dir: Path,
    output_dir: Path,
    clear_output=False,
    progress: ProgressCallback | None = None,
):
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)

    if progress:
        progress(ProgressEvent(stage="discovering", message="Discovering email files…"))

    if not input_dir.exists():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)

    if clear_output:
        clear_output_dir(output_dir)

    attachment_store = AttachmentStore(output_dir)

    files = []
    for path in input_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append(path)

    files = sorted(files, key=lambda path: str(path).lower())
    total = len(files)

    if progress:
        progress(ProgressEvent(
            stage="parsing",
            current=0,
            total=total,
            message="Preparing to parse emails…"
        ))

    parsed_emails = []
    errors = []

    for idx, file_path in enumerate(files, 1):
        try:
            parser = get_parser_for_file(file_path)
            parsed_email = parser.parse(file_path=file_path, attachment_store=attachment_store)
            parsed_emails.append(parsed_email)
        except Exception as exc:
            errors.append(
                ProcessingError(
                    source_path=str(file_path),
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
            )
        if progress:
            try:
                rel_path = str(file_path.relative_to(input_dir))
            except ValueError:
                rel_path = file_path.name
            progress(ProgressEvent(
                stage="parsing",
                current=idx,
                total=total,
                filename=rel_path,
                message=f"Parsing email {idx} of {total}"
            ))

    # Classify attachments across all emails now that we have the full batch!
    finalize_attachment_classification(parsed_emails)

    # Classify repeated brand/logo assets across all emails
    finalize_repeated_brand_classification(parsed_emails)

    # Relocate physical files based on final classifications and update metadata
    relocate_boilerplate_assets(parsed_emails, output_dir)

    if progress:
        progress(ProgressEvent(stage="exporting", message="Creating AI-ready files…"))

    export_markdown_bundle(parsed_emails, errors, output_dir)

    if progress:
        progress(ProgressEvent(stage="packaging", message="Creating ZIP package…"))

    zip_path = make_output_zip(output_dir)

    if progress:
        progress(ProgressEvent(
            stage="complete",
            current=total,
            total=total,
            message="Conversion complete"
        ))

    return {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "files_found": len(files),
        "emails_parsed": len(parsed_emails),
        "errors": len(errors),
        "attachments": sum(len(email.attachments) for email in parsed_emails),
        "zip_path": str(zip_path),
    }


def clear_output_dir(output_dir: Path):
    for child in output_dir.iterdir():
        if child.name == ".gitkeep":
            continue

        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()

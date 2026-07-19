import hashlib
from pathlib import Path
from email_to_ai.models import EmailAttachment
from email_to_ai.utils import slugify


class AttachmentStore:
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.attachments_dir = output_dir / "attachments"
        self.inline_assets_dir = output_dir / "inline_assets"
        self.hash_to_path = {}

    def save_bytes(
        self,
        data: bytes,
        original_filename: str,
        source_stem: str,
        index: int,
        content_type: str = "",
        is_inline: bool = False,
        content_id: str = "",
    ) -> EmailAttachment:
        # Compute sha256
        sha256 = hashlib.sha256(data).hexdigest()
        sha12 = sha256[:12]

        # Feature A: Override for document-like extensions
        doc_extensions = {
            ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
            ".csv", ".txt", ".rtf", ".odt", ".ods", ".odp"
        }
        suffix = Path(original_filename).suffix.lower()
        
        parser_is_inline = is_inline
        final_is_inline = is_inline
        
        if suffix in doc_extensions:
            final_is_inline = False

        # Choose directory
        target_dir = self.inline_assets_dir if final_is_inline else self.attachments_dir

        # Make safe filename
        safe_name = slugify(original_filename, default=f"attachment_{index}", max_len=120)
        stored_filename = f"{sha12}_{safe_name}"

        # If file with same hash already exists, do not write bytes again
        if sha256 not in self.hash_to_path:
            target_dir.mkdir(parents=True, exist_ok=True)
            output_path = target_dir / stored_filename
            output_path.write_bytes(data)
            self.hash_to_path[sha256] = output_path

        actual_path = self.hash_to_path[sha256]
        stored_relative_path = f"{actual_path.parent.name}/{actual_path.name}"

        return EmailAttachment(
            original_filename=original_filename,
            stored_filename=actual_path.name,
            stored_path=str(actual_path),
            content_type=content_type,
            size_bytes=len(data),
            is_inline=final_is_inline,
            content_id=content_id,
            content_hash=sha256,
            stored_relative_path=stored_relative_path,
            asset_category="attachment" if not final_is_inline else "inline_asset",
            ai_visible=True,
            parser_is_inline=parser_is_inline,
            final_is_inline=final_is_inline,
        )

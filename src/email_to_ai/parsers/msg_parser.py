from pathlib import Path

import extract_msg

from email_to_ai.cleaners import clean_email_body, html_to_markdown
from email_to_ai.models import EmailAttachment, ParsedEmail
from email_to_ai.parsers.base import BaseEmailParser
from email_to_ai.utils import (
    decode_maybe_bytes,
    normalize_date,
    short_single_line,
    strip_control_chars,
)


class MsgParser(BaseEmailParser):
    def parse(self, file_path: Path, attachment_store):
        msg = extract_msg.Message(str(file_path))

        try:
            date_raw, date_iso = normalize_date(getattr(msg, "date", ""))

            parsed = ParsedEmail(
                source_path=str(file_path),
                source_name=strip_control_chars(file_path.name),
                file_type="msg",
                subject=short_single_line(getattr(msg, "subject", "") or ""),
                sender=short_single_line(getattr(msg, "sender", "") or ""),
                to=short_single_line(getattr(msg, "to", "") or ""),
                cc=short_single_line(getattr(msg, "cc", "") or ""),
                bcc=short_single_line(getattr(msg, "bcc", "") or ""),
                date_raw=date_raw,
                date_iso=date_iso,
            )

            body = decode_maybe_bytes(getattr(msg, "body", "") or "")
            html_body = decode_maybe_bytes(getattr(msg, "htmlBody", "") or "")

            if body.strip():
                cleaned = clean_email_body(body, sender=parsed.sender)
                parsed.body_format = "plain"
            elif html_body.strip():
                raw_body = html_to_markdown(html_body)
                cleaned = clean_email_body(raw_body, sender=parsed.sender)
                parsed.body_format = "html-to-markdown"
            else:
                cleaned = clean_email_body("", sender=parsed.sender)
                parsed.warnings.append("No readable body found.")

            parsed.body_raw = cleaned.raw_text
            parsed.body_clean = cleaned.clean_text
            parsed.body_text = cleaned.clean_text
            parsed.removed_signature = cleaned.removed_signature
            parsed.removed_inline_refs = cleaned.removed_inline_refs
            parsed.cleaning_notes.extend(cleaned.notes)

            for index, attachment_obj in enumerate(getattr(msg, "attachments", []) or [], start=1):
                attachment = self._save_attachment(
                    attachment_obj=attachment_obj,
                    attachment_store=attachment_store,
                    source_stem=file_path.stem,
                    index=index,
                )

                if attachment:
                    parsed.attachments.append(attachment)
                else:
                    parsed.warnings.append(f"Attachment #{index} could not be saved.")

            return parsed

        finally:
            try:
                msg.close()
            except Exception:
                pass

    def _save_attachment(self, attachment_obj, attachment_store, source_stem: str, index: int):
        original_filename = (
            getattr(attachment_obj, "longFilename", None)
            or getattr(attachment_obj, "shortFilename", None)
            or getattr(attachment_obj, "name", None)
            or f"attachment_{index}"
        )

        original_filename = strip_control_chars(original_filename)

        content_id = (
            getattr(attachment_obj, "cid", None)
            or getattr(attachment_obj, "contentId", None)
            or getattr(attachment_obj, "content_id", None)
            or ""
        )
        content_id = strip_control_chars(content_id).strip("<>")

        is_inline = False
        if content_id:
            is_inline = True
        else:
            # conservative fallback for Outlook inline assets
            import fnmatch
            lower_filename = original_filename.lower()
            is_outlook_asset = fnmatch.fnmatch(lower_filename, "outlook-*") or fnmatch.fnmatch(lower_filename, "image*")
            has_image_ext = any(lower_filename.endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff"])
            if is_outlook_asset and has_image_ext:
                is_inline = True

        data = getattr(attachment_obj, "data", None)

        if isinstance(data, str):
            data = data.encode("utf-8", errors="replace")

        if isinstance(data, bytes):
            return attachment_store.save_bytes(
                data=data,
                original_filename=original_filename,
                source_stem=source_stem,
                index=index,
                content_type="",
                is_inline=is_inline,
                content_id=content_id,
            )

        return None

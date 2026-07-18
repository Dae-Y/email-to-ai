from email import policy
from email.parser import BytesParser
from pathlib import Path

from email_to_ai.cleaners import clean_email_body, html_to_markdown
from email_to_ai.models import EmailAttachment, ParsedEmail
from email_to_ai.parsers.base import BaseEmailParser
from email_to_ai.utils import normalize_date, short_single_line, strip_control_chars


class EmlParser(BaseEmailParser):
    def parse(self, file_path: Path, attachment_store):
        with file_path.open("rb") as handle:
            message = BytesParser(policy=policy.default).parse(handle)

        date_raw, date_iso = normalize_date(message.get("date", ""))

        parsed = ParsedEmail(
            source_path=str(file_path),
            source_name=strip_control_chars(file_path.name),
            file_type="eml",
            subject=short_single_line(message.get("subject", "")),
            sender=short_single_line(message.get("from", "")),
            to=short_single_line(message.get("to", "")),
            cc=short_single_line(message.get("cc", "")),
            bcc=short_single_line(message.get("bcc", "")),
            date_raw=date_raw,
            date_iso=date_iso,
        )

        plain_parts = []
        html_parts = []

        for part in message.walk():
            if part.is_multipart():
                continue

            filename = part.get_filename()
            disposition = part.get_content_disposition()
            content_type = part.get_content_type()
            content_id = part.get("Content-ID", "") or ""

            is_attachment = disposition in ["attachment", "inline"] or filename is not None

            if is_attachment:
                clean_content_id = strip_control_chars(content_id).strip("<>")
                attachment = self._save_attachment(
                    part=part,
                    attachment_store=attachment_store,
                    source_stem=file_path.stem,
                    index=len(parsed.attachments) + 1,
                    is_inline=(disposition == "inline" or bool(clean_content_id)),
                    content_id=clean_content_id,
                )

                if attachment:
                    parsed.attachments.append(attachment)
                else:
                    parsed.warnings.append(f"Could not save attachment: {filename or 'unnamed'}")

                continue

            if content_type == "text/plain":
                try:
                    plain_parts.append(str(part.get_content()))
                except Exception as exc:
                    parsed.warnings.append(f"Could not decode text/plain part: {exc}")

            elif content_type == "text/html":
                try:
                    html_parts.append(str(part.get_content()))
                except Exception as exc:
                    parsed.warnings.append(f"Could not decode text/html part: {exc}")

        if plain_parts:
            raw_body = "\n\n".join(plain_parts)
            cleaned = clean_email_body(raw_body, sender=parsed.sender)
            parsed.body_format = "plain"
        elif html_parts:
            raw_body = html_to_markdown("\n\n".join(html_parts))
            cleaned = clean_email_body(raw_body, sender=parsed.sender)
            parsed.body_format = "html-to-markdown"
        else:
            cleaned = clean_email_body("", sender=parsed.sender)
            parsed.warnings.append("No readable text/plain or text/html body found.")

        parsed.body_raw = cleaned.raw_text
        parsed.body_clean = cleaned.clean_text
        parsed.body_text = cleaned.clean_text
        parsed.removed_signature = cleaned.removed_signature
        parsed.removed_inline_refs = cleaned.removed_inline_refs
        parsed.cleaning_notes.extend(cleaned.notes)

        return parsed

    def _save_attachment(
        self,
        part,
        attachment_store,
        source_stem: str,
        index: int,
        is_inline=False,
        content_id="",
    ):
        original_filename = strip_control_chars(part.get_filename() or f"attachment_{index}")
        payload = part.get_payload(decode=True)
        if payload is None:
            return None

        content_type = part.get_content_type() or ""

        return attachment_store.save_bytes(
            data=payload,
            original_filename=original_filename,
            source_stem=source_stem,
            index=index,
            content_type=content_type,
            is_inline=is_inline,
            content_id=content_id,
        )

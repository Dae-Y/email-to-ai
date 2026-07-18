import re
from dataclasses import dataclass
import html2text
from email_to_ai.cleaners.rules import CleanerRuleSet, SignatureScoringConfig
from email_to_ai.utils import strip_control_chars

@dataclass
class CleanedBody:
    raw_text: str
    clean_text: str
    removed_signature: str = ""
    removed_inline_refs: int = 0
    notes: list[str] = None

    def __post_init__(self):
        if self.notes is None:
            self.notes = []

CID_PATTERNS = [
    r"^\s*\[?cid:[^\]\s)]+\]?\s*$",
    r"<img[^>]+src=[\"']cid:[^\"']+[\"'][^>]*>",
]

def html_to_markdown(html):
    if not html:
        return ""

    converter = html2text.HTML2Text()
    converter.ignore_links = False
    converter.ignore_images = False
    converter.body_width = 0
    converter.single_line_break = True
    return converter.handle(html)

def normalize_body_text(text):
    if not text:
        return ""

    text = strip_control_chars(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines).strip()
    text = re.sub(r"\n{4,}", "\n\n\n", text)

    return text.strip()

def line_has_cid_reference(line):
    stripped = line.strip()

    for pattern in CID_PATTERNS:
        if re.search(pattern, stripped, flags=re.IGNORECASE):
            return True

    return False

def remove_cid_reference_lines(text):
    lines = text.splitlines()
    kept_lines = []
    removed_count = 0

    for line in lines:
        if line_has_cid_reference(line):
            removed_count += 1
            continue

        kept_lines.append(line)

    cleaned = "\n".join(kept_lines)
    cleaned = re.sub(r"\n{4,}", "\n\n\n", cleaned).strip()

    return cleaned, removed_count

def clean_email_body(
    text,
    remove_footer=True,
    sender=None,
    rule_set: CleanerRuleSet = None,
    config: SignatureScoringConfig = None,
):
    raw_text = normalize_body_text(text)
    working_text, removed_inline_refs = remove_cid_reference_lines(raw_text)

    notes = []

    if removed_inline_refs:
        notes.append(f"Removed {removed_inline_refs} inline cid/image reference line(s).")

    removed_signature = ""

    if remove_footer:
        lines = working_text.splitlines()
        if lines:
            from email_to_ai.cleaners.signature_detector import detect_and_remove_signature

            kept_lines, removed_lines, signature_notes = detect_and_remove_signature(
                lines, sender=sender, rule_set=rule_set, config=config
            )
            working_text = "\n".join(kept_lines).strip()
            removed_signature = "\n".join(removed_lines).strip()

            working_text = re.sub(r"\n{4,}", "\n\n\n", working_text).strip()
            removed_signature = re.sub(r"\n{4,}", "\n\n\n", removed_signature).strip()

            notes.extend(signature_notes)

    clean_text = normalize_body_text(working_text)

    return CleanedBody(
        raw_text=raw_text,
        clean_text=clean_text,
        removed_signature=removed_signature,
        removed_inline_refs=removed_inline_refs,
        notes=notes,
    )

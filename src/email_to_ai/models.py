from dataclasses import dataclass, field


@dataclass
class EmailAttachment:
    original_filename: str
    stored_filename: str
    stored_path: str
    content_type: str = ""
    size_bytes: int = 0
    is_inline: bool = False
    content_id: str = ""
    content_hash: str = ""
    stored_relative_path: str = ""
    asset_category: str = "attachment"
    ai_visible: bool = True
    boilerplate_score: int = 0
    boilerplate_reasons: list[str] = field(default_factory=list)
    parser_is_inline: bool = False
    final_is_inline: bool = False
    visual_hash: str = ""
    visual_group_id: str = ""
    asset_note: str = ""


@dataclass
class ParsedEmail:
    source_path: str
    source_name: str
    file_type: str

    subject: str = ""
    sender: str = ""
    to: str = ""
    cc: str = ""
    bcc: str = ""

    date_raw: str = ""
    date_iso: str = ""

    body_text: str = ""
    body_clean: str = ""
    body_raw: str = ""
    body_format: str = "plain"

    attachments: list[EmailAttachment] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    cleaning_notes: list[str] = field(default_factory=list)

    removed_signature: str = ""
    removed_inline_refs: int = 0


@dataclass
class ProcessingError:
    source_path: str
    error_type: str
    message: str

from pathlib import Path

from email_to_ai.parsers.eml_parser import EmlParser
from email_to_ai.parsers.msg_parser import MsgParser


def get_parser_for_file(file_path: Path):
    suffix = file_path.suffix.lower()

    if suffix == ".eml":
        return EmlParser()

    if suffix == ".msg":
        return MsgParser()

    raise ValueError(f"Unsupported file type: {file_path.suffix}")

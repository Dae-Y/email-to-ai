import re
import unicodedata
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from dateutil import parser as date_parser


CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def strip_control_chars(value):
    if value is None:
        return ""

    text = str(value)
    text = CONTROL_CHARS_RE.sub("", text)
    return text


def slugify(value, default="untitled", max_len=100):
    value = strip_control_chars(value)
    value = unicodedata.normalize("NFKC", value).strip()
    value = re.sub(r"[^\w\s.\-()\[\]]+", "_", value, flags=re.UNICODE)
    value = re.sub(r"\s+", "_", value)
    value = value.strip("._- ")

    if not value:
        value = default

    return value[:max_len]





def normalize_date(value):
    if value is None:
        return "", ""

    if isinstance(value, datetime):
        raw = strip_control_chars(str(value))
        return raw, value.isoformat()

    raw = strip_control_chars(str(value)).strip()
    if not raw:
        return "", ""

    try:
        dt = parsedate_to_datetime(raw)
        return raw, dt.isoformat()
    except Exception:
        pass

    try:
        dt = date_parser.parse(raw)
        return raw, dt.isoformat()
    except Exception:
        return raw, ""


def decode_maybe_bytes(value):
    if value is None:
        return ""

    if isinstance(value, str):
        return strip_control_chars(value)

    if isinstance(value, bytes):
        for encoding in ["utf-8", "utf-16", "cp949", "euc-kr", "latin-1"]:
            try:
                return strip_control_chars(value.decode(encoding))
            except UnicodeDecodeError:
                pass

        return strip_control_chars(value.decode("utf-8", errors="replace"))

    return strip_control_chars(str(value))


def short_single_line(value, max_len=180):
    value = strip_control_chars(value)
    value = value.replace("\r", " ").replace("\n", " ").strip()
    value = re.sub(r"\s+", " ", value)

    if len(value) > max_len:
        return value[: max_len - 3] + "..."

    return value


def get_image_dimensions(data: bytes) -> tuple[int | None, int | None]:
    """
    Extracts (width, height) of PNG, JPEG, and GIF images from raw bytes.
    Returns (None, None) if parsing fails or formatting is not supported.
    """
    try:
        # 1. PNG Check
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            if len(data) >= 24:
                width = int.from_bytes(data[16:20], "big")
                height = int.from_bytes(data[20:24], "big")
                return width, height

        # 2. GIF Check
        elif data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
            if len(data) >= 10:
                width = int.from_bytes(data[6:8], "little")
                height = int.from_bytes(data[8:10], "little")
                return width, height

        # 3. JPEG Check
        elif data.startswith(b"\xff\xd8"):
            i = 2
            while i < len(data) - 4:
                if data[i] == 0xFF:
                    marker = data[i+1]
                    # SOF markers: 0xC0 to 0xC3, 0xC5 to 0xC7, 0xC9 to 0xCB, 0xCD to 0xCF
                    if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        if len(data) >= i + 9:
                            height = int.from_bytes(data[i+5:i+7], "big")
                            width = int.from_bytes(data[i+7:i+9], "big")
                            return width, height
                        return None, None
                    else:
                        length = int.from_bytes(data[i+2:i+4], "big")
                        i += 2 + length
                else:
                    i += 1
    except Exception:
        pass
    return None, None

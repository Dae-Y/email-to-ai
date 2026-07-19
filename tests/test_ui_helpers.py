import pytest
from pathlib import Path
from email_to_ai.exporters.markdown_exporter import write_ai_upload_guide
from email_to_ai.ui.upload_helpers import (
    is_supported_file,
    sanitize_relative_path,
    filter_and_save_files,
    read_conversion_outputs,
    is_supported_email_file,
    get_file_extension_counts,
    format_bytes,
    build_preflight_scan,
    list_ignored_files,
    read_output_summary,
)

class MockUploadedFile:
    def __init__(self, name: str, content: bytes):
        self.name = name
        self.content = content
        self.size = len(content)
        
    def read(self):
        return self.content

def test_ai_upload_guide_generation(tmp_path: Path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    write_ai_upload_guide(output_dir)

    guide_path = output_dir / "AI_UPLOAD_GUIDE.md"
    assert guide_path.exists()

    content = guide_path.read_text(encoding="utf-8")
    
    # Check key files lists
    assert "archive_index.md" in content
    assert "ai_chunks/" in content
    assert "manifest.csv" in content
    assert "attachment_manifest.csv" in content
    assert "sender_profiles.md" in content

    # Check copy-paste prompt parts
    assert "I uploaded an email archive prepared by email-to-ai." in content
    assert "What is this email archive mainly about?" in content
    assert "Create a chronological timeline of what happened." in content

def test_is_supported_file():
    assert is_supported_file("test.msg")
    assert is_supported_file("test.eml")
    assert is_supported_file("TEST.MSG")
    assert not is_supported_file("test.txt")
    assert not is_supported_file("test.zip")

def test_sanitize_relative_path():
    assert sanitize_relative_path("test.msg") == Path("test.msg")
    assert sanitize_relative_path("sub/folder/test.msg") == Path("sub/folder/test.msg")
    assert sanitize_relative_path("sub\\folder\\test.msg") == Path("sub/folder/test.msg")
    assert sanitize_relative_path("../../test.msg") == Path("test.msg")
    assert sanitize_relative_path("C:\\test.msg") == Path("C/test.msg")
    
    with pytest.raises(ValueError):
        sanitize_relative_path("../..")

def test_filter_and_save_files(tmp_path: Path):
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    
    files = [
        MockUploadedFile("a.msg", b"msg_data"),
        MockUploadedFile("b.eml", b"eml_data"),
        MockUploadedFile("sub/c.msg", b"sub_data"),
        MockUploadedFile("d.txt", b"txt_data"),
        MockUploadedFile("../../traversal.msg", b"traversal_data"),
    ]
    
    stats = filter_and_save_files(files, target_dir)
    assert stats["saved_count"] == 4
    assert stats["ignored_count"] == 1
    
    assert (target_dir / "a.msg").read_bytes() == b"msg_data"
    assert (target_dir / "b.eml").read_bytes() == b"eml_data"
    assert (target_dir / "sub/c.msg").read_bytes() == b"sub_data"
    assert (target_dir / "traversal.msg").read_bytes() == b"traversal_data"
    assert not (target_dir / "d.txt").exists()

def test_read_conversion_outputs(tmp_path: Path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    
    zip_path = tmp_path / "test.zip"
    zip_path.write_bytes(b"zip_data")
    
    guide_path = output_dir / "AI_UPLOAD_GUIDE.md"
    guide_path.write_text("guide_data", encoding="utf-8")
    
    data = read_conversion_outputs(output_dir, zip_path)
    assert data["zip_bytes"] == b"zip_data"
    assert data["guide_text"] == "guide_data"

def test_is_supported_email_file():
    assert is_supported_email_file("test.msg")
    assert is_supported_email_file("TEST.EML")
    assert not is_supported_email_file("test.txt")
    assert not is_supported_email_file("")

def test_get_file_extension_counts():
    files = [
        MockUploadedFile("a.msg", b"1"),
        MockUploadedFile("b.MSG", b"2"),
        MockUploadedFile("c.eml", b"3"),
        MockUploadedFile("d.pdf", b"4"),
    ]
    counts = get_file_extension_counts(files)
    assert counts[".msg"] == 2
    assert counts[".eml"] == 1
    assert counts[".pdf"] == 1

def test_format_bytes():
    assert format_bytes(-10) == "0 Bytes"
    assert format_bytes(0) == "0 Bytes"
    assert format_bytes(512) == "512 Bytes"
    assert format_bytes(1024) == "1.0 KB"
    assert format_bytes(1536) == "1.5 KB"
    assert format_bytes(1024 * 1024) == "1.0 MB"
    assert format_bytes(int(18.6 * 1024 * 1024)) == "18.6 MB"

def test_build_preflight_scan():
    files = [
        MockUploadedFile("a.msg", b"1" * 100),
        MockUploadedFile("b.EML", b"2" * 200),
        MockUploadedFile("c.txt", b"3" * 50),
        MockUploadedFile("d.gitkeep", b""),
    ]
    scan = build_preflight_scan(files)
    assert scan["total_files"] == 4
    assert scan["supported_count"] == 2
    assert scan["unsupported_count"] == 2
    assert scan["msg_count"] == 1
    assert scan["eml_count"] == 1
    assert scan["total_supported_size"] == 300
    assert scan["largest_supported_size"] == 200
    assert "c.txt" in scan["ignored_files"]
    assert "d.gitkeep" in scan["ignored_files"]

def test_list_ignored_files():
    files = [
        MockUploadedFile("a.msg", b""),
        MockUploadedFile("b.txt", b""),
        MockUploadedFile("c.pdf", b""),
    ]
    ignored = list_ignored_files(files, max_items=1)
    assert ignored == ["b.txt"]

def test_read_output_summary(tmp_path: Path):
    ai_chunks = tmp_path / "ai_chunks"
    ai_chunks.mkdir()
    (ai_chunks / "chunk1.md").write_text("chunk")
    (ai_chunks / "chunk2.md").write_text("chunk")
    
    boilerplate = tmp_path / "boilerplate_assets"
    boilerplate.mkdir()
    (boilerplate / "image.png").write_bytes(b"image")
    
    counts = read_output_summary(tmp_path)
    assert counts["ai_chunks_count"] == 2
    assert counts["boilerplate_count"] == 1

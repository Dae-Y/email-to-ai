from pathlib import Path

from email_to_ai.pipeline import process_directory


def test_empty_input_directory(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    summary = process_directory(input_dir, output_dir, clear_output=True)

    assert summary["files_found"] == 0
    assert summary["emails_parsed"] == 0
    assert (output_dir / "all_emails.md").exists()
    assert (output_dir / "manifest.csv").exists()
    assert (output_dir / "email-to-ai-output.zip").exists()

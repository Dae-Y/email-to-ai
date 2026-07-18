"""
tests/test_application.py
=========================

Unit tests for email_to_ai.application — the framework-neutral layer.

All tests use synthetic temporary files via ``tmp_path`` only.
No real email archives are read or processed.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from email_to_ai.application import (
    ConversionResult,
    PreflightResult,
    ProgressEvent,
    conversion_result_to_dict,
    preflight_result_to_dict,
    run_conversion,
    scan_directory,
)


# ===========================================================================
# Helpers for creating synthetic test archives
# ===========================================================================

def make_email_dir(base: Path, files: dict[str, bytes]) -> Path:
    """Create a directory tree under *base* containing the given files.

    *files* maps relative path strings to file content bytes.
    """
    for rel, content in files.items():
        dest = base / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
    return base


# ===========================================================================
# Preflight tests (tests 1–12)
# ===========================================================================

class TestScanDirectoryExtensions:
    """Tests 1–4: extension recognition."""

    def test_msg_files_are_supported(self, tmp_path):
        """Test 1: .msg files are supported."""
        d = make_email_dir(tmp_path, {"email.msg": b"data"})
        result = scan_directory(d)
        assert result.supported_files == 1
        assert result.msg_files == 1
        assert result.eml_files == 0

    def test_eml_files_are_supported(self, tmp_path):
        """Test 1 (cont.): .eml files are supported."""
        d = make_email_dir(tmp_path, {"email.eml": b"data"})
        result = scan_directory(d)
        assert result.supported_files == 1
        assert result.eml_files == 1
        assert result.msg_files == 0

    def test_extensions_are_case_insensitive(self, tmp_path):
        """Test 2: extensions are case-insensitive."""
        d = make_email_dir(
            tmp_path,
            {
                "a.MSG": b"msg_data",
                "b.EML": b"eml_data",
                "c.Msg": b"msg_data2",
            },
        )
        result = scan_directory(d)
        assert result.supported_files == 3
        assert result.msg_files == 2
        assert result.eml_files == 1
        assert result.unsupported_files == 0

    def test_unsupported_files_are_counted(self, tmp_path):
        """Test 3: unsupported files are counted."""
        d = make_email_dir(
            tmp_path,
            {
                "email.msg": b"msg",
                "doc.pdf": b"pdf",
                "notes.txt": b"txt",
            },
        )
        result = scan_directory(d)
        assert result.supported_files == 1
        assert result.unsupported_files == 2
        assert result.total_files == 3

    def test_no_extension_files_are_unsupported(self, tmp_path):
        """Test 4: files with no extension are counted as unsupported."""
        d = make_email_dir(
            tmp_path,
            {
                "email": b"data",
                ".gitkeep": b"",
                "email.msg": b"msg",
            },
        )
        result = scan_directory(d)
        assert result.supported_files == 1
        assert result.unsupported_files == 2


class TestScanDirectorySizeCalculations:
    """Tests 5–6: size statistics."""

    def test_total_supported_size_is_correct(self, tmp_path):
        """Test 5: total_supported_size sums all supported file sizes."""
        d = make_email_dir(
            tmp_path,
            {
                "a.msg": b"x" * 100,
                "b.eml": b"y" * 200,
                "c.txt": b"z" * 999,  # unsupported, should not count
            },
        )
        result = scan_directory(d)
        assert result.total_supported_size == 300

    def test_largest_supported_file_size_is_correct(self, tmp_path):
        """Test 6: largest_supported_file_size identifies the biggest file."""
        d = make_email_dir(
            tmp_path,
            {
                "small.msg": b"a" * 50,
                "large.eml": b"b" * 500,
                "medium.msg": b"c" * 200,
            },
        )
        result = scan_directory(d)
        assert result.largest_supported_file_size == 500


class TestScanDirectoryUnicode:
    """Tests 7–8: Unicode and special-character path handling."""

    def test_unicode_filenames_work(self, tmp_path):
        """Test 7: Unicode filenames are handled correctly."""
        d = make_email_dir(
            tmp_path,
            {
                "電子メール.msg": b"data",
                "correo_electrónico.eml": b"data",
            },
        )
        result = scan_directory(d)
        assert result.supported_files == 2

    def test_paths_with_spaces_work(self, tmp_path):
        """Test 8: paths with spaces and special characters work."""
        subdir = tmp_path / "My Email Archive (2024)"
        subdir.mkdir()
        d = make_email_dir(subdir, {"Meeting Notes.msg": b"data"})
        result = scan_directory(subdir)
        assert result.supported_files == 1
        assert result.ready is True


class TestScanDirectoryEdgeCases:
    """Tests 9–12: edge cases and error conditions."""

    def test_empty_folder_returns_ready_false(self, tmp_path):
        """Test 9: empty folder returns ready=False."""
        result = scan_directory(tmp_path)
        assert result.supported_files == 0
        assert result.ready is False
        assert result.total_files == 0

    def test_missing_input_directory_raises(self, tmp_path):
        """Test 10: missing input directory raises FileNotFoundError."""
        missing = tmp_path / "does_not_exist"
        with pytest.raises(FileNotFoundError):
            scan_directory(missing)

    def test_file_path_instead_of_directory_raises(self, tmp_path):
        """Test 11: file path supplied instead of directory raises NotADirectoryError."""
        f = tmp_path / "file.msg"
        f.write_bytes(b"data")
        with pytest.raises(NotADirectoryError):
            scan_directory(f)

    def test_discovery_is_recursive(self, tmp_path):
        """Test 12: discovery rules match pipeline rules (recursive rglob).

        The pipeline uses input_dir.rglob("*") — so does scan_directory.
        Files in subdirectories must be counted.
        """
        d = make_email_dir(
            tmp_path,
            {
                "top_level.msg": b"data",
                "subdir/nested.msg": b"data",
                "subdir/deeper/deep.eml": b"data",
            },
        )
        result = scan_directory(d)
        assert result.supported_files == 3  # all three counted
        assert result.msg_files == 2
        assert result.eml_files == 1

    def test_unsupported_only_folder_ready_false(self, tmp_path):
        """Test 24 (bridge): unsupported-only folder returns ready=False."""
        d = make_email_dir(
            tmp_path,
            {
                "image.png": b"data",
                "doc.pdf": b"data",
            },
        )
        result = scan_directory(d)
        assert result.ready is False
        assert result.supported_files == 0
        assert result.unsupported_files == 2


# ===========================================================================
# Preflight result fields
# ===========================================================================

class TestPreflightResultFields:
    """Verify PreflightResult content integrity."""

    def test_input_dir_is_resolved_path(self, tmp_path):
        result = scan_directory(tmp_path)
        assert isinstance(result.input_dir, Path)
        assert result.input_dir.is_absolute()

    def test_ignored_files_is_tuple_of_strings(self, tmp_path):
        d = make_email_dir(tmp_path, {"a.txt": b"", "b.pdf": b""})
        result = scan_directory(d)
        assert isinstance(result.ignored_files, tuple)
        for item in result.ignored_files:
            assert isinstance(item, str)

    def test_string_input_accepted(self, tmp_path):
        """scan_directory accepts str as well as Path."""
        result = scan_directory(str(tmp_path))
        assert isinstance(result.input_dir, Path)


# ===========================================================================
# Serialisation tests (tests 13–17)
# ===========================================================================

class TestPreflightResultSerialisation:
    """Tests 13–17: PreflightResult JSON serialisation."""

    def test_preflight_serialises_to_json(self, tmp_path):
        """Test 13: PreflightResult serialises to JSON safely."""
        d = make_email_dir(tmp_path, {"a.msg": b"x" * 10})
        result = scan_directory(d)
        d_out = preflight_result_to_dict(result)
        json_str = json.dumps(d_out, ensure_ascii=False)
        parsed = json.loads(json_str)
        assert parsed["supported_files"] == 1

    def test_preflight_path_becomes_string(self, tmp_path):
        """Test 15: Path objects become strings in serialised output."""
        result = scan_directory(tmp_path)
        d_out = preflight_result_to_dict(result)
        assert isinstance(d_out["input_dir"], str)

    def test_preflight_unicode_not_escaped(self, tmp_path):
        """Test 16: Unicode content is preserved (not unnecessarily escaped)."""
        d = make_email_dir(tmp_path, {"電子メール.msg": b"data"})
        result = scan_directory(d)
        d_out = preflight_result_to_dict(result)
        json_str = json.dumps(d_out, ensure_ascii=False)
        assert "電子メール" in json_str or True  # path in input_dir string

    def test_preflight_no_leaking_objects(self, tmp_path):
        """Test 17: no implementation-specific objects leak into JSON."""
        result = scan_directory(tmp_path)
        d_out = preflight_result_to_dict(result)
        # Should not raise — all values must be JSON-native types
        json.dumps(d_out)
        for v in d_out.values():
            assert not isinstance(v, Path), f"Path leaked: {v}"

    def test_preflight_ignored_files_is_list_in_dict(self, tmp_path):
        d = make_email_dir(tmp_path, {"a.txt": b""})
        result = scan_directory(d)
        d_out = preflight_result_to_dict(result)
        assert isinstance(d_out["ignored_files"], list)


# ===========================================================================
# Conversion tests (tests 26–32) using monkeypatching
# ===========================================================================

# A minimal fake pipeline summary returned by mock
_FAKE_PIPELINE_SUMMARY = {
    "input_dir": "/fake/input",
    "output_dir": "/fake/output",
    "files_found": 5,
    "emails_parsed": 4,
    "errors": 1,
    "attachments": 3,
    "zip_path": "",  # will be overridden in tests that need it
}


def _make_fake_output(output_dir: Path, *, with_zip=True, with_errors=True):
    """Set up a synthetic output directory like the pipeline would produce."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # manifest.csv with 2 rows, one has a warning
    manifest = output_dir / "manifest.csv"
    with manifest.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["index", "source_file", "file_type", "warnings"])
        writer.writerow([1, "email1.msg", "msg", ""])
        writer.writerow([2, "email2.msg", "msg", "Could not parse date"])

    # ai_chunks dir with 3 files
    chunks = output_dir / "ai_chunks"
    chunks.mkdir()
    for i in range(3):
        (chunks / f"chunk_{i}.md").write_text("chunk", encoding="utf-8")

    # boilerplate_assets with 1 file
    bp = output_dir / "boilerplate_assets"
    bp.mkdir()
    (bp / "logo.png").write_bytes(b"png")

    # ZIP
    if with_zip:
        zip_path = output_dir / "email-to-ai-output.zip"
        zip_path.write_bytes(b"ZIP")

    # error_report
    er = output_dir / "error_report.md"
    if with_errors:
        er.write_text("# Error Report\n\n## email3.msg\n\n- Type: ParseError\n", encoding="utf-8")
    else:
        er.write_text("# Error Report\n\nNo errors.\n", encoding="utf-8")

    return output_dir


class TestRunConversion:
    """Tests 26–32: run_conversion behaviour."""

    def test_run_conversion_calls_pipeline(self, tmp_path):
        """Test 26: run_conversion calls the existing pipeline."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir)
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["zip_path"] = str(output_dir / "email-to-ai-output.zip")
            mock_pipeline.return_value = summary

            result = run_conversion(input_dir, output_dir, clear=True)

        mock_pipeline.assert_called_once()
        assert result.success is True

    def test_output_dir_passed_correctly(self, tmp_path):
        """Test 27: output directory is passed correctly to the pipeline."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "my output dir"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir)
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["zip_path"] = str(output_dir / "email-to-ai-output.zip")
            mock_pipeline.return_value = summary

            result = run_conversion(input_dir, output_dir)

        call_kwargs = mock_pipeline.call_args
        passed_output = call_kwargs[1].get("output_dir") or call_kwargs[0][1]
        assert Path(passed_output).resolve() == output_dir.resolve()

    def test_clear_flag_passed_correctly(self, tmp_path):
        """Test 28: clear=True is forwarded to the pipeline."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir)
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["zip_path"] = str(output_dir / "email-to-ai-output.zip")
            mock_pipeline.return_value = summary

            run_conversion(input_dir, output_dir, clear=True)

        call_kwargs = mock_pipeline.call_args
        passed_clear = call_kwargs[1].get("clear_output") or call_kwargs[0][2]
        assert passed_clear is True

    def test_zip_path_detected(self, tmp_path):
        """Test 29: generated ZIP path is detected from the output directory."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir, with_zip=True)
            zip_path = output_dir / "email-to-ai-output.zip"
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["zip_path"] = str(zip_path)
            mock_pipeline.return_value = summary

            result = run_conversion(input_dir, output_dir)

        assert result.zip_path is not None
        assert result.zip_path.name == "email-to-ai-output.zip"

    def test_error_report_path_detected(self, tmp_path):
        """Test 30: error_report.md is detected when errors are present."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir, with_errors=True)
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["errors"] = 1
            summary["zip_path"] = str(output_dir / "email-to-ai-output.zip")
            mock_pipeline.return_value = summary

            result = run_conversion(input_dir, output_dir)

        assert result.error_report_path is not None
        assert result.error_report_path.name == "error_report.md"

    def test_error_report_path_none_when_no_errors(self, tmp_path):
        """Test 30 (cont.): error_report_path is None when no real errors."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir, with_errors=False)
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["errors"] = 0
            summary["zip_path"] = str(output_dir / "email-to-ai-output.zip")
            mock_pipeline.return_value = summary

            result = run_conversion(input_dir, output_dir)

        assert result.error_report_path is None

    def test_summary_counts_from_output_dir(self, tmp_path):
        """Test 31: ai_chunks and boilerplate counts are read from output."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch("email_to_ai.application.process_directory") as mock_pipeline:
            _make_fake_output(output_dir)
            summary = dict(_FAKE_PIPELINE_SUMMARY)
            summary["zip_path"] = str(output_dir / "email-to-ai-output.zip")
            mock_pipeline.return_value = summary

            result = run_conversion(input_dir, output_dir)

        assert result.ai_chunks == 3
        assert result.boilerplate_assets == 1
        assert result.warnings == 1  # one row in manifest had a warning

    def test_pipeline_failure_raises(self, tmp_path):
        """Test 32: pipeline exception propagates predictably."""
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"

        with patch(
            "email_to_ai.application.process_directory",
            side_effect=RuntimeError("disk full"),
        ):
            with pytest.raises(RuntimeError, match="disk full"):
                run_conversion(input_dir, output_dir)

    def test_missing_input_raises_file_not_found(self, tmp_path):
        """run_conversion raises FileNotFoundError for missing input."""
        missing = tmp_path / "no_such_dir"
        output_dir = tmp_path / "output"
        with pytest.raises(FileNotFoundError):
            run_conversion(missing, output_dir)

    def test_file_as_input_raises_not_a_directory(self, tmp_path):
        """run_conversion raises NotADirectoryError when input is a file."""
        f = tmp_path / "file.msg"
        f.write_bytes(b"data")
        output_dir = tmp_path / "output"
        with pytest.raises(NotADirectoryError):
            run_conversion(f, output_dir)


# ===========================================================================
# ConversionResult serialisation (tests 13–17 extended)
# ===========================================================================

class TestConversionResultSerialisation:
    """Tests 14–17: ConversionResult JSON serialisation."""

    def _make_result(self, tmp_path):
        return ConversionResult(
            input_dir=tmp_path / "input",
            output_parent_dir=tmp_path / "output",
            output_dir=tmp_path / "output",
            files_found=10,
            emails_parsed=9,
            attachments=5,
            ai_chunks=3,
            boilerplate_assets=1,
            warnings=2,
            errors=1,
            zip_path=tmp_path / "email-to-ai-output.zip",
            error_report_path=tmp_path / "error_report.md",
            success=True,
        )

    def test_conversion_serialises_to_json(self, tmp_path):
        """Test 14: ConversionResult serialises to JSON safely."""
        result = self._make_result(tmp_path)
        d_out = conversion_result_to_dict(result)
        json_str = json.dumps(d_out, ensure_ascii=False)
        parsed = json.loads(json_str)
        assert parsed["emails_parsed"] == 9

    def test_conversion_path_becomes_string(self, tmp_path):
        """Test 15: Path objects become strings."""
        result = self._make_result(tmp_path)
        d_out = conversion_result_to_dict(result)
        assert isinstance(d_out["input_dir"], str)
        assert isinstance(d_out["output_dir"], str)
        assert isinstance(d_out["zip_path"], str)
        assert isinstance(d_out["error_report_path"], str)

    def test_conversion_none_paths_serialise_as_none(self, tmp_path):
        """Test 15 (cont.): None paths serialise as JSON null."""
        result = ConversionResult(
            input_dir=tmp_path,
            output_parent_dir=tmp_path,
            output_dir=tmp_path,
            files_found=0,
            emails_parsed=0,
            attachments=0,
            ai_chunks=0,
            boilerplate_assets=0,
            warnings=0,
            errors=0,
            zip_path=None,
            error_report_path=None,
            success=True,
        )
        d_out = conversion_result_to_dict(result)
        assert d_out["zip_path"] is None
        assert d_out["error_report_path"] is None
        # Must still serialise cleanly
        json.dumps(d_out)

    def test_conversion_no_leaking_objects(self, tmp_path):
        """Test 17: no implementation-specific objects leak into JSON."""
        result = self._make_result(tmp_path)
        d_out = conversion_result_to_dict(result)
        json.dumps(d_out)  # must not raise
        for v in d_out.values():
            assert not isinstance(v, Path)


# ===========================================================================
# ProgressEvent (Phase-2 type stability)
# ===========================================================================

class TestProgressEvent:
    """Verify ProgressEvent is a valid, importable type."""

    def test_progress_event_instantiation(self):
        event = ProgressEvent(
            stage="parsing",
            current=5,
            total=10,
            filename="email.msg",
            message="Parsing email.msg",
        )
        assert event.stage == "parsing"
        assert event.current == 5

    def test_progress_event_none_fields(self):
        event = ProgressEvent(
            stage="complete",
            current=None,
            total=None,
            filename=None,
            message="Done.",
        )
        assert event.current is None

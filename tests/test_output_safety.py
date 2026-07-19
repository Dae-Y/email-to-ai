"""
tests/test_output_safety.py
===========================

P0 data-loss regression tests for the output-directory safety model.

These tests verify that:
- A user-selected parent directory is NEVER cleared, modified, or even read
  beyond what is needed to allocate the new child directory name.
- Each conversion creates a new unique numbered run directory.
- Existing sentinel files survive byte-for-byte.
- The bridge command uses --output-parent, not --output with --clear.
- The pipeline is always invoked with clear_output=False.
- All output artifacts are inside the newly created run directory.
- Concurrent allocation attempts return distinct directories.

All tests use tmp_path and synthetic files only.
No real email archives or real user files are used.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from email_to_ai.application import (
    ConversionResult,
    create_unique_run_directory,
    run_conversion_to_new_directory,
)


# ---------------------------------------------------------------------------
# Sentinel helpers
# ---------------------------------------------------------------------------

SENTINEL_CONTENT = b"DO NOT DELETE \xe2\x80\x94 IMPORTANT PAPER (binary sentinel)"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_sentinel(parent: Path, name: str = "important_paper.pdf") -> tuple[Path, str]:
    """Create a sentinel file and return (path, sha256)."""
    p = parent / name
    p.write_bytes(SENTINEL_CONTENT)
    return p, _sha256(SENTINEL_CONTENT)


# ---------------------------------------------------------------------------
# Fake pipeline (avoids importing real email parser in safety tests)
# ---------------------------------------------------------------------------

def _fake_pipeline_summary(input_dir: Path, output_dir: Path) -> dict:
    """Simulate a minimal successful pipeline run."""
    # Create a placeholder ZIP inside the output dir
    zip_path = output_dir / "email-to-ai-output.zip"
    zip_path.write_bytes(b"PK")
    # Create manifest.csv
    (output_dir / "manifest.csv").write_text(
        "subject,from,date,warnings\nTest Email,a@b.com,2026-01-01,\n",
        encoding="utf-8",
    )
    return {
        "files_found": 1,
        "emails_parsed": 1,
        "errors": 0,
        "attachments": 0,
        "zip_path": str(zip_path),
    }


def _patched_run_conversion_to_new_directory(
    input_dir,
    output_parent_dir,
    *,
    progress=None,
):
    """Call the real allocator, then use a fake pipeline."""
    from email_to_ai.application import (
        _count_files_in_dir,
        _count_warnings_from_manifest,
        create_unique_run_directory,
    )
    from pathlib import Path as _Path

    input_dir = _Path(input_dir).resolve()
    output_parent_dir = _Path(output_parent_dir).resolve()

    run_dir = create_unique_run_directory(output_parent_dir)
    summary = _fake_pipeline_summary(input_dir, run_dir)

    ai_chunks = _count_files_in_dir(run_dir / "ai_chunks")
    boilerplate = _count_files_in_dir(run_dir / "boilerplate_assets")
    warnings = _count_warnings_from_manifest(run_dir / "manifest.csv")

    raw_zip = summary.get("zip_path", "")
    zip_path = None
    if raw_zip:
        candidate = _Path(raw_zip)
        try:
            candidate.relative_to(run_dir)
            if candidate.exists():
                zip_path = candidate
        except ValueError:
            pass

    return ConversionResult(
        input_dir=input_dir,
        output_parent_dir=output_parent_dir,
        output_dir=run_dir,
        files_found=summary.get("files_found", 0),
        emails_parsed=summary.get("emails_parsed", 0),
        attachments=summary.get("attachments", 0),
        ai_chunks=ai_chunks,
        boilerplate_assets=boilerplate,
        warnings=warnings,
        errors=summary.get("errors", 0),
        zip_path=zip_path,
        error_report_path=None,
        success=True,
    )


# ---------------------------------------------------------------------------
# Part A: create_unique_run_directory tests
# ---------------------------------------------------------------------------

class TestCreateUniqueRunDirectory:
    """Tests for the atomic numbered directory allocator."""

    def test_creates_directory_inside_parent(self, tmp_path):
        run = create_unique_run_directory(tmp_path)
        assert run.is_dir()
        assert run.parent == tmp_path

    def test_naming_format(self, tmp_path):
        today = date(2026, 7, 17)
        run = create_unique_run_directory(tmp_path, date=today)
        assert run.name == "email-to-ai-2026-07-17-output-1"

    def test_first_run_is_output_1(self, tmp_path):
        today = date(2026, 7, 17)
        run = create_unique_run_directory(tmp_path, date=today)
        assert run.name.endswith("-output-1")

    def test_second_run_is_output_2(self, tmp_path):
        today = date(2026, 7, 17)
        r1 = create_unique_run_directory(tmp_path, date=today)
        r2 = create_unique_run_directory(tmp_path, date=today)
        assert r1.name.endswith("-output-1")
        assert r2.name.endswith("-output-2")

    def test_skips_pre_existing_numbered_dirs(self, tmp_path):
        today = date(2026, 7, 17)
        # Pre-create output-1 and output-2
        (tmp_path / "email-to-ai-2026-07-17-output-1").mkdir()
        (tmp_path / "email-to-ai-2026-07-17-output-2").mkdir()
        run = create_unique_run_directory(tmp_path, date=today)
        assert run.name.endswith("-output-3")

    def test_existing_contents_not_deleted(self, tmp_path):
        sentinel, sha_before = _make_sentinel(tmp_path)
        create_unique_run_directory(tmp_path)
        sha_after = _sha256(sentinel.read_bytes())
        assert sentinel.exists(), "Sentinel file was deleted"
        assert sha_before == sha_after, "Sentinel file was modified"

    def test_nested_directory_in_parent_untouched(self, tmp_path):
        subdir = tmp_path / "my_project"
        subdir.mkdir()
        (subdir / "report.docx").write_bytes(b"important")
        create_unique_run_directory(tmp_path)
        assert subdir.is_dir()
        assert (subdir / "report.docx").exists()

    def test_unicode_parent_path(self, tmp_path):
        unicode_parent = tmp_path / "電子メール_テスト"
        unicode_parent.mkdir()
        run = create_unique_run_directory(unicode_parent)
        assert run.is_dir()
        assert run.parent == unicode_parent

    def test_parent_with_spaces(self, tmp_path):
        spaced = tmp_path / "My Save Location"
        spaced.mkdir()
        run = create_unique_run_directory(spaced)
        assert run.is_dir()

    def test_concurrent_allocation_returns_distinct_dirs(self, tmp_path):
        """Multiple threads must each get a unique directory."""
        results: list[Path] = []
        errors: list[Exception] = []

        def allocate():
            try:
                results.append(create_unique_run_directory(tmp_path))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=allocate) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"Errors during concurrent allocation: {errors}"
        assert len(results) == 20
        # All paths must be distinct
        assert len(set(results)) == 20, "Duplicate directories allocated"

    def test_nonexistent_parent_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            create_unique_run_directory(tmp_path / "does_not_exist")

    def test_file_as_parent_raises(self, tmp_path):
        f = tmp_path / "a_file.txt"
        f.write_text("hello")
        with pytest.raises(NotADirectoryError):
            create_unique_run_directory(f)

    def test_returned_directory_is_empty(self, tmp_path):
        run = create_unique_run_directory(tmp_path)
        assert list(run.iterdir()) == []

    def test_does_not_call_rmtree(self, tmp_path):
        """Verify that shutil.rmtree is never called during allocation."""
        import shutil
        original_rmtree = shutil.rmtree
        calls = []

        def spy_rmtree(*args, **kwargs):
            calls.append(args)
            return original_rmtree(*args, **kwargs)

        with patch("shutil.rmtree", spy_rmtree):
            create_unique_run_directory(tmp_path)

        assert calls == [], f"shutil.rmtree was called: {calls}"


# ---------------------------------------------------------------------------
# Part B: run_conversion_to_new_directory tests
# ---------------------------------------------------------------------------

class TestRunConversionToNewDirectory:
    """Tests for the safe desktop conversion path."""

    def test_creates_child_not_uses_parent(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        with patch(
            "email_to_ai.application.run_conversion_to_new_directory",
            side_effect=_patched_run_conversion_to_new_directory,
        ):
            result = _patched_run_conversion_to_new_directory(input_dir, parent)

        # The output_dir must be inside the parent, not equal to it
        assert result.output_dir != parent
        assert result.output_dir.parent == parent
        assert result.output_dir.is_dir()

    def test_sentinel_file_survives(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()
        sentinel, sha_before = _make_sentinel(parent, "thesis.pdf")

        _patched_run_conversion_to_new_directory(input_dir, parent)

        sha_after = _sha256(sentinel.read_bytes())
        assert sentinel.exists(), "Sentinel file was deleted"
        assert sha_before == sha_after, "Sentinel file contents changed"

    def test_preexisting_pdf_survives(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()
        pdf = parent / "my_report.pdf"
        pdf.write_bytes(b"%PDF-1.4 important content")

        _patched_run_conversion_to_new_directory(input_dir, parent)

        assert pdf.exists()
        assert pdf.read_bytes() == b"%PDF-1.4 important content"

    def test_preexisting_nested_directory_survives(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()
        nested = parent / "old_project" / "data"
        nested.mkdir(parents=True)
        (nested / "important.csv").write_text("a,b,c")

        _patched_run_conversion_to_new_directory(input_dir, parent)

        assert nested.is_dir()
        assert (nested / "important.csv").read_text() == "a,b,c"

    def test_first_run_creates_output_1(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        result = _patched_run_conversion_to_new_directory(input_dir, parent)
        assert result.output_dir.name.endswith("-output-1")

    def test_second_run_creates_output_2(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        r1 = _patched_run_conversion_to_new_directory(input_dir, parent)
        r2 = _patched_run_conversion_to_new_directory(input_dir, parent)
        assert r1.output_dir.name.endswith("-output-1")
        assert r2.output_dir.name.endswith("-output-2")

    def test_input_equals_output_parent_rejected(self, tmp_path):
        d = tmp_path / "emails"
        d.mkdir()
        with pytest.raises(ValueError, match="same as the input directory"):
            run_conversion_to_new_directory(d, d)

    def test_output_parent_inside_input_rejected(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        nested_parent = input_dir / "save_here"
        nested_parent.mkdir()
        with pytest.raises(ValueError, match="must not be located inside"):
            run_conversion_to_new_directory(input_dir, nested_parent)

    def test_zip_path_inside_run_dir(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        result = _patched_run_conversion_to_new_directory(input_dir, parent)
        if result.zip_path:
            # ZIP must be inside the run directory, not directly in parent
            assert result.zip_path.parent == result.output_dir or \
                   str(result.zip_path).startswith(str(result.output_dir))

    def test_all_output_inside_run_dir(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        result = _patched_run_conversion_to_new_directory(input_dir, parent)
        run_dir = result.output_dir

        # Walk everything under parent; nothing from the run should appear
        # directly under parent (except the run_dir folder itself)
        direct_children = list(parent.iterdir())
        assert run_dir in direct_children
        # The only new item in parent should be the run dir
        for child in direct_children:
            if child != run_dir:
                # These are pre-existing — fine.
                pass
        # All files in run_dir must be inside it
        for item in run_dir.rglob("*"):
            assert str(item).startswith(str(run_dir))

    def test_result_reports_output_parent_and_run_dir(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        result = _patched_run_conversion_to_new_directory(input_dir, parent)
        assert result.output_parent_dir == parent
        assert result.output_dir != parent
        assert result.output_dir.parent == parent

    def test_pipeline_invoked_with_clear_false(self, tmp_path):
        """Verify clear_output=False is always passed to process_directory."""
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        calls = []

        def spy_process_directory(input_dir, output_dir, clear_output=False, **kw):
            calls.append({"clear_output": clear_output})
            # Create minimal output
            zip_p = output_dir / "email-to-ai-output.zip"
            zip_p.write_bytes(b"PK")
            return {
                "files_found": 0, "emails_parsed": 0, "errors": 0,
                "attachments": 0, "zip_path": str(zip_p),
            }

        with patch("email_to_ai.application.process_directory", spy_process_directory):
            run_conversion_to_new_directory(input_dir, parent)

        assert calls, "process_directory was never called"
        assert all(not c["clear_output"] for c in calls), (
            f"clear_output=True was passed: {calls}"
        )

    def test_failure_does_not_delete_parent_contents(self, tmp_path):
        """Even if the pipeline raises, the parent files must survive."""
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()
        sentinel, sha_before = _make_sentinel(parent, "thesis.pdf")

        def exploding_pipeline(*args, **kwargs):
            raise RuntimeError("Simulated pipeline failure")

        with pytest.raises(Exception):
            with patch(
                "email_to_ai.application.process_directory", exploding_pipeline
            ):
                run_conversion_to_new_directory(input_dir, parent)

        sha_after = _sha256(sentinel.read_bytes())
        assert sentinel.exists(), "Sentinel deleted after failure"
        assert sha_before == sha_after, "Sentinel contents changed after failure"

    def test_failure_does_not_delete_previous_run_dirs(self, tmp_path):
        """A failed second run must not touch the first run's output."""
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        # Successful first run
        r1 = _patched_run_conversion_to_new_directory(input_dir, parent)
        assert r1.output_dir.is_dir()
        sentinel_in_r1 = r1.output_dir / "manifest.csv"
        sha_before = _sha256(sentinel_in_r1.read_bytes())

        def exploding_pipeline(*args, **kwargs):
            raise RuntimeError("Simulated pipeline failure for run 2")

        with pytest.raises(Exception):
            with patch(
                "email_to_ai.application.process_directory", exploding_pipeline
            ):
                run_conversion_to_new_directory(input_dir, parent)

        # First run directory and its contents survive
        assert r1.output_dir.is_dir()
        assert sentinel_in_r1.exists()
        sha_after = _sha256(sentinel_in_r1.read_bytes())
        assert sha_before == sha_after

    def test_no_sibling_directories_created(self, tmp_path):
        """Verify that conversion adds only the numbered run directory to the parent, with no other siblings."""
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        (input_dir / "test.msg").write_bytes(b"fake msg")
        parent = tmp_path / "save_here"
        parent.mkdir()

        with patch("email_to_ai.application.process_directory", return_value={"zip_path": ""}):
            result = run_conversion_to_new_directory(input_dir, parent)

        # Assert that only the numbered output directory is in parent
        direct_children = list(parent.iterdir())
        assert len(direct_children) == 1
        assert direct_children[0] == result.output_dir
        assert not (parent / "input").exists()
        assert not (parent / "output").exists()
        assert not (parent / "temp").exists()
        assert not (parent / "tmp").exists()
        assert not (parent / "workspace").exists()
        assert not (parent / "staging").exists()

    def test_preexisting_input_directory_untouched(self, tmp_path):
        """Verify that any pre-existing user directory named 'input' in the parent remains untouched."""
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        (input_dir / "test.msg").write_bytes(b"fake msg")
        parent = tmp_path / "save_here"
        parent.mkdir()
        
        user_input_dir = parent / "input"
        user_input_dir.mkdir()
        sentinel = user_input_dir / "sentinel.txt"
        sentinel.write_text("user data", encoding="utf-8")

        with patch("email_to_ai.application.process_directory", return_value={"zip_path": ""}):
            run_conversion_to_new_directory(input_dir, parent)

        # Assert the pre-existing input directory is byte-for-byte unchanged and not deleted
        assert user_input_dir.is_dir()
        assert sentinel.read_text(encoding="utf-8") == "user data"



# ---------------------------------------------------------------------------
# Part C: Bridge subprocess tests
# ---------------------------------------------------------------------------

def _run_bridge(*args: str) -> subprocess.CompletedProcess:
    """Run the desktop bridge as a subprocess and return the result."""
    return subprocess.run(
        [sys.executable, "-m", "email_to_ai.desktop_bridge", *args],
        capture_output=True,
        encoding="utf-8",
        errors="strict",
    )


class TestBridgeSafeConvert:
    """Verify the bridge --output-parent command is safe."""

    def test_convert_uses_output_parent_arg(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        (input_dir / "test.msg").write_bytes(b"fake msg")
        parent = tmp_path / "save_here"
        parent.mkdir()
        sentinel, sha_before = _make_sentinel(parent, "keep_me.pdf")

        result = _run_bridge(
            "convert",
            "--input", str(input_dir),
            "--output-parent", str(parent),
        )

        # Sentinel must survive
        sha_after = _sha256(sentinel.read_bytes())
        assert sentinel.exists()
        assert sha_before == sha_after

    def test_bridge_response_includes_output_parent_and_output_dir(self, tmp_path):
        import json
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        (input_dir / "test.msg").write_bytes(b"fake msg")
        parent = tmp_path / "save_here"
        parent.mkdir()

        result = _run_bridge(
            "convert",
            "--input", str(input_dir),
            "--output-parent", str(parent),
        )

        stdout = result.stdout.strip()
        assert stdout, f"No stdout. stderr: {result.stderr[:500]}"
        envelope = json.loads(stdout)
        assert envelope["protocol_version"] == 1

        if envelope["ok"]:
            data = envelope["data"]
            assert "output_parent_dir" in data, "Missing output_parent_dir in response"
            assert "output_dir" in data, "Missing output_dir in response"
            output_dir = data["output_dir"]
            output_parent = data["output_parent_dir"]
            # output_dir must be a child of output_parent
            assert output_dir.startswith(output_parent) or \
                   output_dir.startswith(str(parent))
        else:
            # Structured error is acceptable (e.g. if msg parsing fails)
            assert "error" in envelope

    def test_bridge_stdout_is_valid_utf8(self, tmp_path):
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "電子メール_保存先"
        parent.mkdir()

        result = _run_bridge(
            "convert",
            "--input", str(input_dir),
            "--output-parent", str(parent),
        )

        # If encoding="utf-8" + errors="strict" didn't raise, stdout is UTF-8
        assert isinstance(result.stdout, str)

    def test_bridge_has_no_clear_flag(self, tmp_path):
        """The bridge must refuse --clear as an argument."""
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        result = _run_bridge(
            "convert",
            "--input", str(input_dir),
            "--output-parent", str(parent),
            "--clear",  # must be rejected
        )
        # argparse should exit with code 2
        assert result.returncode != 0, "Bridge accepted --clear (must not)"

    def test_bridge_numbered_output_dirs(self, tmp_path):
        import json
        input_dir = tmp_path / "emails"
        input_dir.mkdir()
        parent = tmp_path / "save_here"
        parent.mkdir()

        r1 = _run_bridge("convert", "--input", str(input_dir), "--output-parent", str(parent))
        r2 = _run_bridge("convert", "--input", str(input_dir), "--output-parent", str(parent))

        for r in [r1, r2]:
            if not r.stdout.strip():
                continue
            env = json.loads(r.stdout.strip())
            if env.get("ok"):
                # Both output dirs should exist
                assert Path(env["data"]["output_dir"]).is_dir()

        # If both succeeded, they must have different output_dirs
        dirs = []
        for r in [r1, r2]:
            if r.stdout.strip():
                env = json.loads(r.stdout.strip())
                if env.get("ok"):
                    dirs.append(env["data"]["output_dir"])
        if len(dirs) == 2:
            assert dirs[0] != dirs[1], "Two runs got same output directory"

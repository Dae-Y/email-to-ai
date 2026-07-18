"""
tests/test_desktop_bridge.py
=============================

Integration tests for email_to_ai.desktop_bridge.

The bridge is invoked as a subprocess so that stdout isolation is guaranteed.
Tests verify JSON structure, exit codes, and protocol compliance, with
particular emphasis on the UTF-8 encoding contract.

Encoding contract under test
-----------------------------
The bridge writes stdout as raw UTF-8 bytes regardless of the OS locale.
On Windows with CP949 (Korean) or CP932 (Japanese) active code pages, a
text-mode ``print()`` to a redirected pipe would raise ``UnicodeEncodeError``
for characters outside that code page.

The fix — writing via ``sys.stdout.buffer`` — must work without requiring:
  * ``PYTHONUTF8=1``
  * ``PYTHONIOENCODING``
  * ``chcp 65001``
  * any PowerShell profile change

The test helper ``run_bridge()`` always decodes stdout as UTF-8 (matching
the protocol definition) rather than relying on the platform default.

All tests use synthetic temporary files via ``tmp_path`` only.
No real email archives are processed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Helper: run the bridge as a subprocess
# ---------------------------------------------------------------------------

def run_bridge(args: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
    """Invoke the bridge module and capture stdout + stderr.

    stdout is decoded as UTF-8 with strict error handling, matching the
    bridge protocol definition.  This must NOT fall back to the platform
    locale — that is the exact bug this test suite guards against.
    """
    return subprocess.run(
        [sys.executable, "-m", "email_to_ai.desktop_bridge", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        cwd=cwd,
    )


def parse_stdout_json(proc: subprocess.CompletedProcess) -> dict:
    """Parse the first (and only) JSON line from stdout."""
    stdout = proc.stdout.strip()
    assert stdout, f"stdout was empty. stderr: {proc.stderr!r}"
    return json.loads(stdout)


# ---------------------------------------------------------------------------
# Basic protocol tests
# ---------------------------------------------------------------------------

class TestPreflightCommand:
    """Tests: preflight command protocol compliance."""

    def test_preflight_returns_valid_json(self, tmp_path):
        """Preflight command returns parseable JSON on stdout."""
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        payload = parse_stdout_json(proc)
        assert "protocol_version" in payload
        assert "ok" in payload
        assert "event" in payload

    def test_stdout_contains_json_only(self, tmp_path):
        """stdout contains exactly one JSON object — no human-readable prefix."""
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        stdout = proc.stdout.strip()
        # Must parse cleanly — no extra text before or after the JSON
        parsed = json.loads(stdout)
        assert isinstance(parsed, dict)

    def test_exactly_one_json_message_emitted(self, tmp_path):
        """For a current non-progress command, exactly one JSON line is written."""
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        assert len(lines) == 1, f"Expected 1 JSON line, got {len(lines)}: {lines}"
        json.loads(lines[0])  # must be valid JSON

    def test_missing_input_returns_nonzero_exit(self, tmp_path):
        """Missing input directory returns non-zero exit code."""
        missing = str(tmp_path / "does_not_exist")
        proc = run_bridge(["preflight", "--input", missing])
        assert proc.returncode != 0

    def test_error_response_follows_protocol(self, tmp_path):
        """Error response follows the defined protocol shape."""
        missing = str(tmp_path / "no_such_dir")
        proc = run_bridge(["preflight", "--input", missing])
        payload = parse_stdout_json(proc)
        assert payload["protocol_version"] == 1
        assert payload["ok"] is False
        assert payload["event"] == "error"
        assert "error" in payload
        assert "type" in payload["error"]
        assert "message" in payload["error"]

    def test_paths_with_spaces_work(self, tmp_path):
        """Paths with spaces are handled correctly."""
        spaced = tmp_path / "My Email Folder"
        spaced.mkdir()
        (spaced / "email.msg").write_bytes(b"x" * 10)
        proc = run_bridge(["preflight", "--input", str(spaced)])
        assert proc.returncode == 0
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        assert payload["data"]["supported_files"] == 1

    def test_unsupported_only_folder_returns_ready_false(self, tmp_path):
        """Unsupported-only folder returns valid result with ready=False."""
        (tmp_path / "doc.pdf").write_bytes(b"pdf")
        (tmp_path / "image.png").write_bytes(b"png")
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        assert proc.returncode == 0
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        assert payload["data"]["ready"] is False
        assert payload["data"]["supported_files"] == 0

    def test_malformed_command_handled(self, tmp_path):
        """Missing required --input argument exits non-zero."""
        proc = run_bridge(["preflight"])
        assert proc.returncode != 0

    def test_empty_folder_returns_ok_ready_false(self, tmp_path):
        """Empty folder: exit 0 with ok=True, ready=False."""
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        assert proc.returncode == 0
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        assert payload["data"]["ready"] is False

    def test_response_includes_protocol_version(self, tmp_path):
        """Protocol version field must always be present."""
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        payload = parse_stdout_json(proc)
        assert payload["protocol_version"] == 1

    def test_successful_preflight_event_name(self, tmp_path):
        """Successful preflight uses event='preflight_result'."""
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        payload = parse_stdout_json(proc)
        assert payload["event"] == "preflight_result"

    def test_file_as_input_returns_error_response(self, tmp_path):
        """File path instead of directory returns structured error JSON."""
        f = tmp_path / "file.msg"
        f.write_bytes(b"data")
        proc = run_bridge(["preflight", "--input", str(f)])
        assert proc.returncode != 0
        payload = parse_stdout_json(proc)
        assert payload["ok"] is False
        assert payload["error"]["type"] == "InputPathNotADirectory"


# ---------------------------------------------------------------------------
# UTF-8 encoding contract tests
# ---------------------------------------------------------------------------

class TestUnicodeEncoding:
    """Regression tests for the UTF-8 stdout encoding contract.

    These tests guard against the Windows CP949/CP932 UnicodeEncodeError
    that was the original bug: the bridge was using text-mode print() on
    stdout, which uses the OS locale encoding for redirected pipes on
    Windows.  The fix writes raw UTF-8 bytes to sys.stdout.buffer instead.

    All assertions that would have raised UnicodeEncodeError under CP949
    (Korean Windows) on the original implementation must pass here.
    """

    def test_japanese_path_round_trips_in_json(self, tmp_path):
        """Japanese path component serialises and deserialises correctly.

        This is the regression test for the original CP949 failure:
          UnicodeEncodeError: 'cp949' codec can't encode character '\\u30fc'
        """
        jp_dir = tmp_path / "電子メール_アーカイブ"
        jp_dir.mkdir()
        (jp_dir / "email.eml").write_bytes(b"eml_data")
        proc = run_bridge(["preflight", "--input", str(jp_dir)])
        assert proc.returncode == 0, f"stderr: {proc.stderr}"
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        assert payload["data"]["eml_files"] == 1
        # The input_dir in the response contains the Japanese characters
        assert "電子メール" in payload["data"]["input_dir"]

    def test_korean_path_round_trips_in_json(self, tmp_path):
        """Korean (Hangul) path component serialises correctly.

        CP949 cannot encode characters outside its repertoire.  The bridge
        must not use CP949 even when running on Korean Windows.
        """
        kr_dir = tmp_path / "한글_아카이브"
        kr_dir.mkdir()
        (kr_dir / "email.msg").write_bytes(b"msg_data")
        proc = run_bridge(["preflight", "--input", str(kr_dir)])
        assert proc.returncode == 0, f"stderr: {proc.stderr}"
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        assert "한글" in payload["data"]["input_dir"]

    def test_accented_latin_path_round_trips(self, tmp_path):
        """Accented Latin characters (é, ñ, ü) serialise correctly."""
        latin_dir = tmp_path / "correo_electrónico_ñoño"
        latin_dir.mkdir()
        (latin_dir / "email.eml").write_bytes(b"data")
        proc = run_bridge(["preflight", "--input", str(latin_dir)])
        assert proc.returncode == 0, f"stderr: {proc.stderr}"
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        assert "electrónico" in payload["data"]["input_dir"]

    def test_mixed_unicode_scripts_path(self, tmp_path):
        """Path combining Japanese, Korean, and accented Latin works."""
        mixed_dir = tmp_path / "한글_電子メール_é_archive"
        mixed_dir.mkdir()
        (mixed_dir / "test.msg").write_bytes(b"data")
        proc = run_bridge(["preflight", "--input", str(mixed_dir)])
        assert proc.returncode == 0, f"stderr: {proc.stderr}"
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True

    def test_stdout_bytes_are_valid_utf8(self, tmp_path):
        """Raw stdout bytes decode successfully as UTF-8 (strict).

        This test captures stdout as bytes (not text) and verifies the
        encoding independently from the subprocess text= layer.
        """
        jp_dir = tmp_path / "電子メール"
        jp_dir.mkdir()
        (jp_dir / "a.eml").write_bytes(b"data")

        proc = subprocess.run(
            [sys.executable, "-m", "email_to_ai.desktop_bridge",
             "preflight", "--input", str(jp_dir)],
            capture_output=True,
            text=False,  # raw bytes
        )
        # Must decode as UTF-8 without error
        decoded = proc.stdout.decode("utf-8", errors="strict")
        payload = json.loads(decoded.strip())
        assert payload["ok"] is True

    def test_stdout_contains_no_log_prefix(self, tmp_path):
        """stdout must not contain '[bridge]' or any human-readable prefix."""
        jp_dir = tmp_path / "電子メール_アーカイブ"
        jp_dir.mkdir()
        proc = run_bridge(["preflight", "--input", str(jp_dir)])
        assert "[bridge]" not in proc.stdout
        assert "preflight" not in proc.stdout.lower() or (
            # 'preflight_result' is allowed as the event name inside the JSON
            json.loads(proc.stdout.strip())["event"] == "preflight_result"
        )

    def test_unicode_filename_in_ignored_files(self, tmp_path):
        """Unicode filenames in the ignored_files list serialise correctly."""
        # Mix: one supported file, one ignored file with Japanese name
        (tmp_path / "email.msg").write_bytes(b"data")
        (tmp_path / "電子ノート.pdf").write_bytes(b"pdf_data")
        proc = run_bridge(["preflight", "--input", str(tmp_path)])
        assert proc.returncode == 0
        payload = parse_stdout_json(proc)
        assert payload["ok"] is True
        ignored = payload["data"]["ignored_files"]
        assert any("電子ノート" in name for name in ignored)

    def test_error_json_with_unicode_path_is_valid_utf8(self, tmp_path):
        """Structured error containing a Unicode path is valid UTF-8 JSON.

        When the input path does not exist, the error message includes the
        path string.  If that path contains non-ASCII characters, the error
        response must still be valid UTF-8.
        """
        missing = str(tmp_path / "電子メール_存在しない")
        proc = run_bridge(["preflight", "--input", missing])
        assert proc.returncode != 0
        # Decode as strict UTF-8 — must not raise
        decoded = proc.stdout.encode("utf-8").decode("utf-8", errors="strict")
        payload = json.loads(decoded.strip())
        assert payload["ok"] is False
        assert "電子メール" in payload["error"]["message"]

    def test_nonzero_failure_emits_parseable_utf8_error_json(self, tmp_path):
        """A non-zero exit still produces parseable UTF-8 JSON, not garbage."""
        missing_unicode = str(tmp_path / "한글_없는_폴더")
        proc = run_bridge(["preflight", "--input", missing_unicode])
        assert proc.returncode != 0
        # Raw bytes must be valid UTF-8
        raw_bytes = proc.stdout.encode("utf-8")
        decoded = raw_bytes.decode("utf-8", errors="strict")
        payload = json.loads(decoded.strip())
        assert payload["protocol_version"] == 1
        assert payload["ok"] is False


# ---------------------------------------------------------------------------
# Convert command tests
# ---------------------------------------------------------------------------

class TestConvertCommand:
    """Basic convert command smoke tests.

    The safe desktop convert command uses --output-parent (a save location).
    No --clear flag is available.
    Full pipeline execution is covered in existing pipeline tests.
    Here we verify bridge plumbing only.
    """

    def test_convert_missing_input_returns_nonzero(self, tmp_path):
        """Missing input directory returns non-zero exit and error JSON."""
        missing_input = str(tmp_path / "no_input")
        parent_dir = tmp_path / "save_here"
        parent_dir.mkdir()
        proc = run_bridge([
            "convert",
            "--input", missing_input,
            "--output-parent", str(parent_dir),
        ])
        assert proc.returncode != 0
        payload = parse_stdout_json(proc)
        assert payload["ok"] is False
        assert payload["event"] == "error"

    def test_convert_missing_args_exits_nonzero(self):
        """convert with no args exits non-zero (argparse usage error)."""
        proc = run_bridge(["convert"])
        assert proc.returncode != 0

    def test_convert_stdout_is_valid_json_on_error(self, tmp_path):
        """Even on failure, stdout must be parseable UTF-8 JSON."""
        missing_input = str(tmp_path / "no_input")
        parent_dir = tmp_path / "save_here"
        parent_dir.mkdir()
        proc = run_bridge([
            "convert",
            "--input", missing_input,
            "--output-parent", str(parent_dir),
        ])
        assert proc.returncode != 0
        payload = parse_stdout_json(proc)
        assert isinstance(payload, dict)
        assert "protocol_version" in payload

    def test_convert_rejects_clear_flag(self, tmp_path):
        """--clear must not be accepted by the bridge (no such argument)."""
        parent_dir = tmp_path / "save_here"
        parent_dir.mkdir()
        proc = run_bridge([
            "convert",
            "--input", str(tmp_path / "emails"),
            "--output-parent", str(parent_dir),
            "--clear",
        ])
        assert proc.returncode != 0, "Bridge should have rejected --clear"

    def test_convert_rejects_old_output_flag(self, tmp_path):
        """--output flag must no longer exist in the bridge."""
        parent_dir = tmp_path / "save_here"
        parent_dir.mkdir()
        proc = run_bridge([
            "convert",
            "--input", str(tmp_path),
            "--output", str(parent_dir),  # old arg — must be rejected
        ])
        assert proc.returncode != 0, "Bridge accepted --output (must reject it)"

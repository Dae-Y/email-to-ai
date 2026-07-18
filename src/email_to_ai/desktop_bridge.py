"""
email_to_ai.desktop_bridge
==========================

Machine-readable JSON bridge for the Tauri desktop frontend.

This module is designed to be invoked as a child process (or packaged
Python sidecar) by the Tauri application.  It communicates exclusively
via JSON on stdout; all diagnostic and logging output goes to stderr.

Protocol version: 1

Encoding contract
-----------------
stdout is written as **raw UTF-8 bytes** via ``sys.stdout.buffer``.
This bypasses the Python text-mode stdout layer entirely, ensuring that
the output encoding is always UTF-8 regardless of:

* the Windows active console code page (CP949, CP932, CP1252, …)
* the system locale
* ``PYTHONIOENCODING``
* ``PYTHONUTF8``
* ``chcp`` settings

The Tauri subprocess consumer must decode the stdout pipe as UTF-8.

Output-directory safety model
------------------------------
The safe desktop ``convert`` command accepts ``--output-parent`` (a
user-selected parent save location).  The bridge then calls
``run_conversion_to_new_directory()``, which atomically creates a new
numbered child directory under that parent before invoking the pipeline
with ``clear=False``.

``--clear`` is **not** accepted by the safe desktop command.  It is not
passed to the pipeline from any Tauri code path.

The response includes both ``output_parent_dir`` (the parent the user
selected) and ``output_dir`` (the actual newly created run directory).

Usage
-----
Preflight scan::

    python -m email_to_ai.desktop_bridge preflight --input "/path/to/emails"

Safe desktop conversion::

    python -m email_to_ai.desktop_bridge convert \\
        --input "/path/to/emails" \\
        --output-parent "/path/to/save/location"

See ``docs/DESKTOP_BRIDGE_PROTOCOL.md`` for full protocol documentation.

Exit codes
----------
0  — command completed (ok=true or ok=false with a structured error)
1  — unhandled exception (best-effort error JSON still emitted to stdout)
2  — argument parsing failure (argparse prints to stderr; no stdout JSON)
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from typing import Mapping

from email_to_ai.application import (
    ConversionResult,
    PreflightResult,
    conversion_result_to_dict,
    preflight_result_to_dict,
    run_conversion_to_new_directory,
    scan_directory,
)
from email_to_ai.progress import ProgressCallback, ProgressEvent

# Bridge protocol version — increment when the JSON schema changes in a
# backward-incompatible way.
PROTOCOL_VERSION = 1


# ---------------------------------------------------------------------------
# UTF-8 stdout writer — the ONLY path to stdout
# ---------------------------------------------------------------------------

def _emit(payload: Mapping[str, object]) -> None:
    """Serialise *payload* and write it as a UTF-8 JSON line to stdout.

    This is the **only** function permitted to write to stdout.
    All other output (logs, tracebacks) must go to stderr.

    Design rationale
    ----------------
    ``sys.stdout`` in text mode uses whatever encoding Windows assigned to
    the pipe (CP949 on Korean Windows, CP932 on Japanese Windows, etc.).
    Calling ``print(json.dumps(..., ensure_ascii=False))`` through that
    text layer raises ``UnicodeEncodeError`` for characters outside the
    active code page.

    The fix is to bypass the text layer entirely: serialise to a Python
    ``str``, encode it explicitly as UTF-8 bytes, and write those bytes
    directly to ``sys.stdout.buffer``.  This is always available on
    CPython and is locale-independent.
    """
    line: str = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


# ---------------------------------------------------------------------------
# Protocol response factories
# ---------------------------------------------------------------------------

def _success_response(event: str, data: dict) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "event": event,
        "ok": True,
        "data": data,
    }


def _error_response(error_type: str, message: str) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "event": "error",
        "ok": False,
        "error": {
            "type": error_type,
            "message": message,
        },
    }


# ---------------------------------------------------------------------------
# Stderr safety helper
# ---------------------------------------------------------------------------

def _configure_stderr() -> None:
    """Reconfigure stderr to UTF-8 where the runtime supports it."""
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

def _handle_preflight(args: argparse.Namespace) -> int:
    """Execute the ``preflight`` command."""
    try:
        result: PreflightResult = scan_directory(args.input)
        _emit(_success_response("preflight_result", preflight_result_to_dict(result)))
        return 0

    except FileNotFoundError as exc:
        print(f"[bridge] preflight FileNotFoundError: {exc}", file=sys.stderr)
        _emit(_error_response("InputDirectoryNotFound", str(exc)))
        return 1

    except NotADirectoryError as exc:
        print(f"[bridge] preflight NotADirectoryError: {exc}", file=sys.stderr)
        _emit(_error_response("InputPathNotADirectory", str(exc)))
        return 1

    except Exception as exc:  # noqa: BLE001
        print(
            f"[bridge] preflight unhandled exception:\n{traceback.format_exc()}",
            file=sys.stderr,
        )
        _emit(
            _error_response(
                type(exc).__name__,
                "An unexpected error occurred during preflight scan.",
            )
        )
        return 1


def _handle_convert(args: argparse.Namespace) -> int:
    """Execute the safe ``convert`` command.

    Uses ``--output-parent`` (a user-selected parent save location).
    Calls ``run_conversion_to_new_directory()`` which atomically creates a
    new numbered child directory and invokes the pipeline with
    ``clear_output=False``.

    ``--clear`` is not accepted.  The parent directory is never cleared.
    """
    try:
        progress_callback = None
        if getattr(args, "progress_jsonl", False):
            def progress_callback(event: ProgressEvent) -> None:
                data = {
                    "stage": event.stage,
                    "current": event.current,
                    "total": event.total,
                    "message": event.message,
                }
                if event.filename is not None:
                    data["filename"] = event.filename
                _emit({
                    "protocol_version": PROTOCOL_VERSION,
                    "event": "conversion_progress",
                    "ok": True,
                    "data": data,
                })

        result: ConversionResult = run_conversion_to_new_directory(
            input_dir=args.input,
            output_parent_dir=args.output_parent,
            progress=progress_callback,
        )
        _emit(
            _success_response("conversion_result", conversion_result_to_dict(result))
        )
        return 0

    except FileNotFoundError as exc:
        print(f"[bridge] convert FileNotFoundError: {exc}", file=sys.stderr)
        _emit(_error_response("InputDirectoryNotFound", str(exc)))
        return 1

    except NotADirectoryError as exc:
        print(f"[bridge] convert NotADirectoryError: {exc}", file=sys.stderr)
        _emit(_error_response("InputPathNotADirectory", str(exc)))
        return 1

    except ValueError as exc:
        print(f"[bridge] convert ValueError: {exc}", file=sys.stderr)
        _emit(_error_response("InvalidArgument", str(exc)))
        return 1

    except Exception as exc:  # noqa: BLE001
        print(
            f"[bridge] convert unhandled exception:\n{traceback.format_exc()}",
            file=sys.stderr,
        )
        _emit(
            _error_response(
                type(exc).__name__,
                "An unexpected error occurred during conversion.",
            )
        )
        return 1


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="email-to-ai-bridge",
        description=(
            "Machine-readable JSON bridge for the email-to-ai Tauri desktop app."
            " All output is UTF-8 JSON on stdout; logs go to stderr."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"protocol_version={PROTOCOL_VERSION}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- preflight -----------------------------------------------------------
    preflight_parser = subparsers.add_parser(
        "preflight",
        help="Scan an input directory and return a preflight summary as JSON.",
    )
    preflight_parser.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="Path to the folder containing .msg and .eml files.",
    )

    # --- convert (safe desktop command) -------------------------------------
    # Uses --output-parent (a save location) rather than an exact output path.
    # No --clear flag is available.  The pipeline is always called with
    # clear_output=False.  A new numbered child directory is created atomically.
    convert_parser = subparsers.add_parser(
        "convert",
        help=(
            "Convert an email archive to a new numbered subfolder of the "
            "given save location.  Existing files are never modified."
        ),
    )
    convert_parser.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="Path to the folder containing .msg and .eml files.",
    )
    convert_parser.add_argument(
        "--output-parent",
        required=True,
        dest="output_parent",
        metavar="PATH",
        help=(
            "Parent save location.  A new subdirectory named "
            "email-to-ai-YYYY-MM-DD-output-N will be created here."
        ),
    )
    convert_parser.add_argument(
        "--progress-jsonl",
        action="store_true",
        dest="progress_jsonl",
        help="Emit JSON Lines progress events to stdout during conversion.",
    )

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Parse *argv* and dispatch to the appropriate command handler."""
    _configure_stderr()

    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "preflight":
        return _handle_preflight(args)

    if args.command == "convert":
        return _handle_convert(args)

    _emit(_error_response("UnknownCommand", f"Unknown command: {args.command!r}"))
    return 1


if __name__ == "__main__":
    sys.exit(main())

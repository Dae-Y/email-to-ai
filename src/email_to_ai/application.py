"""
email_to_ai.application
=======================

Framework-neutral application layer for email-to-ai.

This module is the single stable public API that CLI, Streamlit, and the
Tauri desktop bridge all consume.  It must not import Streamlit, Tauri,
React, or any other UI framework.

Discovery behaviour
-------------------
``scan_directory`` uses the same recursive ``rglob("*")`` traversal as
``pipeline.process_directory``, so preflight and actual conversion always
count the same set of files.

Progress callbacks
------------------
``ProgressEvent`` and ``ProgressCallback`` are defined here as a forward-
looking design, but are not yet wired into the pipeline internals.  This
is documented as Phase-2 work; see ``docs/DESKTOP_BRIDGE_PROTOCOL.md``.

Output-directory safety model
------------------------------
The Tauri desktop conversion path MUST NOT pass a user-selected parent
directory directly to the pipeline.  Instead, use
``run_conversion_to_new_directory()``, which atomically creates a unique
numbered child directory under the parent before calling the pipeline.

The pipeline is always called with ``clear_output=False`` from the safe
desktop path.  No existing file in the parent is ever removed, overwritten,
or examined.
"""

from __future__ import annotations

from dataclasses import dataclass

import csv
import io
from datetime import date as _date
from itertools import count
from pathlib import Path
from typing import Union

from email_to_ai.pipeline import SUPPORTED_EXTENSIONS, process_directory
from email_to_ai.progress import ProgressCallback, ProgressEvent



# ---------------------------------------------------------------------------
# Preflight result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PreflightResult:
    """Structured result from :func:`scan_directory`.

    All fields are safe to serialise with ``json.dumps`` after calling
    :func:`preflight_result_to_dict`.

    Attributes
    ----------
    input_dir:
        Resolved absolute path of the scanned directory.
    total_files:
        Count of all filesystem entries found (files only, not directories).
    supported_files:
        Count of ``.msg`` and ``.eml`` files.
    msg_files:
        Count of ``.msg`` files specifically.
    eml_files:
        Count of ``.eml`` files specifically.
    unsupported_files:
        ``total_files - supported_files``.
    total_supported_size:
        Sum of byte sizes of supported files.
    largest_supported_file_size:
        Size of the largest supported file in bytes.
    ignored_files:
        Relative paths of unsupported files, capped at
        :data:`_MAX_IGNORED` to avoid very large responses.
    ready:
        ``True`` when ``supported_files >= 1``.
    """

    input_dir: Path
    total_files: int
    supported_files: int
    msg_files: int
    eml_files: int
    unsupported_files: int
    total_supported_size: int
    largest_supported_file_size: int
    ignored_files: tuple[str, ...]
    ready: bool


# Maximum number of unsupported filenames to include in the result.
_MAX_IGNORED = 500


# ---------------------------------------------------------------------------
# Conversion result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ConversionResult:
    """Structured result from :func:`run_conversion` and
    :func:`run_conversion_to_new_directory`.

    All fields are safe to serialise with ``json.dumps`` after calling
    :func:`conversion_result_to_dict`.

    Attributes
    ----------
    input_dir:
        Resolved absolute path of the input directory.
    output_parent_dir:
        The user-selected parent save location.  For legacy
        :func:`run_conversion` calls this is the same as ``output_dir``.
    output_dir:
        The actual output directory where files were written.  For safe
        desktop conversions this is a newly created child of
        ``output_parent_dir``; for legacy calls it equals ``output_parent_dir``.
    files_found, emails_parsed, attachments, ai_chunks, boilerplate_assets,
    warnings, errors:
        Pipeline summary counts.
    zip_path:
        Path to the generated ZIP archive, if present.
    error_report_path:
        Path to ``error_report.md``, if errors occurred.
    success:
        ``True`` when the pipeline completed without an unhandled exception.
    """

    input_dir: Path
    output_parent_dir: Path
    output_dir: Path
    files_found: int
    emails_parsed: int
    attachments: int
    ai_chunks: int
    boilerplate_assets: int
    warnings: int
    errors: int
    zip_path: Union[Path, None]
    error_report_path: Union[Path, None]
    success: bool


# ---------------------------------------------------------------------------
# Scan directory (preflight)
# ---------------------------------------------------------------------------

def scan_directory(
    input_dir: Union[Path, str],
) -> PreflightResult:
    """Scan *input_dir* and return a :class:`PreflightResult` summary.

    No email parsing is performed.  Only filenames and sizes are inspected.

    Parameters
    ----------
    input_dir:
        Path to the folder to scan.

    Raises
    ------
    FileNotFoundError
        When *input_dir* does not exist.
    NotADirectoryError
        When *input_dir* exists but is not a directory.
    """
    input_dir = Path(input_dir).resolve()

    if not input_dir.exists():
        raise FileNotFoundError(
            f"Input directory does not exist: {input_dir}"
        )
    if not input_dir.is_dir():
        raise NotADirectoryError(
            f"Input path is not a directory: {input_dir}"
        )

    total_files = 0
    supported_files = 0
    msg_files = 0
    eml_files = 0
    total_supported_size = 0
    largest_supported_file_size = 0
    ignored_files: list[str] = []

    for path in input_dir.rglob("*"):
        if not path.is_file():
            continue

        total_files += 1
        ext = path.suffix.lower()

        if ext in SUPPORTED_EXTENSIONS:
            supported_files += 1
            size = path.stat().st_size
            total_supported_size += size
            if size > largest_supported_file_size:
                largest_supported_file_size = size
            if ext == ".msg":
                msg_files += 1
            elif ext == ".eml":
                eml_files += 1
        else:
            if len(ignored_files) < _MAX_IGNORED:
                try:
                    rel = str(path.relative_to(input_dir))
                except ValueError:
                    rel = path.name
                ignored_files.append(rel)

    unsupported_files = total_files - supported_files

    return PreflightResult(
        input_dir=input_dir,
        total_files=total_files,
        supported_files=supported_files,
        msg_files=msg_files,
        eml_files=eml_files,
        unsupported_files=unsupported_files,
        total_supported_size=total_supported_size,
        largest_supported_file_size=largest_supported_file_size,
        ignored_files=tuple(ignored_files),
        ready=supported_files >= 1,
    )


# ---------------------------------------------------------------------------
# Safe unique output directory allocator (Part A)
# ---------------------------------------------------------------------------

def create_unique_run_directory(
    output_parent_dir: Union[Path, str],
    *,
    date: Union[_date, None] = None,
) -> Path:
    """Atomically create and return a new unique numbered run directory.

    The parent directory is never modified — only a new child directory is
    created.  No existing file or directory in the parent is touched.

    Naming format::

        email-to-ai-YYYY-MM-DD-output-N

    where N starts at 1 and increments until a name that does not yet exist
    is found.  The directory is created atomically with ``mkdir(exist_ok=False)``
    so that concurrent callers always receive distinct directories.

    Parameters
    ----------
    output_parent_dir:
        The user-selected parent save location.  Must exist and be a
        directory.  Its existing contents are never examined beyond
        candidate name probing.
    date:
        The date to use for naming.  Defaults to today's local date.
        Useful for deterministic testing.

    Returns
    -------
    Path
        The newly created (empty) run directory.

    Raises
    ------
    FileNotFoundError
        When *output_parent_dir* does not exist.
    NotADirectoryError
        When *output_parent_dir* is a file, not a directory.
    RuntimeError
        After an excessive number of attempts (guards against infinite loops
        in unexpected filesystem conditions).
    """
    parent = Path(output_parent_dir).resolve()

    if not parent.exists():
        raise FileNotFoundError(
            f"Save location does not exist: {parent}"
        )
    if not parent.is_dir():
        raise NotADirectoryError(
            f"Save location is not a directory: {parent}"
        )

    today = date if date is not None else _date.today()
    date_str = today.strftime("%Y-%m-%d")

    _MAX_ATTEMPTS = 10_000  # safety guard against infinite loops
    for n in count(1):
        if n > _MAX_ATTEMPTS:
            raise RuntimeError(
                f"Could not allocate a unique run directory under {parent} "
                f"after {_MAX_ATTEMPTS} attempts."
            )
        candidate = parent / f"email-to-ai-{date_str}-output-{n}"
        try:
            candidate.mkdir(exist_ok=False)
            return candidate
        except FileExistsError:
            continue


# ---------------------------------------------------------------------------
# Safe desktop conversion (Part B)
# ---------------------------------------------------------------------------

def run_conversion_to_new_directory(
    input_dir: Union[Path, str],
    output_parent_dir: Union[Path, str],
    *,
    progress: Union[ProgressCallback, None] = None,
) -> ConversionResult:
    """Convert an email archive to a new unique child of *output_parent_dir*.

    This is the **only** function that should be called from the Tauri
    desktop conversion path.

    Safety invariants
    -----------------
    * *output_parent_dir* is NEVER cleared.
    * All existing files in *output_parent_dir* are untouched.
    * A new numbered child directory is created atomically before any
      pipeline work begins.
    * The pipeline is called with ``clear_output=False``.
    * The pipeline only writes inside the newly created child directory.
    * No call to ``shutil.rmtree``, ``unlink``, or ``remove`` is made on
      *output_parent_dir* or any of its pre-existing contents.

    Parameters
    ----------
    input_dir:
        Path to the folder containing ``.msg`` / ``.eml`` files.
    output_parent_dir:
        The user-selected parent save location.  A new child directory
        named ``email-to-ai-YYYY-MM-DD-output-N`` will be created here.
    progress:
        Optional progress callback.  Not yet wired to pipeline internals.

    Returns
    -------
    ConversionResult
        Includes both ``output_parent_dir`` (the user-selected location)
        and ``output_dir`` (the newly created run directory).

    Raises
    ------
    FileNotFoundError
        When *input_dir* does not exist.
    NotADirectoryError
        When *input_dir* or *output_parent_dir* is not a directory.
    ValueError
        When *input_dir* equals *output_parent_dir*, or when
        *output_parent_dir* is located inside *input_dir*.
    """
    input_dir = Path(input_dir).resolve()
    output_parent_dir = Path(output_parent_dir).resolve()

    # --- Validate input ---
    if not input_dir.exists():
        raise FileNotFoundError(
            f"Input directory does not exist: {input_dir}"
        )
    if not input_dir.is_dir():
        raise NotADirectoryError(
            f"Input path is not a directory: {input_dir}"
        )

    # --- Validate output parent ---
    if not output_parent_dir.exists():
        raise FileNotFoundError(
            f"Save location does not exist: {output_parent_dir}"
        )
    if not output_parent_dir.is_dir():
        raise NotADirectoryError(
            f"Save location is not a directory: {output_parent_dir}"
        )

    # --- Safety: reject self-referential paths ---
    if input_dir == output_parent_dir:
        raise ValueError(
            "Save location must not be the same as the input directory. "
            f"Both resolved to: {input_dir}"
        )

    # --- Safety: reject output parent inside input directory ---
    try:
        output_parent_dir.relative_to(input_dir)
        raise ValueError(
            f"Save location ({output_parent_dir}) must not be located "
            f"inside the input directory ({input_dir})."
        )
    except ValueError as exc:
        # relative_to() raises ValueError when output is NOT inside input —
        # that is the normal safe case.  Re-raise only if we set the message.
        if "must not be located inside" in str(exc):
            raise

    # --- Atomically create the run directory ---
    run_dir = create_unique_run_directory(output_parent_dir)

    # --- Run pipeline (never clear) ---
    pipeline_summary = process_directory(
        input_dir=input_dir,
        output_dir=run_dir,
        clear_output=False,  # NEVER clear — run_dir is fresh and empty
        progress=progress,
    )

    # --- Derive additional counts from output ---
    ai_chunks = _count_files_in_dir(run_dir / "ai_chunks")
    boilerplate_assets = _count_files_in_dir(run_dir / "boilerplate_assets")
    warnings_count = _count_warnings_from_manifest(run_dir / "manifest.csv")

    # --- ZIP path (must be inside run_dir) ---
    raw_zip = pipeline_summary.get("zip_path", "")
    zip_path: Union[Path, None] = None
    if raw_zip:
        candidate = Path(raw_zip)
        # Verify the ZIP is inside the run directory, not the parent
        try:
            candidate.relative_to(run_dir)
            if candidate.exists():
                zip_path = candidate
        except ValueError:
            pass  # ZIP outside run_dir — ignore (should not happen)

    # --- Error report path ---
    error_report_path: Union[Path, None] = None
    er_candidate = run_dir / "error_report.md"
    if er_candidate.exists():
        try:
            text = er_candidate.read_text(encoding="utf-8")
            if "No errors." not in text or pipeline_summary.get("errors", 0) > 0:
                error_report_path = er_candidate
        except OSError:
            pass

    return ConversionResult(
        input_dir=input_dir,
        output_parent_dir=output_parent_dir,
        output_dir=run_dir,
        files_found=pipeline_summary.get("files_found", 0),
        emails_parsed=pipeline_summary.get("emails_parsed", 0),
        attachments=pipeline_summary.get("attachments", 0),
        ai_chunks=ai_chunks,
        boilerplate_assets=boilerplate_assets,
        warnings=warnings_count,
        errors=pipeline_summary.get("errors", 0),
        zip_path=zip_path,
        error_report_path=error_report_path,
        success=True,
    )


# ---------------------------------------------------------------------------
# Legacy conversion (retained for CLI and Streamlit compatibility)
# ---------------------------------------------------------------------------

def run_conversion(
    input_dir: Union[Path, str],
    output_dir: Union[Path, str],
    *,
    clear: bool = True,
    progress: Union[ProgressCallback, None] = None,
) -> ConversionResult:
    """Convert an email archive and return a :class:`ConversionResult`.

    .. warning::
        This function accepts an exact output directory and an optional
        ``clear`` flag.  **Do not call this from the Tauri desktop
        conversion path.**  Use :func:`run_conversion_to_new_directory`
        instead, which creates a safe unique child directory and always
        passes ``clear=False`` to the pipeline.

    Delegates all conversion logic to the existing
    :func:`~email_to_ai.pipeline.process_directory` pipeline without
    duplicating any parser, cleaner, or exporter logic.

    Parameters
    ----------
    input_dir:
        Path to the folder containing ``.msg`` / ``.eml`` files.
    output_dir:
        Path where output will be written.
    clear:
        If ``True``, the output directory is cleared before processing
        (except ``.gitkeep`` files).
    progress:
        Optional progress callback.  **Not yet wired to pipeline internals.**

    Returns
    -------
    ConversionResult

    Raises
    ------
    FileNotFoundError
        When *input_dir* does not exist.
    NotADirectoryError
        When *input_dir* exists but is not a directory.
    ValueError
        When *output_dir* is an empty string.
    """
    input_dir = Path(input_dir).resolve()
    output_dir = Path(output_dir).resolve()

    if not str(output_dir).strip():
        raise ValueError("output_dir must not be empty")

    if not input_dir.exists():
        raise FileNotFoundError(
            f"Input directory does not exist: {input_dir}"
        )
    if not input_dir.is_dir():
        raise NotADirectoryError(
            f"Input path is not a directory: {input_dir}"
        )

    pipeline_summary = process_directory(
        input_dir=input_dir,
        output_dir=output_dir,
        clear_output=clear,
        progress=progress,
    )

    ai_chunks = _count_files_in_dir(output_dir / "ai_chunks")
    boilerplate_assets = _count_files_in_dir(output_dir / "boilerplate_assets")
    warnings_count = _count_warnings_from_manifest(output_dir / "manifest.csv")

    raw_zip = pipeline_summary.get("zip_path", "")
    zip_path: Union[Path, None] = None
    if raw_zip:
        candidate = Path(raw_zip)
        if candidate.exists():
            zip_path = candidate

    error_report_path: Union[Path, None] = None
    er_candidate = output_dir / "error_report.md"
    if er_candidate.exists():
        try:
            text = er_candidate.read_text(encoding="utf-8")
            if "No errors." not in text or pipeline_summary.get("errors", 0) > 0:
                error_report_path = er_candidate
        except OSError:
            pass

    return ConversionResult(
        input_dir=input_dir,
        output_parent_dir=output_dir,
        output_dir=output_dir,
        files_found=pipeline_summary.get("files_found", 0),
        emails_parsed=pipeline_summary.get("emails_parsed", 0),
        attachments=pipeline_summary.get("attachments", 0),
        ai_chunks=ai_chunks,
        boilerplate_assets=boilerplate_assets,
        warnings=warnings_count,
        errors=pipeline_summary.get("errors", 0),
        zip_path=zip_path,
        error_report_path=error_report_path,
        success=True,
    )


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------

def preflight_result_to_dict(result: PreflightResult) -> dict:
    """Convert a :class:`PreflightResult` to a JSON-safe ``dict``."""
    return {
        "input_dir": str(result.input_dir),
        "total_files": result.total_files,
        "supported_files": result.supported_files,
        "msg_files": result.msg_files,
        "eml_files": result.eml_files,
        "unsupported_files": result.unsupported_files,
        "total_supported_size": result.total_supported_size,
        "largest_supported_file_size": result.largest_supported_file_size,
        "ignored_files": list(result.ignored_files),
        "ready": result.ready,
    }


def conversion_result_to_dict(result: ConversionResult) -> dict:
    """Convert a :class:`ConversionResult` to a JSON-safe ``dict``.

    Includes both ``output_parent_dir`` (user-selected save location) and
    ``output_dir`` (the actual newly created run directory).
    """
    return {
        "input_dir": str(result.input_dir),
        "output_parent_dir": str(result.output_parent_dir),
        "output_dir": str(result.output_dir),
        "files_found": result.files_found,
        "emails_parsed": result.emails_parsed,
        "attachments": result.attachments,
        "ai_chunks": result.ai_chunks,
        "boilerplate_assets": result.boilerplate_assets,
        "warnings": result.warnings,
        "errors": result.errors,
        "zip_path": str(result.zip_path) if result.zip_path is not None else None,
        "error_report_path": (
            str(result.error_report_path)
            if result.error_report_path is not None
            else None
        ),
        "success": result.success,
    }


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _count_files_in_dir(directory: Path) -> int:
    """Return the number of regular files directly inside *directory*."""
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.iterdir() if p.is_file())


def _count_warnings_from_manifest(manifest_path: Path) -> int:
    """Count emails that had at least one parser warning."""
    if not manifest_path.exists():
        return 0

    count_warnings = 0
    try:
        with manifest_path.open(newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            if header is None:
                return 0
            try:
                warnings_col = header.index("warnings")
            except ValueError:
                return 0
            for row in reader:
                if len(row) > warnings_col and row[warnings_col].strip():
                    count_warnings += 1
    except (OSError, csv.Error):
        pass

    return count_warnings

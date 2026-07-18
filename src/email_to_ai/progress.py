"""
email_to_ai.progress
====================

Neutral progress data types to avoid circular dependencies between
application.py and pipeline.py.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Union


@dataclass(frozen=True)
class ProgressEvent:
    """Describes one step of a running conversion for UI progress displays.

    Stages (in order): ``discovering`` → ``parsing`` → ``exporting`` →
    ``packaging`` → ``complete``.

    ``current`` and ``total`` are ``None`` when the stage has no meaningful
    unit count (e.g. ``complete``).  ``filename`` is ``None`` when no
    individual file is being processed at this moment.
    """

    stage: str
    current: Union[int, None] = None
    total: Union[int, None] = None
    filename: Union[str, None] = None
    message: Union[str, None] = None


# A progress callback receives one ProgressEvent per pipeline step.
# The default for all public functions is None (no-op).
ProgressCallback = Callable[[ProgressEvent], None]

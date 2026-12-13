"""Progress reporting and cooperative cancellation shared by every long operation."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol

# (stage, done, total, message): ``total`` is 0 when unknown. Stage ``warn`` carries a warning.
ProgressFn = Callable[[str, int, int, str], None]


def no_progress(stage: str, done: int, total: int, message: str) -> None:
    """A ``ProgressFn`` that ignores everything."""


class Cancelled(Exception):
    """Raised inside a service when its :class:`CancelToken` was triggered."""


class EventFlag(Protocol):
    def set(self) -> None: ...
    def is_set(self) -> bool: ...


class CancelToken:
    """Thread-safe flag a UI sets to stop a running operation at its next checkpoint."""

    def __init__(self, event: EventFlag | None = None) -> None:
        self._event = event if event is not None else threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        """Raise :class:`Cancelled` if cancellation was requested."""
        if self._event.is_set():
            raise Cancelled


def message_sink(progress: ProgressFn, stage: str) -> Callable[[str], None]:
    """Adapt a ``ProgressFn`` to the ``Callable[[str], None]`` the engine modules use."""

    def say(message: str) -> None:
        progress(stage, 0, 0, message)

    return say

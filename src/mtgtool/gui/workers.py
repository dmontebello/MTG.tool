"""Cancellable service calls with queued delivery to the Qt main thread."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot

from mtgtool.services.desktop import worker_session
from mtgtool.services.progress import Cancelled, CancelToken, ProgressFn
from mtgtool.services.session import Session

type Operation = Callable[[Session, ProgressFn, CancelToken], Any]


def format_duration(seconds: float) -> str:
    whole_seconds = int(seconds)
    if whole_seconds < 60:
        return f"{whole_seconds} s"
    minutes, remaining_seconds = divmod(whole_seconds, 60)
    if minutes < 60:
        return f"{minutes} min {remaining_seconds} s"
    hours, remaining_minutes = divmod(minutes, 60)
    return f"{hours} h {remaining_minutes} min"


def progress_text(message: str, done: int, total: int, elapsed_s: float) -> str:
    if total > 0:
        if done == 0:
            return f"{message} · 0/{total} (0%)"
        pct = done * 100 // total
        rest = elapsed_s * (total - done) / done
        return f"{message} · {done}/{total} ({pct}%) · circa {format_duration(rest)} alla fine"
    return f"{message} · {format_duration(elapsed_s)}" if elapsed_s >= 1 else message


class Signals(QObject):
    progress = Signal(str, int, int, str)
    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class Worker(QRunnable):
    def __init__(self, title: str, operation: Operation) -> None:
        super().__init__()
        self.title = title
        self.operation = operation
        self.signals = Signals()
        self.token = CancelToken()

    def cancel(self) -> None:
        self.token.cancel()

    def progress(self, stage: str, done: int, total: int, message: str) -> None:
        self.token.check()
        self.signals.progress.emit(stage, done, total, message)

    @Slot()
    def run(self) -> None:
        try:
            self.progress("", 0, 0, self.title)
            with worker_session(self.token) as session:
                value = self.operation(session, self.progress, self.token)
            self.signals.result.emit(value)
        except Cancelled:
            pass
        except Exception as exc:
            if not self.token.cancelled:
                logging.exception("%s", self.title)
                self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class Jobs(QObject):
    status = Signal(str, int, int)
    error = Signal(str)
    idle = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.active: dict[str, Worker] = {}
        self.quiet: set[str] = set()  # keys of the jobs that stay out of the status bar
        self.pool = QThreadPool.globalInstance()

    def start(
        self,
        key: str,
        title: str,
        operation: Operation,
        result: Callable[[Any], object] | None = None,
        *,
        quiet: bool = False,
    ) -> Worker:
        self.cancel(key)
        self.quiet.discard(key)
        if quiet:
            self.quiet.add(key)
        job = Worker(title, operation)
        self.active[key] = job
        started = time.monotonic()
        queued = Qt.ConnectionType.QueuedConnection

        def current() -> bool:
            return self.active.get(key) is job and not job.token.cancelled

        def progress(stage: str, done: int, total: int, message: str) -> None:
            if current() and not quiet:  # a quiet job never shows the progress bar
                self.status.emit(
                    progress_text(message or title, done, total, time.monotonic() - started),
                    done,
                    total,
                )

        def finish() -> None:
            if self.active.get(key) is job:
                del self.active[key]
            loud = [j for k, j in self.active.items() if k not in self.quiet]
            if loud:
                self.status.emit(loud[-1].title, 0, 0)
            else:
                self.idle.emit()

        job.signals.progress.connect(progress, queued)
        job.signals.result.connect(
            lambda value: result(value) if current() and result else None, queued
        )
        job.signals.error.connect(lambda msg: self.error.emit(msg) if current() else None, queued)
        job.signals.finished.connect(finish, queued)
        if not quiet:
            self.status.emit(title, 0, 0)
        self.pool.start(job)
        return job

    def cancel(self, key: str | None = None) -> None:
        if key is None:
            for job in self.active.values():
                job.cancel()
        elif key in self.active:
            self.active[key].cancel()

"""Download card images when the user selects a card or rests the mouse on it (S09, S10).

A card selected for ``gui.image_fetch_delay_ms``, or under a mouse that stays still for
``gui.image_hover_delay_ms``, gets its single image downloaded (one download at a time, only the
last request waits, at most ``gui.image_downloads_per_minute`` real downloads a minute). If
``images.prefetch_decks`` is on, the images of the cards of the user's decks are also downloaded in
the background, one at a time. Nothing here runs when images are switched off, and the catalogue
is never downloaded in bulk.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QAbstractItemView, QToolTip

from mtgtool.services import cards, images
from mtgtool.services.progress import CancelToken

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow
    from mtgtool.services.progress import ProgressFn
    from mtgtool.services.session import Session

KEY = "image-fetch"
PREFETCH_KEY = "image-prefetch"
WINDOW_S = 60.0


class ImageFetcher(QObject):
    fetched = Signal(str, object)  # card name, Path

    def __init__(self, window: MainWindow, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(window)
        self.window = window
        self.clock = clock
        self.name = ""
        self.delay_ms = 0
        self.busy = False
        self.waiting = ""  # the last request that came while a download was running
        self.downloads: deque[float] = deque()  # moments of the real downloads (last minute)
        self.prefetch_queue: list[str] = []
        self.prefetch_run = 0
        self.lock = threading.Lock()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)

    def enabled(self) -> bool:
        lib = self.window.library
        return bool(lib and lib.settings.images.enabled)

    def request(self, name: str) -> None:
        """A card was selected: after the delay, fetch its image (if missing)."""
        self.schedule(name, "image_fetch_delay_ms")

    def hover(self, name: str) -> None:
        """The mouse rests on a card: after the delay, fetch its image (if missing)."""
        self.schedule(name, "image_hover_delay_ms")

    def schedule(self, name: str, delay: str) -> None:
        self.timer.stop()
        if not name or not self.enabled():
            return
        assert self.window.library is not None
        self.name = name
        self.delay_ms = getattr(self.window.library.gui, delay)
        self.timer.start(self.delay_ms)

    def allow_download(self) -> bool:
        """True (and the download is counted) if fewer than the cap were made in the last minute."""
        assert self.window.library is not None
        cap = self.window.library.gui.image_downloads_per_minute
        with self.lock:
            now = self.clock()
            while self.downloads and now - self.downloads[0] >= WINDOW_S:
                self.downloads.popleft()
            if len(self.downloads) >= cap:
                return False
            self.downloads.append(now)
            return True

    def start(self) -> None:
        name = self.name
        if self.busy:
            self.waiting = name  # only the last request waits
            return
        self.busy = True
        self.waiting = ""

        def work(session: object, progress: object, cancel: CancelToken) -> tuple[str, Path | None]:
            card = cards.find_card(session, name)  # type: ignore[arg-type]
            path = images.image_file(session, card.oracle_id)  # type: ignore[arg-type]
            if path is None or (not path.is_file() and not self.allow_download()):
                return name, None  # no image, or over the cap: ignored without a message
            result = images.fetch_image(session, card.oracle_id, cancel)  # type: ignore[arg-type]
            return name, result.path

        self.window.jobs.start(KEY, f"Immagine: {name}", work, self.done, quiet=True)

    def done(self, value: tuple[str, Path | None]) -> None:
        name, path = value
        self.busy = False
        if path is not None:
            self.fetched.emit(name, Path(path))
        if self.waiting:
            self.name, self.waiting = self.waiting, ""
            self.start()

    def prefetch(self) -> None:
        """Download in the background the images missing for the cards of the user's decks."""
        self.prefetch_run += 1
        self.prefetch_queue = []
        lib = self.window.library
        if lib is None or not (lib.settings.images.enabled and lib.settings.images.prefetch_decks):
            self.window.jobs.cancel(PREFETCH_KEY)
            return
        run = self.prefetch_run
        first = self.window.name
        self.window.jobs.start(
            PREFETCH_KEY,
            "Immagini dei mazzi",
            lambda session, _progress, _cancel: images.prefetch_list(session, first),
            lambda oids: self.prefetch_start(run, oids),
            quiet=True,
        )

    def prefetch_start(self, run: int, oids: list[str]) -> None:
        if run != self.prefetch_run:
            return
        self.prefetch_queue = list(oids)
        self.prefetch_next(run)

    def prefetch_next(self, run: int) -> None:
        if run != self.prefetch_run or not self.prefetch_queue:
            return
        oid = self.prefetch_queue.pop(0)
        gap_ms = self.window.require_library().gui.image_prefetch_gap_ms

        def work(session: Session, _progress: ProgressFn, cancel: CancelToken) -> None:
            images.fetch_image(session, oid, cancel)

        self.window.jobs.start(
            PREFETCH_KEY,
            "Immagini dei mazzi",
            work,
            lambda _value: QTimer.singleShot(gap_ms, lambda: self.prefetch_next(run)),
            quiet=True,
        )


class HoverImages(QObject):
    """Mouse resting on a card: start its image download, show the tooltip when it arrives."""

    def __init__(
        self,
        fetcher: ImageFetcher,
        view: QAbstractItemView,
        name_at: Callable[[QModelIndex], str | None],
    ) -> None:
        super().__init__(view)
        self.fetcher = fetcher
        self.view = view
        self.name_at = name_at
        self.last = ""
        view.viewport().setMouseTracking(True)
        view.viewport().installEventFilter(self)
        fetcher.fetched.connect(self.arrived)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseMove:
            name = self.name_at(self.view.indexAt(event.position().toPoint())) or ""  # type: ignore[attr-defined]
            if name and name != self.last:
                self.fetcher.hover(name)
            self.last = name
        elif event.type() == QEvent.Type.Leave:
            self.last = ""
        return False

    def arrived(self, name: str, _path: object) -> None:
        QTimer.singleShot(0, lambda: self.show_tip(name))

    def show_tip(self, name: str) -> None:
        """Show the tooltip again if the mouse is still on that card (its text was just updated)."""
        viewport = self.view.viewport()
        if not viewport.isVisible():
            return
        pos: QPoint = QCursor.pos()
        local = viewport.mapFromGlobal(pos)
        if not viewport.rect().contains(local):
            return
        index = self.view.indexAt(local)
        if index.isValid() and self.name_at(index) == name:
            tip = index.data(Qt.ItemDataRole.ToolTipRole)
            if tip and tip != index.data(Qt.ItemDataRole.DisplayRole):
                QToolTip.showText(pos, str(tip), viewport)

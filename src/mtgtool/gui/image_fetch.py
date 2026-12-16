"""Download a card image when a card stays selected (S09).

Only a selection that stays still for ``gui.image_fetch_delay_ms`` starts a download, so moving
through a list with the arrow keys does not download every row. Nothing here runs when images are
switched off, and the mouse passing over a name never downloads anything.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer, Signal

from mtgtool.services import cards, images

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow

KEY = "image-fetch"


class ImageFetcher(QObject):
    fetched = Signal(str, object)  # card name, Path

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.name = ""
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)

    def enabled(self) -> bool:
        lib = self.window.library
        return bool(lib and lib.settings.images.enabled)

    def request(self, name: str) -> None:
        """A card was selected: after the delay, fetch its image (if missing)."""
        self.timer.stop()
        if not name or not self.enabled():
            return
        self.name = name
        assert self.window.library is not None
        self.timer.start(self.window.library.gui.image_fetch_delay_ms)

    def start(self) -> None:
        name = self.name

        def work(
            session: object, progress: object, cancel: object
        ) -> tuple[str, images.ImageResult]:
            card = cards.find_card(session, name)  # type: ignore[arg-type]
            return name, images.fetch_image(session, card.oracle_id, cancel)  # type: ignore[arg-type]

        self.window.jobs.start(KEY, f"Immagine: {name}", work, self.done, quiet=True)

    def done(self, value: tuple[str, images.ImageResult]) -> None:
        name, result = value
        if result.path is not None:
            self.fetched.emit(name, Path(result.path))

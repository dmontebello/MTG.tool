from __future__ import annotations

import logging
import sys
from importlib import resources

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from mtgtool.gui.main_window import MainWindow
from mtgtool.services.desktop import log_directory


def install_italian(app: QApplication) -> bool:
    """Install the Italian translations for Qt's standard widgets."""
    translator = QTranslator(app)
    locale = QLocale(QLocale.Language.Italian, QLocale.Country.Italy)
    translations_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not translator.load(locale, "qtbase", "_", translations_path):
        logging.warning("Could not load Italian Qt translations from %s", translations_path)
        return False
    app.installTranslator(translator)
    return True


def application() -> QApplication:
    # Let queued Qt slots run between short stretches of CPU-bound simulation.
    sys.setswitchinterval(0.001)
    app = QApplication(sys.argv)
    install_italian(app)
    app.setApplicationName("MTGtool")
    icon = resources.files("mtgtool.gui") / "assets" / "mtgtool.png"
    with resources.as_file(icon) as path:
        app.setWindowIcon(QIcon(str(path)))
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    return app


def main() -> int:
    logging.basicConfig(
        filename=log_directory() / "desktop.log",
        encoding="utf-8",
        format="%(asctime)s %(levelname)s %(message)s",
        level=logging.DEBUG if "--debug" in sys.argv else logging.WARNING,
    )
    app = application()
    window = MainWindow()
    window.show()
    return app.exec()

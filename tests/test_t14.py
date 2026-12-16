from PySide6.QtCore import QCoreApplication, QTranslator
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from mtgtool.gui.app import install_italian
from mtgtool.gui.dialogs import images_text
from mtgtool.gui.labels import megabytes


def test_megabytes() -> None:
    assert megabytes(0) == "0,0 MB"
    assert megabytes(int(41.2 * 1024**2)) == "41,2 MB"
    assert megabytes(int(7549.5 * 1024**2)) == "7.549,5 MB"


def test_images_text_unchanged() -> None:
    assert images_text(0, 0) == "Immagini: 0 file, 0,0 MB"
    assert images_text(312, int(41.2 * 1024**2)) == "Immagini: 312 file, 41,2 MB"


def test_qt_buttons_in_italian(qtbot: QtBot) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    try:
        assert install_italian(app) is True
        yes = QCoreApplication.translate("QPlatformTheme", "&Yes")
        assert yes != "&Yes"
        assert "S" in yes
    finally:
        for translator in app.findChildren(QTranslator):
            app.removeTranslator(translator)

from pytestqt.qtbot import QtBot

from mtgtool.gui.help import GuideDialog, about_text, guide_path


def test_guide_file_exists() -> None:
    assert guide_path().exists()


def test_guide_dialog_renders(qtbot: QtBot) -> None:
    dialog = GuideDialog()
    qtbot.addWidget(dialog)
    assert "Suggerimenti budget" in dialog.view.toPlainText()


def test_about_has_version() -> None:
    from mtgtool import __version__

    assert __version__ in about_text()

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


def test_help_is_one_button_with_a_menu_and_f1(qtbot: QtBot) -> None:
    from mtgtool.gui.topbar import TopBar

    calls: list[str] = []
    bar = TopBar(
        lambda: None, lambda: None, lambda: None, lambda: calls.append("guide"),
        lambda: calls.append("about"),
    )  # fmt: skip
    qtbot.addWidget(bar)
    texts = [a.text() for a in bar.help_menu.actions()]
    assert texts == ["Guida utente (F1)", "Informazioni su MTGtool"]
    bar.help_menu.actions()[0].trigger()
    bar.help_menu.actions()[1].trigger()
    assert calls == ["guide", "about"]

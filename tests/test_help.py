from pytestqt.qtbot import QtBot

from mtgtool.gui.help import ChangelogDialog, GuideDialog, about_text, changelog_path, guide_path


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
        lambda: calls.append("news"), lambda: calls.append("about"),
    )  # fmt: skip
    qtbot.addWidget(bar)
    texts = [a.text() for a in bar.help_menu.actions()]
    assert texts == ["Guida utente (F1)", "Novità", "Informazioni su MTGtool"]
    for action in bar.help_menu.actions():
        action.trigger()
    assert calls == ["guide", "news", "about"]


def test_changelog_file_exists() -> None:
    assert changelog_path().exists()


def test_changelog_lists_this_version(qtbot: QtBot) -> None:
    from mtgtool import __version__

    dialog = ChangelogDialog()
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Novità"
    assert f"{__version__} —" in dialog.view.toPlainText()

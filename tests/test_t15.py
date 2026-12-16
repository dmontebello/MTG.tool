from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401

from mtgtool.gui.main_window import MainWindow


@pytest.fixture
def search_result(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[MainWindow, list[str]]]:
    window, _ = open_window(qtbot)
    requested: list[str] = []
    monkeypatch.setattr(window.fetcher, "request", requested.append)
    window.deck_area.results.fill([("Sol Ring", "1,00 €", "", "")])
    window.deck_area.results.selectRow(0)
    yield window, requested
    window.close()


def test_result_menu_has_open_and_add(search_result: tuple[MainWindow, list[str]]) -> None:
    window, _ = search_result
    menu = window.deck_area.result_menu()
    assert [action.text() for action in menu.actions()] == [
        "Apri scheda carta",
        "Aggiungi al mazzo",
    ]


def test_open_result_opens_the_detail(
    search_result: tuple[MainWindow, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    window, _ = search_result
    opened: list[str] = []
    monkeypatch.setattr(
        "mtgtool.gui.deck_area.open_detail", lambda _window, name: opened.append(name)
    )
    window.deck_area.open_result()
    assert opened == ["Sol Ring"]


def test_selecting_a_result_requests_its_image(search_result: tuple[MainWindow, list[str]]) -> None:
    _, requested = search_result
    assert requested == ["Sol Ring"]


def test_double_click_opens_the_detail(
    search_result: tuple[MainWindow, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    window, _ = search_result
    opened: list[str] = []
    monkeypatch.setattr(
        "mtgtool.gui.deck_area.open_detail", lambda _window, name: opened.append(name)
    )
    results = window.deck_area.results
    results.doubleClicked.emit(results.model().index(0, 0))
    assert opened == ["Sol Ring"]
    assert window.deck_area.moves == []

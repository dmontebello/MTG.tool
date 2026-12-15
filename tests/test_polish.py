"""T08: small fixes after 0.3.0 (counts, combo names, dates, status bar, CLI classification)."""

from __future__ import annotations

import io
import re

import pytest
from pytestqt.qtbot import QtBot
from rich.console import Console
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool import cli_common
from mtgtool.gui.suggestions_area import (
    REASON_COLUMN,
    REASON_MIN_WIDTH,
    SuggestionTable,
    count_text,
    unique,
)
from mtgtool.gui.widgets import last_sync, local_time
from mtgtool.optimize.suggestions import Suggestion

PILLARS0 = {"Consistency": 0.0, "Efficiency": 0.0, "Interaction": 0.0, "Win": 0.0}


def suggestion(
    number: int,
    kind: str,
    out: tuple[str | None, int],
    into: tuple[str | None, int],
    with_base: bool = False,
) -> Suggestion:
    return Suggestion(
        number,
        kind,
        out[0],
        out[1],
        into[0],
        into[1],
        "motivo " * 12,
        0,
        0.0,
        0.0,
        dict(PILLARS0),
        0.0,
        0.0,
        0,
        with_base,
    )


def test_count_text_says_how_many_basic_lands_leave() -> None:
    items = [suggestion(i, "swap", (f"Out {i}", 1), (f"In {i}", 1)) for i in range(1, 21)]
    items += [suggestion(20 + i, "in", (None, 0), (f"New {i}", 1), True) for i in range(1, 17)]
    items.append(suggestion(37, "basic", ("Plains", 16), (None, 0)))
    text = count_text(items, 20)
    assert text == (
        "37 suggerimenti · 20 cambi su 20 consentiti, terre base escluse "
        "· 36 tolte (16 terre base), 36 aggiunte"
    )
    assert (
        count_text(items[:2], 0)
        == "2 suggerimenti · 2 cambi, terre base escluse · 2 tolte, 2 aggiunte"
    )


def test_combo_names_are_listed_once() -> None:
    assert unique(["Mikaeus", "Reveillark", "Mikaeus", "Mikaeus"]) == ["Mikaeus", "Reveillark"]


def test_sync_dates_are_shown_as_day_month_year_hour_minute() -> None:
    text = local_time("2026-12-13T22:41:05.123456+00:00")
    assert re.fullmatch(r"\d\d/\d\d/2026 \d\d:\d\d", text)
    assert local_time("—") == "—"
    dates = ["2026-12-01T10:00:00+00:00", "—", "2026-12-13T22:41:05.123456+00:00"]
    assert last_sync(dates) == text
    assert last_sync(["—"]) == ""


def test_cli_prints_classification_start_and_end_only(monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr(cli_common, "err", Console(file=buffer, width=200))
    cli_common.progress_printer("classify", 0, 1000, "inizio")
    for done in (200, 400, 600, 800):
        cli_common.progress_printer("classify", done, 1000, "Classificazione carte")
    cli_common.progress_printer("classify", 1000, 1000, "fine")
    assert buffer.getvalue().splitlines() == ["inizio", "fine"]


def test_reason_column_keeps_its_room(qtbot: QtBot) -> None:
    """The width is measured on the fixed columns, so the test holds with any font."""
    table = SuggestionTable()
    qtbot.addWidget(table)
    table.show()
    long = "Una carta dal nome davvero molto lungo, più lungo della colonna"
    table.fill([suggestion(1, "swap", (long, 1), (long, 1))])
    header = table.horizontalHeader()
    others = sum(
        header.sectionSize(c) for c in range(table.columnCount()) if c not in (3, 4, REASON_COLUMN)
    )
    frame = table.width() - table.viewport().width()
    table.resize(frame + others + REASON_MIN_WIDTH + 200, 400)  # names would want 2 × 130
    qtbot.wait(50)
    assert table.columnWidth(REASON_COLUMN) >= REASON_MIN_WIDTH
    assert table.columnWidth(3) <= 100 and table.columnWidth(4) <= 100
    assert table.horizontalScrollBar().maximum() == 0


@pytest.mark.usefixtures("desktop_deck")
def test_cancel_button_only_while_something_runs(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    assert window.cancel_button.isHidden()
    window.activity("Lavoro in corso", 1, 3)
    assert not window.cancel_button.isHidden()
    window.idle()
    assert window.cancel_button.isHidden()
    assert "T" not in window.message.text().removeprefix("Ultimo sync · ")
    assert not errors
    window.close()

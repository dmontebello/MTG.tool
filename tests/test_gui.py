import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton
from pytestqt.qtbot import QtBot
from tools.fixture_data import import_liesa, populate
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config, override_file
from mtgtool.db.connection import open_db
from mtgtool.gui.main_window import MainWindow
from mtgtool.services import decks
from mtgtool.services.session import Session
from mtgtool.settings import save_settings


@pytest.fixture
def desktop_deck(tmp_path: Path, cfg: Config) -> Path:
    path = tmp_path / "mtgtool.sqlite"
    conn = open_db(path)
    try:
        populate(conn, cfg)
        import_liesa(Session(cfg, conn))
    finally:
        conn.close()
    save_settings(replace(cfg.defaults, ui=replace(cfg.defaults.ui, first_run_complete=True)))
    return path


def open_window(qtbot: QtBot) -> tuple[MainWindow, list[str]]:
    window = MainWindow()
    qtbot.addWidget(window)
    errors: list[str] = []
    window.jobs.error.connect(errors.append)
    window.show()
    qtbot.waitUntil(lambda: window.name == "liesa" and not window.jobs.active, timeout=20000)
    return window, errors


def test_open_every_area_and_live_cli_equivalence(qtbot: QtBot, desktop_deck: Path) -> None:
    # Test execution occurs after pytest startup. compute.run uses an explicit spawn context
    # and its child target is a module-level function; collection has no process side effects.
    window, errors = open_window(qtbot)
    assert [b.text() for b in window.topbar.areas] == ["Mazzo", "Analisi", "Suggerimenti"]
    for index, area in enumerate((window.deck_area, window.analysis, window.suggestions)):
        window.set_area(index)
        qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
        assert window.areas.currentWidget() is area and area.isVisible()
        assert window.status.isVisible() == (index != 1)  # the panel is hidden in Analisi
        assert window.topbar.areas[index].isChecked()
        assert not errors
    # every box of the Analisi area opens its full page and goes back
    window.set_area(1)
    for page in window.analysis.pages:
        window.analysis.open(page)
        qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
        assert window.analysis.details.currentWidget() is page and page.isVisible()
        window.analysis.back()
        assert not errors

    # "Confronta con": against a stored copy of the same version every difference is zero
    assert window.report is not None
    stored = json.loads(json.dumps(window.report.payload, default=str))
    window.analysis.show_other(stored)
    assert all("±0,0" in label.text() for label in window.analysis.pillar_values.values())
    assert "±0" in window.analysis.lands.text()

    simulation = window.analysis.simulation
    assert simulation.games.value() == 500
    samples: list[int] = []
    simulation.sample.connect(lambda _generation, value: samples.append(value.n_games))
    window.analysis.run_simulation()
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert not errors
    assert samples == [250, 500]
    assert simulation.last is not None
    # A CLI invocation using the same parameters must match every field including turn series.
    override_file().write_text("[sim]\nn_games = 500\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["deck", "stats", "liesa", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["stats"]["sim"] == json.loads(
        json.dumps(asdict(simulation.last))
    )
    window.close()


def test_deck_area_pending_changes_and_save_needs_100_cards(
    qtbot: QtBot, desktop_deck: Path
) -> None:
    window, errors = open_window(qtbot)
    deck = window.deck_area
    window.set_area(0)
    qtbot.waitUntil(lambda: deck.count == 100 and not window.jobs.active, timeout=20000)
    assert not deck.save_button.isEnabled() and not deck.undo_all.isEnabled()
    deck.add("Armageddon")  # 101 cards: the version cannot be saved
    qtbot.waitUntil(lambda: deck.plan is not None and not window.jobs.active, timeout=20000)
    assert deck.count == 101 and not deck.save_button.isEnabled()
    assert window.status.delta is not None  # the status panel shows what the change does
    deck.remove("Sol Ring")
    qtbot.waitUntil(lambda: deck.plan is not None and not window.jobs.active, timeout=20000)
    assert deck.count == 100 and deck.save_button.isEnabled()
    deck.clear_moves()
    assert deck.count == 100 and not deck.save_button.isEnabled()
    assert window.status.delta is None  # no pending change: no number next to the values
    assert not errors
    window.close()


def saved_versions(path: Path, cfg: Config) -> int:
    conn = open_db(path)
    try:
        return len(decks.history(Session(cfg, conn), "liesa"))
    finally:
        conn.close()


def test_suggestions_area_nothing_ticked_and_bring_to_deck(
    qtbot: QtBot, desktop_deck: Path, cfg: Config
) -> None:
    window, errors = open_window(qtbot)
    window.set_area(2)
    area = window.suggestions
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    texts = [b.text().lower() for b in area.findChildren(QPushButton)]
    assert not any(word in t for t in texts for word in ("applica", "accetta", "tutti"))
    assert not area.bring_button.isEnabled()
    area.budget.setValue(150)
    area.start()
    qtbot.waitUntil(lambda: area.table.rowCount() > 0 and not window.jobs.active, timeout=60000)
    assert not errors
    assert area.table.numbers() == []  # nothing is ticked
    assert not area.bring_button.isEnabled()  # "Porta nel mazzo" needs at least one choice
    assert window.status.delta is None
    item = area.table.item(0, 0)
    item.setCheckState(item.checkState().Checked)
    assert area.table.numbers() == [int(area.table.text(0, 1))] and area.bring_button.isEnabled()
    qtbot.waitUntil(lambda: area.last_delta is not None and not window.jobs.active, timeout=30000)
    assert window.status.delta is not None  # only the chosen suggestion shows its effect
    chosen = area.table.numbers()
    area.bring()
    assert window.areas.currentWidget() is window.deck_area  # moved to the Mazzo area
    assert window.deck_area.moves  # ... where the choice is a pending change
    adds, removes = {s.number: s for s in area.shown.suggestions}[chosen[0]].edit()  # type: ignore[union-attr]
    assert sorted(n for sign, n in window.deck_area.moves if sign == "+") == sorted(adds)
    assert sorted(n for sign, n in window.deck_area.moves if sign == "−") == sorted(removes)
    assert saved_versions(desktop_deck, cfg) == 1  # nothing was saved
    window.close()

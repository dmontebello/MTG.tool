import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tools.fixture_data import import_liesa, populate
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config, override_file
from mtgtool.db.connection import open_db
from mtgtool.gui.main_window import MainWindow
from mtgtool.gui.simulation import Simulation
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


def test_open_every_page_and_live_cli_equivalence(qtbot: QtBot, desktop_deck: Path) -> None:
    # Test execution occurs after pytest startup. compute.run uses an explicit spawn context
    # and its child target is a module-level function; collection has no process side effects.
    window = MainWindow()
    qtbot.addWidget(window)
    errors: list[str] = []
    window.jobs.error.connect(errors.append)
    window.show()
    qtbot.waitUntil(lambda: window.name == "liesa" and not window.jobs.active, timeout=20000)
    assert {page.title for page in window.pages} == {
        "Panoramica",
        "Carte",
        "Mana",
        "Simulazione",
        "Drain",
        "Combo",
        "Versioni",
        "Modifica",
        "Suggerimenti budget",
        "Prezzi",
    }
    for page in window.pages:
        window.tabs.setCurrentWidget(page)
        qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
        assert window.tabs.currentWidget() is page and page.isVisible()
        assert not errors

    simulation = next(page for page in window.pages if isinstance(page, Simulation))
    window.tabs.setCurrentWidget(simulation)
    assert simulation.games.value() == 500
    samples: list[int] = []
    simulation.sample.connect(lambda _generation, value: samples.append(value.n_games))
    simulation.start()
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

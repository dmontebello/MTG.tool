"""Offscreen screenshots (1440x900) of the three work areas on the Liesa fixture deck.

    uv run python tools/review_shots.py .github/review/s01

Used for the pull requests that change the desktop interface (see docs/tasks/S00-README.md).
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")  # 1440x900 pixels whatever the screen
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")  # offscreen has no fonts of its own
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def wait(condition: Callable[[], bool], timeout: float = 90.0) -> None:
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return
        time.sleep(0.02)
    raise TimeoutError("the window did not settle")


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    data = tempfile.mkdtemp(prefix="mtgtool-shots-")
    for name in ("APPDATA", "XDG_CONFIG_HOME", "MTGTOOL_DATA_DIR"):
        os.environ[name] = data
    from tools.fixture_data import import_liesa, populate

    from mtgtool.config import load_config
    from mtgtool.db.connection import open_db
    from mtgtool.gui.app import application
    from mtgtool.gui.main_window import MainWindow
    from mtgtool.services.session import Session
    from mtgtool.settings import save_settings

    cfg = load_config()
    conn = open_db(Path(data) / "mtgtool.sqlite")
    populate(conn, cfg)
    import_liesa(Session(cfg, conn))
    conn.close()
    save_settings(
        replace(cfg.defaults, ui=replace(cfg.defaults.ui, first_run_complete=True, theme="dark"))
    )
    app = application()
    window = MainWindow()
    window.resize(1440, 900)
    window.show()
    wait(lambda: window.name == "liesa" and not window.jobs.active)

    def shot(name: str) -> None:
        wait(lambda: not window.jobs.active)
        app.processEvents()
        window.grab().save(str(out / f"{name}.png"))

    deck = window.deck_area
    window.set_area(0)
    wait(lambda: not window.jobs.active and deck.cards.cards.groups != [])
    victim = next(r.name for g in deck.cards.cards.groups for r in g.rows if r.removable)
    deck.remove(victim)
    wait(lambda: deck.plan is not None and not window.jobs.active)
    for mode, name in (("type", "1-mazzo-per-tipo"), ("role", "1-mazzo-per-ruolo")):
        deck.group.setCurrentIndex(deck.group.findData(mode))
        shot(name)
    if "--deck-only" in sys.argv:
        window.close()
        return
    deck.clear_moves()
    window.set_area(1)
    wait(lambda: not window.jobs.active)
    window.analysis.run_simulation()
    wait(lambda: not window.jobs.active)
    shot("2-analisi")
    window.set_area(2)
    area = window.suggestions
    area.budget.setValue(150)
    area.start()
    wait(lambda: area.table.rowCount() > 0 and not window.jobs.active)
    for row in range(min(2, area.table.rowCount())):
        item = area.table.item(row, 0)
        item.setCheckState(item.checkState().Checked)
    wait(lambda: not window.jobs.active and area.last_delta is not None)
    shot("3-suggerimenti")
    window.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))

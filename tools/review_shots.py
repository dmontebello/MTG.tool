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
    if "--library" in sys.argv:  # a second version, a second deck and an archived one
        from mtgtool.services import decks, desktop

        conn = open_db(Path(data) / "mtgtool.sqlite")
        session = Session(cfg, conn)
        plan = decks.prepare_edit(
            session, "liesa", ["Armageddon"], ["Sol Ring"], 1, preview=False,
            allow_invalid=False, simulate=False,
        )  # fmt: skip
        decks.save_edit(session, plan, "meno mana veloce, più controllo")
        text = (
            Path(__file__).resolve().parent.parent / "tests/fixtures/decks/liesa_v1.txt"
        ).read_text(encoding="utf-8")
        for name in ("GAIN&PAIN", "LIESA-MIO"):
            decks.import_deck(session, name, text, "versione iniziale", allow_invalid=False,
                              on_note=lambda _: None)  # fmt: skip
        desktop.archive(session, "LIESA-MIO")
        conn.close()
    app = application()
    window = MainWindow()
    window.resize(1440, 900)
    window.show()
    wait(lambda: window.name != "" and not window.jobs.active)

    def shot(name: str) -> None:
        wait(lambda: not window.jobs.active)
        app.processEvents()
        window.grab().save(str(out / f"{name}.png"))

    if "--goals" in sys.argv:  # S04: the goals of the deck, the dialog and the traffic lights
        from mtgtool.gui.goals_dialog import GoalsDialog
        from mtgtool.metrics.goals import Goal
        from mtgtool.services import goals

        conn = open_db(Path(data) / "mtgtool.sqlite")
        goals.set_goals(
            Session(cfg, conn),
            "liesa",
            ["drain", "control"],
            [
                Goal("drain_per_turn", 4, 9),
                Goal("removal_count", 10, 16),
                Goal("commander_by_t4", 0.6, None),
                Goal("lands", 34, 37),
            ],
        )
        conn.close()
        window.reload("liesa")
        wait(lambda: not window.jobs.active and window.status.goals_rows.count() == 4)
        window.set_area(0)
        shot("goals-status")
        window.edit_goals()
        wait(lambda: isinstance(window.dialog, GoalsDialog))
        dialog = window.dialog
        assert isinstance(dialog, GoalsDialog)
        dialog.tags["ramp"].setChecked(True)  # the tag proposes its goals as rows
        app.processEvents()
        dialog.grab().save(str(out / "goals-dialog.png"))
        dialog.reject()
        window.set_area(2)
        wait(lambda: not window.jobs.active)
        area = window.suggestions
        area.budget.setValue(150)
        area.start()  # "Rispetta gli obiettivi del mazzo" is on: the deck has goals
        wait(lambda: area.table.rowCount() > 0 and not window.jobs.active)
        shot("goals-suggestions")
        window.close()
        return
    if "--library" in sys.argv:
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QPainter
        from PySide6.QtWidgets import QMenu

        tree = window.library_tree
        wait(lambda: not window.jobs.active)
        tree.select("liesa", 1)
        wait(lambda: window.version == 1 and not window.jobs.active)
        tree.tree.setExpanded(tree.index_of("liesa", None), True)
        tree.tree.setExpanded(tree.index_of("GAIN&PAIN", None), True)
        tree.tree.setExpanded(tree.model_.item(tree.model_.rowCount() - 1, 0).index(), True)
        tree.select("liesa", 2)
        wait(lambda: window.version == 2 and not window.jobs.active)
        shot("library-tree")

        def menu_shot(menu: QMenu, name: str, anchor: QPoint) -> None:
            menu.popup(window.mapToGlobal(anchor))
            app.processEvents()
            picture = window.grab()
            painter = QPainter(picture)  # the menu is a window of its own: paint it on top
            painter.drawPixmap(anchor, menu.grab())
            painter.end()
            picture.save(str(out / f"{name}.png"))
            menu.close()

        row = tree.tree.visualRect(tree.index_of("liesa", None))
        point = tree.tree.viewport().mapTo(window, row.center())
        menu_shot(tree.deck_menu("liesa"), "library-menu-deck", point + QPoint(120, 10))
        row = tree.tree.visualRect(tree.index_of("liesa", 1))
        point = tree.tree.viewport().mapTo(window, row.center())
        menu_shot(tree.version_menu("liesa", 1), "library-menu-version", point + QPoint(120, 10))
        window.close()
        return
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

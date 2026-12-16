import json
import re
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import QHeaderView, QLabel, QPushButton
from pytestqt.qtbot import QtBot
from tools.fixture_data import import_liesa, populate
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config, override_file
from mtgtool.db.connection import open_db
from mtgtool.gui.deck_list import PRICE, VALUE
from mtgtool.gui.dialogs import DeleteDeckDialog
from mtgtool.gui.goals_dialog import GoalsDialog
from mtgtool.gui.main_window import MainWindow
from mtgtool.metrics.goals import Goal
from mtgtool.services import decks, settings
from mtgtool.services import goals as goals_service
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


def test_help_has_no_menu_bar_and_f1_stays(qtbot: QtBot, desktop_deck: Path) -> None:
    window, errors = open_window(qtbot)
    assert window.menuBar().actions() == []  # the "Aiuto" menu bar is gone
    assert "F1" in [a.shortcut().toString() for a in window.actions()]
    assert not errors
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    window.close()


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
    header = area.table.horizontalHeader()  # "Perché" stretches, the rest fits its content
    assert header.sectionResizeMode(5) == QHeaderView.ResizeMode.Stretch
    assert header.sectionResizeMode(7) == QHeaderView.ResizeMode.ResizeToContents
    assert area.table.columnWidth(3) <= 130  # card names fit up to a cap: "Perché" keeps room
    assert area.table.horizontalScrollBar().maximum() == 0
    assert area.table.item(0, 5).toolTip()  # the full reason is in the tooltip
    # cards of V0 taken out (basic lands excluded), within the limit: the exact number depends on
    # the solver, so only the shape of the line is checked
    counted = re.search(r"(\d+) cambi su 20 consentiti, terre base escluse", area.counts.text())
    assert counted and 0 < int(counted.group(1)) <= 20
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
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    assert saved_versions(desktop_deck, cfg) == 1  # nothing was saved
    window.close()


def test_grouped_list_sorts_inside_groups_and_remembers_choices(
    qtbot: QtBot, desktop_deck: Path, cfg: Config
) -> None:
    window, errors = open_window(qtbot)
    deck = window.deck_area
    window.set_area(0)
    qtbot.waitUntil(lambda: deck.cards.cards.groups != [] and not window.jobs.active, timeout=20000)
    tree, model = deck.cards, deck.cards.cards
    labels = [g.label for g in model.groups]
    assert labels[0] == "Comandante" and labels.index("Creature") < labels.index("Terre")
    assert sum(g.count for g in model.groups) == 100
    # a group row cannot be selected; a card row can
    assert not model.flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsSelectable
    assert model.flags(model.index(0, 0, model.index(0, 0))) & Qt.ItemFlag.ItemIsSelectable
    # by default the list is ordered by "Valore nel mazzo" (highest first) inside each group
    assert tree.sorted_column == VALUE and tree.descending
    tree.clear_sort()
    assert tree.sorted_column == -1
    by_name = model.names()
    assert all(names == sorted(names, key=str.casefold) for names in by_name)
    # click on "Prezzo": ascending inside every group, the groups keep their order
    tree.header().sectionClicked.emit(PRICE)
    assert tree.sorted_column == PRICE and not tree.descending
    assert [g.label for g in model.groups] == labels
    for group, names in zip(model.groups, model.names(), strict=True):
        prices = [r.price_cents for r in sorted(group.rows, key=lambda r: names.index(r.name))]
        assert prices == sorted(prices, key=lambda p: (p is None, p or 0))
    tree.header().sectionClicked.emit(PRICE)  # second click: the other way round
    assert tree.descending
    tree.clear_sort()  # "Rimuovi ordinamento"
    assert tree.sorted_column == -1 and model.names() == by_name
    # groups open and close; the state survives a new fill
    first = model.index(1, 0)
    tree.setExpanded(first, False)
    deck.rebuild()
    assert not tree.isExpanded(model.index(1, 0)) and model.groups[1].key in tree.closed
    # grouping by role is remembered in settings.toml
    deck.group.setCurrentIndex(deck.group.findData("role"))
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert any(g.label == "Land" for g in model.groups)
    assert settings.user_settings(cfg).ui.group_by == "role"
    # "−" on a card puts it in the pending changes
    deck.group.setCurrentIndex(deck.group.findData("none"))
    row = next(r for g in model.groups for r in g.rows if r.removable)
    tree.remove_requested.emit(row.name)
    assert ("−", row.name) in deck.moves
    qtbot.waitUntil(lambda: deck.plan is not None and not window.jobs.active, timeout=30000)
    assert not errors
    window.close()


@pytest.fixture
def two_versions(desktop_deck: Path, cfg: Config) -> Path:
    conn = open_db(desktop_deck)
    try:
        session = Session(cfg, conn)
        plan = decks.prepare_edit(
            session, "liesa", ["Armageddon"], ["Sol Ring"], 1, preview=False, allow_invalid=False,
            simulate=False,
        )  # fmt: skip
        decks.save_edit(session, plan, "meno mana veloce")
    finally:
        conn.close()
    return desktop_deck


def settled(qtbot: QtBot, window: MainWindow, name: str, version: int) -> None:
    qtbot.waitUntil(
        lambda: window.name == name and window.version == version and not window.jobs.active,
        timeout=30000,
    )


def test_library_tree_opens_decks_and_versions(qtbot: QtBot, two_versions: Path) -> None:
    window, errors = open_window(qtbot)
    tree = window.library_tree
    settled(qtbot, window, "liesa", 2)  # a deck opens its latest version
    (node,) = tree.nodes
    assert [v.version for v in node.versions] == [2, 1]
    tree.select("liesa", 1)  # a click on v1 opens v1: every area shows that version
    settled(qtbot, window, "liesa", 1)
    assert tree.current() == ("liesa", 1)
    window.set_area(0)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    assert window.deck_area.base == ("liesa", 1)
    assert "v1" in window.deck_area.title.text()
    tree.select("liesa")  # a click on the deck: the latest version again
    settled(qtbot, window, "liesa", 2)
    # the search field finds decks by name and by the note of a version
    tree.search.setText("mana veloce")
    assert not tree.tree.isRowHidden(0, QModelIndex())
    tree.search.setText("nessuno")
    assert tree.tree.isRowHidden(0, QModelIndex())
    tree.search.setText("")
    assert not errors
    window.close()


def test_delete_with_a_wrong_name_deletes_nothing(
    qtbot: QtBot, two_versions: Path, cfg: Config
) -> None:
    window, errors = open_window(qtbot)
    asked: list[str] = []
    window.set_area(0)
    qtbot.waitUntil(lambda: window.deck_area.count == 100 and not window.jobs.active, timeout=30000)
    window.delete_deck("liesa")
    dialog = window.dialog
    assert isinstance(dialog, DeleteDeckDialog)
    dialog.delete_confirmed.connect(asked.append)
    assert "2 versioni" in dialog.findChildren(QLabel)[1].text()
    assert not dialog.delete_button.isEnabled()  # nothing written yet
    dialog.edit.setText("Liesa")  # wrong: the name must be exactly the deck's
    assert not dialog.delete_button.isEnabled()
    dialog.delete_button.click()
    assert asked == [] and saved_versions(two_versions, cfg) == 2
    dialog.edit.setText("liesa")
    assert dialog.delete_button.isEnabled()
    dialog.delete_button.click()
    assert asked == ["liesa"]
    qtbot.waitUntil(lambda: window.name == "" and not window.jobs.active, timeout=30000)
    assert window.library_tree.nodes == [] and not errors
    window.close()


def test_rename_keeps_the_selection_and_archive_folder(qtbot: QtBot, two_versions: Path) -> None:
    window, errors = open_window(qtbot)
    tree = window.library_tree
    tree.select("liesa", 1)
    settled(qtbot, window, "liesa", 1)
    window.apply_rename("liesa", "liesa-2")
    settled(qtbot, window, "liesa-2", 1)  # the same version of the renamed deck
    assert tree.current() == ("liesa-2", 1) and [n.name for n in tree.nodes] == ["liesa-2"]
    window.apply_archive("liesa-2")
    qtbot.waitUntil(lambda: tree.nodes[0].archived and not window.jobs.active, timeout=30000)
    folder = tree.model_.item(tree.model_.rowCount() - 1, 0)
    assert folder.text() == "Archiviati (1)"
    tree.archive_open = False  # closed by default, unless what is open lives inside it
    tree.populate(tree.nodes, ("", None))
    folder = tree.model_.item(tree.model_.rowCount() - 1, 0)
    assert not tree.tree.isExpanded(folder.index())
    tree.select("liesa-2", 1)
    settled(qtbot, window, "liesa-2", 1)
    assert [a.text() for a in tree.deck_menu("liesa-2").actions() if a.text()][5] == (
        "Ripristina dall'archivio"
    )
    window.apply_note("liesa-2", 1, "nota ritoccata")
    qtbot.waitUntil(
        lambda: tree.nodes[0].versions[1].note == "nota ritoccata" and not window.jobs.active,
        timeout=30000,
    )
    assert not errors
    window.close()


def test_library_menus_and_version_actions(qtbot: QtBot, two_versions: Path, cfg: Config) -> None:
    window, errors = open_window(qtbot)
    tree = window.library_tree
    settled(qtbot, window, "liesa", 2)
    deck = [a for a in tree.deck_menu("liesa").actions() if not a.isSeparator()]
    assert [a.text() for a in deck] == [
        "Apri ultima versione",
        "Rinomina…",
        "Obiettivi del mazzo…",
        "Temi del mazzo…",
        "Copia lista per Moxfield",
        "Archivia",
        "Elimina mazzo…",
    ]
    assert all(a.isEnabled() for a in deck)  # "Obiettivi del mazzo…" works since S04
    version = tree.version_menu("liesa", 1).actions()
    assert [a.text() for a in version] == [
        "Apri",
        "Confronta con quella aperta",
        "Riparti da questa (nuova versione)",
        "Modifica la nota…",
        "Copia lista per Moxfield",
    ]
    assert all(a.isEnabled() for a in version)
    assert not tree.version_menu("liesa", 2).actions()[1].isEnabled()  # it is the open one
    # "Confronta con quella aperta": Analisi with "Confronta con" set
    window.library_action("compare", "liesa", 1)
    qtbot.waitUntil(lambda: window.analysis.compare.currentData() == 1, timeout=30000)
    assert window.areas.currentWidget() is window.analysis
    # "Riparti da questa": the difference becomes pending changes, nothing is saved
    window.library_action("restart", "liesa", 1)
    qtbot.waitUntil(lambda: window.deck_area.moves != [], timeout=30000)
    assert window.areas.currentWidget() is window.deck_area
    assert window.deck_area.moves == [("−", "Armageddon"), ("+", "Sol Ring")]
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    assert saved_versions(two_versions, cfg) == 2 and not errors
    window.close()


def test_goals_dialog_chosen_by_the_user_and_shown_in_the_status_panel(
    qtbot: QtBot, desktop_deck: Path, cfg: Config
) -> None:
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    panel = window.status
    assert panel.goals.isVisible() and not panel.goals_edit.isVisible()  # no goals yet
    assert not window.suggestions.goals.isEnabled()  # nothing to respect
    window.library_action("goals", "liesa", 1)  # "Obiettivi del mazzo…" of the library menu
    qtbot.waitUntil(lambda: isinstance(window.dialog, GoalsDialog), timeout=30000)
    dialog = window.dialog
    assert isinstance(dialog, GoalsDialog)
    assert not any(tag.isChecked() for tag in dialog.tags.values())  # no tag is on by itself
    assert dialog.rows == []  # and no goal is proposed before the user picks a tag
    dialog.tags["control"].setChecked(True)  # the tag proposes its goals as editable rows
    assert {row.metric for row in dialog.rows} == {"removal_count", "draw_count"}
    dialog.rows[1].remove.click()  # the user takes one away
    removal = dialog.rows[0]
    removal.lo.setText("10")
    removal.hi.setText("16")
    dialog.save_button.click()
    qtbot.waitUntil(lambda: panel.goals_rows.count() == 1 and not window.jobs.active, timeout=30000)
    assert panel.goals_edit.isVisible() and not panel.goals.isVisible()
    assert window.suggestions.goals.isEnabled() and window.suggestions.goals.isChecked()
    conn = open_db(desktop_deck)
    try:
        session = Session(cfg, conn)
        saved = goals_service.get(session, "liesa")
        assert saved.playstyles == ("control",)
        assert saved.goals == (Goal("removal_count", 10, 16),)
        assert saved_versions(desktop_deck, cfg) == 1  # no version is created
    finally:
        conn.close()
    assert not errors
    window.close()


def test_goals_dialog_does_not_save_a_band_that_makes_no_sense(
    qtbot: QtBot, desktop_deck: Path, cfg: Config
) -> None:
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    window.edit_goals()
    qtbot.waitUntil(lambda: isinstance(window.dialog, GoalsDialog), timeout=30000)
    dialog = window.dialog
    assert isinstance(dialog, GoalsDialog)
    dialog.add_empty("lands")
    dialog.save_button.click()  # empty band: refused, the dialog stays
    assert dialog.isVisible() and "lands" not in dialog.error.text() and dialog.error.text()
    dialog.rows[0].lo.setText("40")
    dialog.rows[0].hi.setText("30")
    assert dialog.chosen_goals() is None
    dialog.rows[0].hi.setText("")
    assert dialog.chosen_goals() == [Goal("lands", 40, None)]
    dialog.reject()
    assert not errors
    window.close()

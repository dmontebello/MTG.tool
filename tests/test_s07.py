"""S07: EDHREC page, themes chosen by the user (docs/03 §7, docs/11)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import respx
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401

from mtgtool.classify.theme import compute_theme
from mtgtool.db import repo_decks, repo_edhrec
from mtgtool.db.connection import migrate, open_db
from mtgtool.gui.edhrec_page import ThemesDialog
from mtgtool.services import decks, edhrec
from mtgtool.services.session import Session
from mtgtool.sync.edhrec import commander_url, sync_themes
from mtgtool.sync.http import HttpClient

FIXTURES = Path(__file__).parent / "fixtures"


# ------------------------------------------------------------------ services
def test_commander_cards_one_row_per_card_legal_and_sorted(liesa: Session) -> None:
    view = edhrec.commander_cards(liesa, "liesa", 1)
    assert view.has_data and view.rows
    ids = [r.oracle_id for r in view.rows]
    assert len(ids) == len(set(ids))  # one row per card
    keys = [(-r.inclusion, r.name) for r in view.rows]
    assert keys == sorted(keys)
    loaded = decks.load_deck(liesa, "liesa", 1)
    present = {e.card.oracle_id for e in loaded.entries}
    assert {r.oracle_id for r in view.rows if r.in_deck} <= present
    assert all(r.in_deck == (r.oracle_id in present) for r in view.rows)
    for r in view.rows:  # in the colours of the commander (W B) and legal
        row = liesa.conn.execute(
            "SELECT color_identity, legal_commander FROM card WHERE oracle_id = ?", (r.oracle_id,)
        ).fetchone()
        assert set(json.loads(row["color_identity"])) <= {"W", "B"}
        assert row["legal_commander"]
        assert len(r.roles) <= 2
    # the section is the one where the card has its highest inclusion
    best = liesa.conn.execute(
        "SELECT MAX(inclusion) FROM edhrec_card WHERE oracle_id = ?", (view.rows[0].oracle_id,)
    ).fetchone()[0]
    assert view.rows[0].inclusion == pytest.approx(best)


def test_commander_cards_without_data(liesa: Session) -> None:
    liesa.conn.execute("DELETE FROM edhrec_card")
    liesa.conn.execute("DELETE FROM edhrec_theme_card")
    liesa.conn.execute("DELETE FROM edhrec_commander")
    view = edhrec.commander_cards(liesa, "liesa", 1)
    assert not view.has_data and not view.rows and view.slug


def test_migration_007_copies_the_forced_theme() -> None:
    conn = open_db(":memory:")
    conn.execute("PRAGMA user_version = 6")
    conn.execute("DROP TABLE deck_theme")
    conn.execute("ALTER TABLE card DROP COLUMN commander_status")  # 008 adds it again
    conn.execute(
        "INSERT INTO deck(name, created_at, theme_override) VALUES ('d', '2026-01-01', 'Stax')"
    )
    migrate(conn)
    assert repo_decks.chosen_themes(conn, 1) == ["Stax"]
    assert [tuple(r) for r in conn.execute("SELECT theme, position FROM deck_theme")] == [
        ("Stax", 0)
    ]


def test_chosen_themes_keep_the_order(liesa: Session) -> None:
    deck_id = decks.require_deck(liesa, "liesa")["deck_id"]
    repo_decks.set_chosen_themes(liesa.conn, deck_id, ["Stax", "Lifegain"])
    assert repo_decks.chosen_themes(liesa.conn, deck_id) == ["Stax", "Lifegain"]
    repo_decks.set_chosen_themes(liesa.conn, deck_id, [])
    assert repo_decks.chosen_themes(liesa.conn, deck_id) == []


# ------------------------------------------------------------------ compute_theme
def theme_inputs(session: Session):  # type: ignore[no-untyped-def]
    current = decks.load_deck(session, "liesa", 1)
    slug = current.deck["commander_slug"]
    commander = repo_edhrec.get_commander(session.conn, slug)
    assert commander is not None
    return current, commander.tag_counts, repo_edhrec.theme_profiles(session.conn, slug)


def test_compute_theme_chosen_empty_is_automatic(liesa: Session) -> None:
    current, counts, profiles = theme_inputs(liesa)
    auto = compute_theme(current.entries, counts, profiles, liesa.cfg)
    same = compute_theme(current.entries, counts, profiles, liesa.cfg, chosen=())
    assert auto == same and auto.source == "edhrec"


def test_compute_theme_chosen_themes(liesa: Session) -> None:
    current, counts, profiles = theme_inputs(liesa)
    cfg = liesa.cfg
    result = compute_theme(current.entries, counts, profiles, cfg, chosen=("Stax", "Lifegain"))
    assert result.source == "chosen"
    assert result.primary == "Stax" and result.secondary == ("Lifegain",)
    only_stax = compute_theme(current.entries, counts, profiles, cfg, chosen=("Stax",))
    floor = cfg.theme.on_theme_min_inclusion
    only_life = {
        oid
        for oid, (inc, _) in profiles["Lifegain"].items()
        if inc >= floor and profiles["Stax"].get(oid, (0.0, 0.0))[0] < floor
    }
    in_deck = {e.card.oracle_id for e in current.entries if e.board == "main"}
    wanted = only_life & in_deck  # in the Lifegain profile only: on theme once Lifegain is chosen
    assert wanted and wanted <= set(result.on_theme)
    assert wanted - set(only_stax.on_theme)
    assert set(only_stax.on_theme) <= set(result.on_theme)


def test_chosen_theme_beyond_the_downloaded_ones_has_no_profile(liesa: Session) -> None:
    current, counts, profiles = theme_inputs(liesa)
    result = compute_theme(current.entries, counts, profiles, liesa.cfg, chosen=("Control",))
    assert result.primary == "Control" and result.source == "chosen"


# ------------------------------------------------------------------ sync_themes
@pytest.fixture
def client(session: Session, tmp_path: Path):  # type: ignore[no-untyped-def]
    http = HttpClient(session.cfg.sync, tmp_path / "cache", sleep=lambda _: None)
    try:
        yield http
    finally:
        http.close()


@respx.mock
def test_sync_themes_downloads_only_the_requested_ones(
    session: Session, client: HttpClient
) -> None:
    conn: sqlite3.Connection = session.conn
    from tools.fixture_data import import_liesa

    import_liesa(session)
    slug = "liesa-shroud-of-dusk"
    stax = conn.execute("SELECT COUNT(*) FROM edhrec_theme_card WHERE theme = 'Stax'").fetchone()[0]
    lifegain = conn.execute(
        "SELECT COUNT(*) FROM edhrec_theme_card WHERE theme = 'Lifegain'"
    ).fetchone()[0]
    conn.execute("DELETE FROM edhrec_theme_card WHERE theme = 'Stax'")
    conn.commit()
    route = respx.get(commander_url(slug, "stax")).respond(
        content=(FIXTURES / "http/edhrec_stax.json").read_bytes()
    )
    other = respx.get(commander_url(slug, "lifegain"))  # must not be called
    rows = sync_themes(conn, client, session.cfg, slug, ["Stax"])
    assert route.call_count == 1 and not other.called
    assert rows == stax
    count = conn.execute("SELECT COUNT(*) FROM edhrec_theme_card WHERE theme = 'Lifegain'")
    assert count.fetchone()[0] == lifegain  # the other themes keep their rows
    assert "Stax" in repo_edhrec.downloaded_themes(conn, slug)


def test_set_themes_rejects_unknown_theme(liesa: Session) -> None:
    with pytest.raises(Exception, match="not a theme"):
        edhrec.set_themes(liesa, "liesa", ["Nonexistent"])


# ------------------------------------------------------------------ GUI
@pytest.mark.usefixtures("desktop_deck")
def test_edhrec_page_adds_one_card_without_saving(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    window.set_area(1)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    area = window.analysis
    page = area.edhrec
    area.open(page)
    qtbot.waitUntil(lambda: page.view is not None and not window.jobs.active, timeout=20000)
    assert page.view is not None and page.view.has_data
    assert page.table.records.rowCount() == len(page.view.rows)
    assert not page.only_missing.isChecked()  # never ticked on open
    assert not page.add_button.isEnabled()
    assert "Più giocate" in [page.section.itemText(i) for i in range(page.section.count())]

    page.only_missing.setChecked(True)
    assert page.table.records.rowCount() == sum(not r.in_deck for r in page.view.rows)
    assert all(not r.in_deck for r in page.shown)
    page.only_missing.setChecked(False)

    inside = next(i for i, r in enumerate(page.shown) if r.in_deck)
    page.table.selectRow(inside)
    assert not page.add_button.isEnabled()  # already in the deck

    outside = next(i for i, r in enumerate(page.shown) if not r.in_deck)
    name = page.shown[outside].name
    page.table.selectRow(outside)
    assert page.add_button.isEnabled()
    assert len(page.table.selectionModel().selectedRows()) == 1
    page.add_button.click()
    assert ("+", name) in window.deck_area.moves
    assert window.areas.currentWidget() is window.deck_area
    versions = window.analysis.versions  # nothing saved: still one version
    assert versions is not None
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert window.version == 1 and not errors
    window.close()


def test_themes_dialog(qtbot: QtBot, desktop_deck: Path) -> None:  # noqa: F811
    window, errors = open_window(qtbot)
    window.edit_themes()
    qtbot.waitUntil(lambda: isinstance(window.dialog, ThemesDialog), timeout=20000)
    dialog = window.dialog
    assert isinstance(dialog, ThemesDialog)
    from PySide6.QtCore import Qt

    def ticked() -> list[str]:
        return [
            str(dialog.list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(dialog.list.count())
            if dialog.list.item(i).checkState() == Qt.CheckState.Checked
        ]

    assert ticked() == []  # automatic: nothing ticked (rule 9)
    assert dialog.auto_line.text().startswith("Automatico: Lifegain")
    texts = [dialog.list.item(i).text() for i in range(dialog.list.count())]
    assert any("da scaricare" in t for t in texts)
    assert not any("da scaricare" in t for t in texts[:8])
    names = [str(dialog.list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(3)]
    assert names == ["Lifegain", "Lifedrain", "Stax"]  # by decks
    dialog.list.item(2).setCheckState(Qt.CheckState.Checked)  # Stax first
    dialog.list.item(0).setCheckState(Qt.CheckState.Checked)
    assert dialog.chosen_line.text() == "Scelti: principale Stax, poi Lifegain"
    dialog.list.setCurrentRow(0)
    dialog.make_main()
    assert dialog.order == ["Lifegain", "Stax"]
    dialog.list.setCurrentRow(2)
    dialog.make_main()
    dialog.save()
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    conn = open_db(desktop_deck)
    try:
        assert repo_decks.chosen_themes(conn, 1) == ["Stax", "Lifegain"]
        assert conn.execute("SELECT COUNT(*) FROM deck_version").fetchone()[0] == 1
    finally:
        conn.close()
    qtbot.waitUntil(lambda: "(scelti)" in window.deck_area.theme_chip.text(), timeout=20000)

    window.edit_themes()  # the saved choice is ticked on the next opening
    qtbot.waitUntil(
        lambda: isinstance(window.dialog, ThemesDialog) and window.dialog is not dialog,
        timeout=20000,
    )
    again = window.dialog
    assert isinstance(again, ThemesDialog) and again.order == ["Stax", "Lifegain"]
    again.clear()  # "Torna all'automatico"
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    conn = open_db(desktop_deck)
    try:
        assert repo_decks.chosen_themes(conn, 1) == []
    finally:
        conn.close()
    assert not errors
    window.close()

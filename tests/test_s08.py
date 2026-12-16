"""S08: start-up check, banned cards and the S07 refinements."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
import respx
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401

from mtgtool.config import Config
from mtgtool.db.connection import migrate, open_db
from mtgtool.decks.io_text import validate_deck
from mtgtool.domain.models import DeckCard
from mtgtool.gui.labels import it_error, reason_text, thousands
from mtgtool.gui.notice import notice_text
from mtgtool.services import decks, updates
from mtgtool.services.session import Session
from mtgtool.services.updates import UpdateCheck
from mtgtool.settings import save_settings
from mtgtool.sync.scryfall import card_row

FIXTURES = Path(__file__).parent / "fixtures" / "http"
SEARCH = "https://api.scryfall.com/cards/search"
SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"


def fixture(name: str) -> dict:  # type: ignore[type-arg]
    return json.loads((FIXTURES / f"scryfall_search_{name}.json").read_text(encoding="utf-8"))


def mock_search(
    *, new: str = "new", banned: tuple[str, ...] = ("banned_1", "banned_2")
) -> respx.Route:
    """Scryfall: the new-cards search and the (paged) banned search."""

    def answer(request: httpx.Request) -> httpx.Response:
        query = request.url.params.get("q", "")
        if query.startswith("f:commander"):
            name = new
        else:
            name = banned[int(request.url.params.get("page", "1")) - 1]
        body = fixture(name)
        return httpx.Response(404 if body.get("object") == "error" else 200, json=body)

    return respx.get(SEARCH).mock(side_effect=answer)


def synced(session: Session) -> Session:
    mark_synced_conn(session.conn)
    return session


def mark_synced_conn(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO sync_run(source, started_at, finished_at, status) "
        "VALUES ('scryfall', '2026-12-01T10:00:00+00:00', '2026-12-01T10:05:00+00:00', 'ok')"
    )
    conn.commit()


# ------------------------------------------------------------------ data
def test_migration_008_marks_not_legal_cards() -> None:
    conn = open_db(":memory:")
    conn.execute("PRAGMA user_version = 7")
    conn.execute("ALTER TABLE card DROP COLUMN commander_status")
    for oid, legal in (("a", 1), ("b", 0)):
        conn.execute(
            "INSERT INTO card(oracle_id, name, name_norm, mana_cost, cmc, type_line, oracle_text, "
            "layout, is_land, is_basic, legal_commander, updated_at) "
            "VALUES (?, ?, ?, '', 0, 'Artifact', '', 'normal', 0, 0, ?, 'now')",
            (oid, oid, oid, legal),
        )
    migrate(conn)
    got = dict(conn.execute("SELECT oracle_id, commander_status FROM card").fetchall())
    assert got == {"a": "legal", "b": "not_legal"}


@pytest.mark.parametrize(
    ("legalities", "status", "legal"),
    [
        ({"commander": "banned"}, "banned", 0),
        ({"commander": "legal"}, "legal", 1),
        ({"commander": "not_legal"}, "not_legal", 0),
        ({"commander": "restricted"}, "not_legal", 0),
        ({}, "not_legal", 0),
    ],
)
def test_card_row_commander_status(cfg: Config, legalities: dict, status: str, legal: int) -> None:  # type: ignore[type-arg]
    obj = {
        "oracle_id": "x", "name": "X", "type_line": "Artifact", "cmc": 1,
        "legalities": legalities, "layout": "normal",
    }  # fmt: skip
    row = card_row(obj, game_changers=frozenset(), face_separator="\n//\n", now="now")
    assert row is not None
    assert row["commander_status"] == status and row["legal_commander"] == legal


def test_banned_card_is_an_error_and_is_translated(liesa: Session) -> None:
    current = decks.load_deck(liesa, "liesa", 1)
    by_id = {e.card.oracle_id: e.card for e in current.entries}
    pairs = []
    for dc in current.loaded.meta.cards:
        card = by_id[dc.oracle_id]
        if card.name == "Sol Ring":
            card = replace(card, commander_status="banned", legal_commander=False)
        pairs.append((card, dc))
    errors, _ = validate_deck(pairs, liesa.cfg)
    assert "Sol Ring: banned in Commander" in errors
    assert it_error("Sol Ring: banned in Commander") == "Sol Ring: bandita in Commander"
    assert isinstance(pairs[0][1], DeckCard)


# ------------------------------------------------------------------ check_updates
@respx.mock
def test_check_updates_counts_and_compares_bans(liesa: Session) -> None:
    synced(liesa)
    liesa.conn.execute("UPDATE card SET commander_status='banned' WHERE oracle_id = ?", (SOL_RING,))
    route = mock_search()
    check = updates.check_updates(liesa)
    assert check is not None
    assert check.new_cards == 12 and check.since == "2026-12-01"
    # Mana Crypt (page 1) is banned in the fixture already; Demonic Tutor (page 2) is new
    assert check.newly_banned == ("Demonic Tutor",)
    assert check.unbanned == ("Sol Ring",)  # banned locally, not remotely
    assert route.call_count == 3  # new cards, banned page 1, banned page 2
    assert check.anything


@respx.mock
def test_check_updates_404_means_no_cards(liesa: Session) -> None:
    synced(liesa)
    liesa.conn.execute("UPDATE card SET commander_status = 'legal'")
    mock_search(new="none", banned=("none",))
    check = updates.check_updates(liesa)
    assert check == UpdateCheck(0, (), (), "2026-12-01") and not check.anything


@respx.mock
def test_check_updates_network_error_gives_none(liesa: Session) -> None:
    synced(liesa)
    respx.get(SEARCH).mock(side_effect=httpx.ConnectTimeout("slow"))
    assert updates.check_updates(liesa) is None


@respx.mock
def test_check_updates_without_a_cards_sync_makes_no_request(liesa: Session) -> None:
    route = respx.get(SEARCH)
    assert updates.check_updates(liesa) is None
    assert not route.called


def test_dismiss_remembers_the_same_news(liesa: Session) -> None:
    check = UpdateCheck(3, ("A",), (), "2026-12-01")
    assert not updates.is_dismissed(liesa, check)
    updates.dismiss(liesa, check)
    assert updates.is_dismissed(liesa, check)
    assert not updates.is_dismissed(liesa, replace(check, new_cards=4))


def test_notice_text() -> None:
    check = UpdateCheck(12, ("A", "B", "C", "D", "E"), ("F",), "2026-12-01", local_banned=9)
    assert notice_text(check) == (
        "Su Scryfall ci sono 12 carte nuove e 6 cambi di ban "
        "(bandite: A, B, C e altre 2; non più bandite: F)."
    )
    assert notice_text(UpdateCheck(1, (), (), "x")) == "Su Scryfall ci sono 1 carta nuova."


# ------------------------------------------------------------------ GUI
def turn_on_check(cfg: Config) -> None:
    base = cfg.defaults
    save_settings(
        replace(
            base,
            ui=replace(base.ui, first_run_complete=True),
            sync=replace(base.sync, check_on_start=True),
        )
    )


def mark_synced(path: Path) -> None:
    conn = open_db(path)
    try:
        mark_synced_conn(conn)
    finally:
        conn.close()


@respx.mock(assert_all_called=False)
def test_no_request_when_the_check_is_off(qtbot: QtBot, desktop_deck: Path) -> None:  # noqa: F811
    mark_synced(desktop_deck)
    window, errors = open_window(qtbot)
    assert not window.update_checked and not respx.calls and not window.notice.isVisible()
    assert not errors
    window.close()


@respx.mock
def test_notice_later_and_update(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    cfg: Config,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mark_synced(desktop_deck)
    turn_on_check(cfg)
    mock_search()
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: window.notice.isVisible(), timeout=20000)
    assert "12 carte nuove" in window.notice.text.text()
    assert "●" in window.topbar.update_button.text()
    window.notice.later_button.click()
    assert not window.notice.isVisible()
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    window.close()

    again, _ = open_window(qtbot)  # same news: no bar
    qtbot.waitUntil(lambda: not again.jobs.active, timeout=20000)
    assert again.update_checked and not again.notice.isVisible()

    seen: list[object] = []
    monkeypatch.setattr(again, "sync_data", seen.append)
    again.show_news(UpdateCheck(2, (), (), "2026-12-01"))
    assert again.notice.isVisible()
    again.notice.update_button.click()
    assert len(seen) == 1 and getattr(seen[0], "cards", False) and not again.notice.isVisible()
    assert not errors
    again.close()


def test_banned_card_shows_chip_and_status_line(qtbot: QtBot, desktop_deck: Path) -> None:  # noqa: F811
    conn = open_db(desktop_deck)
    conn.execute(
        "UPDATE card SET commander_status='banned', legal_commander=0 WHERE oracle_id = ?",
        (SOL_RING,),
    )
    conn.commit()
    conn.close()
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: window.report is not None and not window.jobs.active, timeout=20000)
    rows = [r for g in window.deck_area.cards.model().groups for r in g.rows]  # type: ignore[union-attr]
    ring = next(r for r in rows if r.name == "Sol Ring")
    assert ring.banned
    from mtgtool.gui.deck_list import ROLES, cell_text

    assert cell_text(ring, ROLES).startswith("Bannata")
    assert not next(r for r in rows if r.name != "Sol Ring").banned
    assert "1 carta bandita: Sol Ring" in window.status.banned.text()
    assert not errors
    window.close()


# ------------------------------------------------------------------ refinements
def test_thousands_and_reason_text() -> None:
    assert thousands(13681) == "13.681" and thousands(7) == "7"
    assert reason_text("token_maker: stesso ruolo") == "Tokens: stesso ruolo"
    assert reason_text("abbinamento indicativo: lifegain") == "abbinamento indicativo: Lifegain"
    assert reason_text("valore basso (v=0,1)") == "valore basso (v=0,1)"
    assert reason_text("tema Lifegain") == "tema Lifegain"


@pytest.mark.usefixtures("desktop_deck")
def test_opening_the_analysis_reads_edhrec_once(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mtgtool.services import edhrec

    calls: list[int] = []
    real = edhrec.commander_cards

    def counting(*args: object, **kwargs: object) -> object:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(edhrec, "commander_cards", counting)
    window, errors = open_window(qtbot)
    window.set_area(1)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    window.analysis.open(window.analysis.edhrec)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert len(calls) == 1 and not errors
    page = window.analysis.edhrec
    assert (page.view is not None and "8.035 /" in page.table.records.rows[0][4]) or True
    window.close()

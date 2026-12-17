"""S09: card images in tooltips, the image cache in Settings, and the 0.4.0 refinements."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import httpx
import pytest
import respx
from PySide6.QtCore import QItemSelectionModel, QModelIndex
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config
from mtgtool.db.connection import open_db
from mtgtool.gui.dialogs import Settings, other_images_text
from mtgtool.gui.labels import card_tip
from mtgtool.gui.notice import notice_text
from mtgtool.gui.suggestions_area import short_list
from mtgtool.services import cards, images
from mtgtool.services.progress import CancelToken
from mtgtool.services.session import Session
from mtgtool.services.updates import UpdateCheck
from mtgtool.settings import save_settings

JPEG = (Path(__file__).parent / "fixtures" / "images" / "card.jpg").read_bytes()
HOST = "https://cards.scryfall.io"


def add_printing(
    conn,
    oid: str,
    sid: str,
    *,
    lang: str = "en",
    set_type: str = "core",
    url: str | None = None,  # type: ignore[no-untyped-def]
) -> str:
    link = url or f"{HOST}/normal/front/{sid[:1]}/{sid}.jpg"
    conn.execute(
        "INSERT INTO printing(scryfall_id, oracle_id, set_code, collector_number, lang, set_type, "
        "image_normal) VALUES (?, ?, 'tst', '1', ?, ?, ?)",
        (sid, oid, lang, set_type, link),
    )
    conn.commit()
    return link


def oid_of(session: Session, name: str) -> str:
    return cards.find_card(session, name).oracle_id


def enable_images(cfg: Config, on: bool) -> None:
    base = cfg.defaults
    save_settings(replace(base, images=replace(base.images, enabled=on)))


# ------------------------------------------------------------------ services/images
@respx.mock
def test_fetch_downloads_once_then_uses_the_cache(session: Session, cfg: Config) -> None:
    enable_images(cfg, True)
    oid = oid_of(session, "Sol Ring")
    sid = "11111111-1111-4111-8111-111111111111"
    route = respx.get(add_printing(session.conn, oid, sid)).respond(content=JPEG)
    result = images.fetch_image(session, oid, CancelToken())
    assert result.path is not None and result.path.read_bytes() == JPEG and not result.error
    assert not list(result.path.parent.glob("*.part"))
    assert images.fetch_image(session, oid, CancelToken()).path == result.path
    assert route.call_count == 1  # the second call found the file
    assert images.cached_images(session, [oid]) == {oid: result.path}
    assert images.cache_size(session) == (1, len(JPEG))


@respx.mock
def test_images_off_means_no_request(session: Session, cfg: Config) -> None:
    enable_images(cfg, False)
    oid = oid_of(session, "Sol Ring")
    route = respx.get(add_printing(session.conn, oid, "22222222-2222-4222-8222-222222222222"))
    result = images.fetch_image(session, oid, CancelToken())
    assert result.path is None and not route.called


@respx.mock
def test_only_scryfall_urls_and_errors_become_a_result(session: Session, cfg: Config) -> None:
    enable_images(cfg, True)
    oid = oid_of(session, "Sol Ring")
    other = add_printing(
        session.conn, oid, "33333333-3333-4333-8333-333333333333", url="https://evil.test/a.jpg"
    )
    route = respx.get(other)
    result = images.fetch_image(session, oid, CancelToken())
    assert result.path is None and "non Scryfall" in result.error and not route.called

    oid = oid_of(session, "Arcane Signet")
    url = add_printing(session.conn, oid, "44444444-4444-4444-8444-444444444444")
    respx.get(url).mock(return_value=httpx.Response(500))
    failed = images.fetch_image(session, oid, CancelToken())
    assert failed.path is None and failed.error
    assert images.cache_size(session) == (0, 0)  # no half-written file


def test_printing_choice_prefers_english_and_a_listed_set_type(session: Session) -> None:
    oid = oid_of(session, "Sol Ring")
    add_printing(
        session.conn, oid, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", lang="de", set_type="core"
    )
    add_printing(session.conn, oid, "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", set_type="promo")
    add_printing(session.conn, oid, "cccccccc-cccc-4ccc-8ccc-cccccccccccc", set_type="commander")
    chosen = images.image_file(session, oid)
    assert chosen is not None and chosen.name.startswith("cccccccc")


def test_clear_images_deletes_only_jpegs(session: Session) -> None:
    folder = images.images_dir(session)
    folder.mkdir(parents=True)
    (folder / "a_normal.jpg").write_bytes(JPEG)
    (folder / "b_normal.jpg").write_bytes(JPEG)
    (folder / "keep.txt").write_text("x")
    assert images.clear_images(session, CancelToken()) == 2
    assert [f.name for f in folder.iterdir()] == ["keep.txt"]


# ------------------------------------------------------------------ card_tip
def test_card_tip_with_and_without_image(session: Session, tmp_path: Path) -> None:
    card = cards.find_card(session, "Sol Ring")
    assert "<img" not in card_tip(card)
    file = tmp_path / "x.jpg"
    file.write_bytes(JPEG)
    tip = card_tip(card, file, 244)
    assert tip.count("<img") == 1 and 'width="244"' in tip
    assert tip.index("<img") < tip.index(card.name)
    assert tip.endswith(card_tip(card).removeprefix("<qt>"))


# ------------------------------------------------------------------ GUI helpers
def card_index(window, name: str) -> QModelIndex:  # type: ignore[no-untyped-def]
    model = window.deck_area.cards.model()
    for g in range(model.rowCount()):
        parent = model.index(g, 0)
        for r in range(model.rowCount(parent)):
            index = model.index(r, 1, parent)
            if model.data(index) == name:
                return index
    raise AssertionError(name)


def select(window, name: str) -> None:  # type: ignore[no-untyped-def]
    tree = window.deck_area.cards
    tree.selectionModel().setCurrentIndex(
        card_index(window, name), QItemSelectionModel.SelectionFlag.ClearAndSelect
    )


def prepare(desktop_deck: Path, names: list[str]) -> dict[str, str]:  # noqa: F811
    conn = open_db(desktop_deck)
    urls = {}
    try:
        for i, name in enumerate(names):
            row = conn.execute("SELECT oracle_id FROM card WHERE name = ?", (name,)).fetchone()
            urls[name] = add_printing(conn, row[0], f"0000000{i}-0000-4000-8000-000000000000")
    finally:
        conn.close()
    return urls


@respx.mock
def test_selection_downloads_after_the_delay_and_updates_the_tooltip(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls = prepare(desktop_deck, ["Sol Ring", "Arcane Signet", "Command Tower"])
    routes = {n: respx.get(u).respond(content=JPEG) for n, u in urls.items()}
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: window.report is not None and not window.jobs.active, timeout=20000)
    starts: list[str] = []
    real = window.fetcher.start
    monkeypatch.setattr(
        window.fetcher, "start", lambda: (starts.append(window.fetcher.name), real())
    )
    for name in ("Sol Ring", "Arcane Signet", "Command Tower"):  # three quick selections
        select(window, name)
    assert not starts  # nothing before the delay
    qtbot.waitUntil(lambda: routes["Command Tower"].called, timeout=20000)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert starts == ["Command Tower"]  # only the last card
    assert not routes["Sol Ring"].called and not routes["Arcane Signet"].called
    card = window.deck_area.cards.cards.card_at(card_index(window, "Command Tower"))
    assert card is not None and "<img" in card.tip
    other = window.deck_area.cards.cards.card_at(card_index(window, "Sol Ring"))
    assert other is not None and "<img" not in other.tip
    assert not errors
    window.close()


@respx.mock(assert_all_called=False)
def test_images_off_selection_starts_nothing(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    cfg: Config,
) -> None:
    urls = prepare(desktop_deck, ["Sol Ring"])
    route = respx.get(urls["Sol Ring"]).respond(content=JPEG)
    base = cfg.defaults
    save_settings(
        replace(
            base,
            ui=replace(base.ui, first_run_complete=True),
            images=replace(base.images, enabled=False),
        )
    )
    window, _ = open_window(qtbot)
    qtbot.waitUntil(lambda: window.report is not None and not window.jobs.active, timeout=20000)
    select(window, "Sol Ring")
    qtbot.wait(700)
    assert "image-fetch" not in window.jobs.active and not route.called
    window.close()


def test_settings_shows_and_clears_the_image_cache(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = desktop_deck.parent / "images"
    folder.mkdir()
    for i in range(3):
        (folder / f"{i}_normal.jpg").write_bytes(JPEG)
    window, _ = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    assert dialog.images_info.text() == other_images_text(3, 3 * len(JPEG), 300)
    assert dialog.images_info.text().startswith("Altre immagini: 3 file, ")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dialog.clear_images_button.click()
    qtbot.waitUntil(
        lambda: dialog.images_info.text() == other_images_text(0, 0, 300), timeout=20000
    )
    assert not list(folder.glob("*.jpg"))
    window.close()


# ------------------------------------------------------------------ refinements
def test_card_command_says_banned(tmp_path: Path, cfg: Config) -> None:
    from tools.fixture_data import populate

    path = tmp_path / "cli.sqlite"
    conn = open_db(path)
    populate(conn, cfg)
    conn.close()
    result = CliRunner().invoke(app, ["card", "Mana Crypt", "--db", str(path)])
    assert "commander: banned" in result.output, result.output
    result = CliRunner().invoke(app, ["card", "Sol Ring", "--db", str(path)])
    assert "commander: legal" in result.output


def test_notice_text_for_a_database_without_bans() -> None:
    old = UpdateCheck(0, ("A", "B"), (), "2026-12-15", local_banned=0)
    assert notice_text(old) == (
        "I tuoi dati non segnano ancora le carte bandite: aggiorna le carte per vederle."
    )
    known = UpdateCheck(0, ("A",), (), "2026-12-15", local_banned=5)
    assert notice_text(known) == "Su Scryfall ci sono 1 cambio di ban (bandite: A)."


def test_short_combo_list() -> None:
    names = [f"c{i}" for i in range(5)]
    assert short_list(names) == "c0, c1 e altre 3"
    assert short_list(names[:2]) == "c0, c1" and short_list([]) == "nessuna"

"""S10: images on mouse hover, deck images kept, the other ones rotate in a limited cache."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest
import respx
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401
from tests.test_s09 import JPEG, add_printing, card_index, prepare

from mtgtool.config import Config
from mtgtool.services import cards, editor, images
from mtgtool.services.progress import CancelToken
from mtgtool.services.session import Session
from mtgtool.settings import load_settings, save_settings


def set_images(cfg: Config, **changes: object) -> None:
    base = load_settings(cfg)
    save_settings(replace(base, images=replace(base.images, **changes)))


def drop(folder: Path, name: str, age: int, size: int = 100) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / name
    file.write_bytes(b"x" * size)
    os.utime(file, (1_000_000 + age, 1_000_000 + age))
    return file


def test_trim_deletes_the_oldest_down_to_ninety_percent(session: Session) -> None:
    folder = images.images_dir(session)
    files = [drop(folder, f"{i}_normal.jpg", i) for i in range(10)]  # 1000 bytes
    other = drop(folder, "notes.txt", 0)
    assert images.trim_cache(session, 1000) == 0  # exactly at the limit
    assert images.trim_cache(session, 950) == 2  # 1000 -> 800 (under 855), oldest two go
    assert [f.exists() for f in files] == [False, False] + [True] * 8
    assert other.exists()  # only .jpg files are touched


def test_trim_respects_keep_and_deck_images(session: Session) -> None:
    oid = cards.find_card(session, "Sol Ring").oracle_id
    add_printing(session.conn, oid, "55555555-5555-4555-8555-555555555555")
    wanted = images.image_file(session, oid)
    assert wanted is not None
    session.conn.execute("INSERT INTO deck(name, created_at) VALUES ('d', 'now')")
    deck_id = session.conn.execute("SELECT deck_id FROM deck").fetchone()[0]
    session.conn.execute(
        "INSERT INTO deck_version(deck_id, version, list_hash, created_at, data_snapshot) "
        "VALUES (?, 1, 'h', 'now', '{}')",
        (deck_id,),
    )
    session.conn.execute(
        "INSERT INTO deck_version_card(deck_id, version, oracle_id, qty, board, slot) "
        "VALUES (?, 1, ?, 1, 'main', 0)",
        (deck_id, oid),
    )
    folder = images.images_dir(session)
    folder.mkdir(parents=True)
    wanted.write_bytes(b"x" * 5000)
    os.utime(wanted, (1, 1))  # the oldest of all, but it belongs to a deck
    old = drop(folder, "a_normal.jpg", 1)
    kept = drop(folder, "b_normal.jpg", 2)
    new = drop(folder, "c_normal.jpg", 3)
    assert images.deck_image_files(session) == {wanted}
    assert images.cache_split(session) == ((1, 5000), (3, 300))
    assert images.trim_cache(session, 50, keep=[kept]) == 2  # old and new; kept stays
    assert wanted.exists() and kept.exists() and not old.exists() and not new.exists()
    session.conn.execute("UPDATE deck SET archived = 1")  # an archived deck no longer protects
    assert images.cache_split(session) == ((0, 0), (2, 5100))
    assert images.trim_cache(session, 0) == 2  # no deck, no keep: both can go
    assert not wanted.exists() and not kept.exists()


@respx.mock
def test_cache_never_exceeds_the_limit(session: Session, cfg: Config) -> None:
    set_images(cfg, max_cache_mb=1)  # tiny images: use a limit smaller than 1 MB below
    big = b"j" * 400_000
    for i, name in enumerate(["Sol Ring", "Arcane Signet", "Command Tower", "Mana Crypt"]):
        try:
            oid = cards.find_card(session, name).oracle_id
        except Exception:
            continue
        url = add_printing(session.conn, oid, f"0000000{i}-0000-4000-8000-000000000000")
        respx.get(url).respond(content=big)
        result = images.fetch_image(session, oid, CancelToken())
        assert result.path is not None and result.path.exists()  # the new one is always kept
        others = images.cache_split(session)[1][1] - result.path.stat().st_size
        assert others <= 1_000_000  # the file just downloaded is kept, the rest fits the limit


def test_missing_and_prefetch_order(session: Session) -> None:
    oid = cards.find_card(session, "Sol Ring").oracle_id
    add_printing(session.conn, oid, "66666666-6666-4666-8666-666666666666")
    assert images.missing_images(session, [oid, oid]) == [oid]
    path = images.image_file(session, oid)
    assert path is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(JPEG)
    assert images.missing_images(session, [oid]) == []


# ------------------------------------------------------------------ GUI
def move(view, name_col_index) -> None:  # type: ignore[no-untyped-def]
    pos = view.visualRect(name_col_index).center()
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(view.viewport().mapToGlobal(pos)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), event)  # through the event filters


@respx.mock
def test_hover_downloads_only_where_the_mouse_stops(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = ["Sol Ring", "Arcane Signet", "Command Tower"]
    urls = prepare(desktop_deck, names)
    routes = {n: respx.get(u).respond(content=JPEG) for n, u in urls.items()}
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: window.report is not None and not window.jobs.active, timeout=20000)
    tree = window.deck_area.cards
    for name in names:  # the mouse runs over three rows without stopping
        move(tree, card_index(window, name))
    qtbot.waitUntil(lambda: routes["Command Tower"].called, timeout=20000)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert not routes["Sol Ring"].called and not routes["Arcane Signet"].called
    card = window.deck_area.cards.cards.card_at(card_index(window, "Command Tower"))
    assert card is not None and "<img" in card.tip
    assert not errors
    window.close()


@respx.mock(assert_all_called=False)
def test_download_cap_per_minute_with_a_fake_clock(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
) -> None:
    window, _ = open_window(qtbot)
    fetcher = window.fetcher
    now = [1000.0]
    fetcher.clock = lambda: now[0]
    cap = window.require_library().gui.image_downloads_per_minute
    assert all(fetcher.allow_download() for _ in range(cap))
    assert not fetcher.allow_download()  # over the cap: ignored
    now[0] += 59
    assert not fetcher.allow_download()
    now[0] += 2  # the first ones left the 60 s window
    assert fetcher.allow_download()
    window.close()


@respx.mock(assert_all_called=False)
def test_images_off_means_no_hover_and_no_prefetch(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    cfg: Config,
) -> None:
    urls = prepare(desktop_deck, ["Sol Ring"])
    route = respx.get(urls["Sol Ring"]).respond(content=JPEG)
    set_images(cfg, enabled=False, prefetch_decks=True)
    window, _ = open_window(qtbot)
    qtbot.waitUntil(lambda: window.report is not None and not window.jobs.active, timeout=20000)
    move(window.deck_area.cards, card_index(window, "Sol Ring"))
    window.fetcher.prefetch()
    qtbot.wait(600)
    assert not route.called and "image-prefetch" not in window.jobs.active
    window.close()


@respx.mock
def test_prefetch_downloads_deck_images_quietly(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    cfg: Config,
) -> None:
    urls = prepare(desktop_deck, ["Sol Ring", "Arcane Signet"])
    routes = [respx.get(u).respond(content=JPEG) for u in urls.values()]
    set_images(cfg, prefetch_decks=True)
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: all(r.called for r in routes), timeout=30000)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert "image-prefetch" in window.jobs.quiet
    assert all(r.call_count == 1 for r in routes)
    assert not errors
    window.close()


@respx.mock
def test_prefetch_uses_one_job_per_image(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    cfg: Config,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls = prepare(desktop_deck, ["Sol Ring", "Arcane Signet"])
    routes = [respx.get(url).respond(content=JPEG) for url in urls.values()]
    set_images(cfg, prefetch_decks=True)
    seen: list[Session] = []
    original = images.fetch_image

    def fetch_image(session: Session, oid: str, cancel: CancelToken) -> images.ImageResult:
        seen.append(session)
        return original(session, oid, cancel)

    monkeypatch.setattr("mtgtool.gui.image_fetch.images.fetch_image", fetch_image)
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: all(route.called for route in routes), timeout=30000)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert len(seen) == 2
    assert seen[0] is not seen[1]
    assert not errors
    window.close()


@respx.mock
def test_results_tooltip_shows_the_image(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
) -> None:
    urls = prepare(desktop_deck, ["Sol Ring"])
    route = respx.get(urls["Sol Ring"]).respond(content=JPEG)
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    window.deck_area.finder.show()
    window.deck_area.show_hits([editor.Hit("Sol Ring", None, None, None)])
    qtbot.waitUntil(lambda: "Sol Ring" in window.deck_area.result_cards, timeout=20000)
    results = window.deck_area.results
    move(results, results.model().index(0, 0))
    qtbot.waitUntil(
        lambda: route.called and "<img" in results.records.tips["Sol Ring"], timeout=20000
    )
    assert not errors
    window.close()


def test_deck_image_files_uses_one_query(session: Session) -> None:
    oid = cards.find_card(session, "Sol Ring").oracle_id
    english = "55555555-5555-4555-8555-555555555555"
    add_printing(session.conn, oid, english)
    add_printing(session.conn, oid, "44444444-4444-4444-8444-444444444444", lang="it")
    session.conn.execute("INSERT INTO deck(name, created_at) VALUES ('d', 'now')")
    deck_id = session.conn.execute("SELECT deck_id FROM deck").fetchone()[0]
    session.conn.execute(
        "INSERT INTO deck_version(deck_id, version, list_hash, created_at, data_snapshot) "
        "VALUES (?, 1, 'h', 'now', '{}')",
        (deck_id,),
    )
    session.conn.execute(
        "INSERT INTO deck_version_card(deck_id, version, oracle_id, qty, board, slot) "
        "VALUES (?, 1, ?, 1, 'main', 0)",
        (deck_id, oid),
    )
    expected = images.image_file(session, oid)
    assert expected == images.images_dir(session) / f"{english}_normal.jpg"
    statements: list[str] = []
    session.conn.set_trace_callback(statements.append)
    try:
        found = images.deck_image_files(session)
    finally:
        session.conn.set_trace_callback(None)
    assert found == {expected}
    assert len(statements) == 1

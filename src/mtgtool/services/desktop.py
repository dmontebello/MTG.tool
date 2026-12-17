"""Desktop use cases and worker-local database lifetime."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import httpx

from mtgtool.config import Gui, UserSettings, cache_path, data_dir, db_path, override_file
from mtgtool.db import repo_decks
from mtgtool.metrics.common import commander_identity
from mtgtool.services import cards, decks, images, maintenance
from mtgtool.services.errors import ServiceError
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session, load_cfg, open_session
from mtgtool.services.settings import DEFAULT_TOKEN_NAME, read_secret, store_settings, user_settings
from mtgtool.sync.cardtrader import BASE_URL, auth_headers

# Reports and price reads can populate caches. Serialize these as well as explicit writes.
_database_lock = Lock()


def log_directory() -> Path:
    path = data_dir(load_cfg()) / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def override_path() -> Path:
    path = override_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch(exist_ok=True)
    return path


@contextmanager
def worker_session(cancel: CancelToken) -> Iterator[Session]:
    while not _database_lock.acquire(timeout=0.05):
        cancel.check()
    try:
        cancel.check()
        session = open_session()
        try:
            session.conn.set_progress_handler(lambda: int(cancel.cancelled), 2000)
            yield session
        finally:
            session.close()
    finally:
        _database_lock.release()


@dataclass(frozen=True, slots=True)
class VersionNode:
    """A saved version in the library tree."""

    version: int
    created_at: str  # ISO date and time
    note: str


@dataclass(frozen=True, slots=True)
class DeckNode:
    """A deck of the library tree: its colours and its versions (newest first)."""

    name: str
    commander: str
    colors: str  # colour identity of the commander in WUBRG order ("WB")
    archived: bool
    versions: tuple[VersionNode, ...]


@dataclass(frozen=True, slots=True)
class Library:
    gui: Gui
    decks: list[tuple[decks.DeckSummary, str]]
    settings: UserSettings
    sync: list[tuple[str, str]]
    directory: Path
    override: Path
    size: int
    deck_size: int  # cards of a complete deck, commander included
    max_changes: int  # default limit of cards changed by a search for suggestions
    tree: list[DeckNode]  # every deck, archived ones included
    has_token: bool  # a CardTrader token is saved (credential store or environment)
    set_types: tuple[str, ...]  # Scryfall set types in the database (profile form choices)
    countries: tuple[str, ...]  # seller countries found in the CardTrader listings
    images: tuple[tuple[int, int], tuple[int, int]]  # (files, bytes): decks' images, other ones


def library(session: Session, progress: ProgressFn, cancel: CancelToken) -> Library:
    path = data_dir(session.cfg)
    cards.refresh_classification(session, progress, cancel)
    rows = []
    summaries = list(decks.list_decks(session))
    for i, summary in enumerate(summaries, start=1):
        cancel.check()
        deck = decks.load_deck(session, summary.name, summary.version)
        commanders = ", ".join(e.card.name for e in deck.entries if e.board == "commander")
        rows.append((summary, commanders))
        progress("library", i, len(summaries), f"Mazzo {summary.name}")
    sync = session.conn.execute(
        "SELECT source, MAX(finished_at) FROM sync_run GROUP BY source ORDER BY source"
    )
    size = 0
    for file in path.rglob("*"):
        cancel.check()
        if file.is_file():
            size += file.stat().st_size
    return Library(
        session.cfg.gui,
        rows,
        user_settings(session.cfg),
        [(r[0], r[1] or "—") for r in sync],
        path,
        override_file(),
        size,
        session.cfg.metrics.n_cards + 1,
        session.cfg.opt.max_changes_default,
        library_tree(session),
        has_token(),
        *profile_choices(session),
        images.cache_split(session),
    )


def profile_choices(session: Session) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(set types, seller countries) present in the database: the choices of the profile form."""
    set_types = session.conn.execute(
        "SELECT DISTINCT set_type FROM printing WHERE set_type IS NOT NULL ORDER BY set_type"
    ).fetchall()
    countries = session.conn.execute(
        "SELECT DISTINCT seller_country FROM ct_listing WHERE seller_country IS NOT NULL "
        "ORDER BY seller_country"
    ).fetchall()
    return tuple(r[0] for r in set_types), tuple(r[0] for r in countries)


def has_token() -> bool:
    """Whether a CardTrader token is saved; an unreadable credential store counts as "no"."""
    try:
        return bool(read_secret(DEFAULT_TOKEN_NAME))
    except ServiceError:
        return False


def library_tree(session: Session) -> list[DeckNode]:
    """Every deck (archived ones too, by name) with its versions, the newest first."""
    nodes = []
    for deck in repo_decks.list_decks(session.conn, include_archived=True):
        versions = tuple(
            VersionNode(v["version"], v["created_at"], v["note"])
            for v in reversed(repo_decks.list_versions(session.conn, deck["deck_id"]))
        )
        latest = versions[0].version if versions else None
        entries = decks.load_deck(session, deck["name"], latest).entries if versions else []
        commanders = ", ".join(e.card.name for e in entries if e.board == "commander")
        nodes.append(
            DeckNode(
                deck["name"],
                commanders,
                "".join(commander_identity(entries)),
                bool(deck["archived"]),
                versions,
            )
        )
    return nodes


def rename_deck(session: Session, old: str, new: str) -> None:
    """Give a deck another name (its versions, statistics and suggestions follow it)."""
    new = new.strip()
    deck = decks.require_deck(session, old)
    if not new:
        raise ServiceError("the new name of the deck cannot be empty")
    if new == old:
        return
    if repo_decks.get_deck(session.conn, new) is not None:
        raise ServiceError(f"a deck named {new!r} already exists")
    with session.conn:
        session.conn.execute("UPDATE deck SET name = ? WHERE deck_id = ?", (new, deck["deck_id"]))


def set_version_note(session: Session, name: str, version: int, note: str) -> None:
    """Change the note of a saved version (the cards of the version stay as they are)."""
    note = note.strip()
    if not note:
        raise ServiceError("the note of a version cannot be empty")
    deck = decks.require_deck(session, name)
    if repo_decks.get_version(session.conn, deck["deck_id"], version) is None:
        raise ServiceError(f"deck {name!r} has no version {version}")
    with session.conn:
        session.conn.execute(
            "UPDATE deck_version SET note = ? WHERE deck_id = ? AND version = ?",
            (note, deck["deck_id"], version),
        )


def archive(session: Session, name: str) -> None:
    with session.conn:
        session.conn.execute("UPDATE deck SET archived=1 WHERE name=?", (name,))


def unarchive(session: Session, name: str) -> None:
    with session.conn:
        session.conn.execute("UPDATE deck SET archived=0 WHERE name=?", (name,))


def delete_deck(session: Session, name: str, confirm: str) -> int:
    """Delete a deck and everything saved with it; returns how many versions were removed.

    ``confirm`` must repeat the deck name: an explicit choice of the user (AGENTS.md rule 9).
    """
    if confirm != name:
        raise ServiceError("to delete a deck, type its name exactly")
    conn = session.conn
    row = conn.execute("SELECT deck_id FROM deck WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise ServiceError(f"unknown deck {name!r}")
    deck_id = int(row[0])
    count_sql = "SELECT COUNT(*) FROM deck_version WHERE deck_id = ?"
    versions = int(conn.execute(count_sql, (deck_id,)).fetchone()[0])
    tables = [
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if r[0] not in ("deck", "deck_version")
        and any(c[1] == "deck_id" for c in conn.execute(f"PRAGMA table_info({r[0]})"))
    ]
    with conn:
        for table in tables:  # children first, then the versions, then the deck
            conn.execute(f"DELETE FROM {table} WHERE deck_id = ?", (deck_id,))
        conn.execute("DELETE FROM deck_version WHERE deck_id = ?", (deck_id,))
        conn.execute("DELETE FROM deck WHERE deck_id = ?", (deck_id,))
    return versions


def preferences(
    session: Session,
    theme: str,
    images: bool,
    games: int,
    batch: int,
    seed: int,
    check_on_start: bool | None = None,
    max_cache_mb: int | None = None,
    prefetch_decks: bool | None = None,
) -> None:
    settings = user_settings(session.cfg)
    store_settings(
        replace(
            settings,
            ui=replace(settings.ui, theme=theme),
            images=replace(
                settings.images,
                enabled=images,
                max_cache_mb=settings.images.max_cache_mb if max_cache_mb is None else max_cache_mb,
                prefetch_decks=settings.images.prefetch_decks
                if prefetch_decks is None
                else prefetch_decks,
            ),
            sync=settings.sync
            if check_on_start is None
            else replace(settings.sync, check_on_start=check_on_start),
            sim=replace(settings.sim, n_games_default=games, live_batch=batch, seed=seed),
        )
    )


def complete_setup(session: Session) -> None:
    settings = user_settings(session.cfg)
    store_settings(replace(settings, ui=replace(settings.ui, first_run_complete=True)))


def verify_token(session: Session, token: str) -> str:
    credential = token or read_secret(DEFAULT_TOKEN_NAME)
    if not credential:
        raise ServiceError("Inserisci un token CardTrader.")
    response = httpx.get(
        f"{BASE_URL}/info", headers=auth_headers(credential), timeout=session.cfg.sync.timeout_s
    )
    response.raise_for_status()
    return "Token verificato"


def clear_cache(session: Session, cancel: CancelToken) -> None:
    root = cache_path(session.cfg).resolve()
    for path in root.rglob("*"):
        cancel.check()
        if path.is_file() and root in path.resolve().parents:
            path.unlink()


def database_copy(
    session: Session, file: str, restore: bool, progress: ProgressFn, cancel: CancelToken
) -> None:
    live = db_path(session.cfg).resolve()
    path = Path(file).resolve()
    if live == path:
        raise ServiceError("Seleziona un file diverso dal database in uso.")

    def update(status: int, remaining: int, total: int) -> None:
        cancel.check()
        progress("backup", total - remaining, total, path.name)

    if restore:
        maintenance.check_backup(file)
        source = sqlite3.connect(file)
        try:
            source.backup(session.conn, pages=256, progress=update)
        finally:
            source.close()
    else:
        with NamedTemporaryFile(dir=path.parent, suffix=".partial", delete=False) as handle:
            temp = Path(handle.name)
        try:
            target = sqlite3.connect(temp)
            try:
                session.conn.backup(target, pages=256, progress=update)
            finally:
                target.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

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
from mtgtool.services import cards, decks, maintenance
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
class Library:
    gui: Gui
    decks: list[tuple[decks.DeckSummary, str]]
    settings: UserSettings
    sync: list[tuple[str, str]]
    directory: Path
    override: Path
    size: int


def library(session: Session, progress: ProgressFn, cancel: CancelToken) -> Library:
    path = data_dir(session.cfg)
    cards.refresh_classification(session, progress, cancel)
    rows = []
    for summary in decks.list_decks(session):
        cancel.check()
        progress("library", 0, 0, summary.name)
        deck = decks.load_deck(session, summary.name, summary.version)
        commanders = ", ".join(e.card.name for e in deck.entries if e.board == "commander")
        rows.append((summary, commanders))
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
    )


def archive(session: Session, name: str) -> None:
    with session.conn:
        session.conn.execute("UPDATE deck SET archived=1 WHERE name=?", (name,))


def preferences(
    session: Session, theme: str, images: bool, games: int, batch: int, seed: int
) -> None:
    settings = user_settings(session.cfg)
    store_settings(
        replace(
            settings,
            ui=replace(settings.ui, theme=theme),
            images=replace(settings.images, enabled=images),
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

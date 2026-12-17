from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from tools.fixture_data import import_liesa, populate

from mtgtool.config import Config, load_config
from mtgtool.db.connection import open_db
from mtgtool.db.repo_cards import find_card
from mtgtool.services.session import Session
from mtgtool.settings import save_settings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def cfg() -> Config:
    default = load_config()
    return replace(
        default,
        sim=replace(default.sim, n_games=500),
        defaults=replace(
            default.defaults,
            sim=replace(default.defaults.sim, n_games_default=500),
            sync=replace(default.defaults.sync, check_on_start=False),  # S08: no network in tests
            images=replace(default.defaults.images, prefetch_decks=False),  # S10: no background
        ),
    )


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("APPDATA", "XDG_CONFIG_HOME", "MTGTOOL_DATA_DIR"):
        monkeypatch.setenv(name, str(tmp_path))
    # no network in the tests: the start-up check (S08) is off unless a test turns it on
    base = load_config().defaults
    save_settings(
        replace(
            base,
            sync=replace(base.sync, check_on_start=False),
            images=replace(base.images, prefetch_decks=False),  # S10: no background downloads
        )
    )


@pytest.fixture
def db(cfg: Config) -> Iterator[sqlite3.Connection]:
    conn = open_db(":memory:")
    populate(conn, cfg)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def session(db: sqlite3.Connection, cfg: Config) -> Session:
    return Session(cfg, db)


@pytest.fixture
def liesa(session: Session) -> Session:
    import_liesa(session)
    return session


@pytest.fixture
def card_id(db: sqlite3.Connection):
    def lookup(name: str) -> str:
        card = find_card(db, name)
        assert card is not None, name
        return card.oracle_id

    return lookup

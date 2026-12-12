"""Configuration + database handle passed to every service."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from mtgtool.config import Config, ConfigError, db_path, load_config
from mtgtool.db.connection import open_db
from mtgtool.services.errors import ConfigProblem, DatabaseMissing


@dataclass(slots=True)
class Session:
    """What a use case needs: the validated configuration and an open (migrated) database."""

    cfg: Config
    conn: sqlite3.Connection

    def close(self) -> None:
        self.conn.close()


def load_cfg() -> Config:
    """Load ``config/default.toml`` (+ user override); :class:`ConfigProblem` if invalid."""
    try:
        return load_config()
    except ConfigError as exc:
        raise ConfigProblem(str(exc)) from exc


def open_session(
    db: Path | None = None, *, create: bool = True, cfg: Config | None = None
) -> Session:
    """Open the database (``db`` or the configured path). ``create=False`` requires it to exist."""
    cfg = cfg or load_cfg()
    path = db if db is not None else db_path(cfg)
    try:
        return Session(cfg, open_db(path, create=create))
    except FileNotFoundError as exc:
        raise DatabaseMissing(str(exc)) from exc

"""Deck, version and card-row queries (docs/02 «Mazzi e versioni»)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from mtgtool.domain.models import DeckCard


def get_deck(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM deck WHERE name = ?", (name,)).fetchone()  # type: ignore[no-any-return]


def list_decks(conn: sqlite3.Connection, *, include_archived: bool = False) -> list[sqlite3.Row]:
    sql = (
        "SELECT * FROM deck"
        + ("" if include_archived else " WHERE archived = 0")
        + " ORDER BY name"
    )
    return conn.execute(sql).fetchall()


def theme_override(conn: sqlite3.Connection, deck_id: int) -> str | None:
    row = conn.execute("SELECT theme_override FROM deck WHERE deck_id = ?", (deck_id,)).fetchone()
    return row[0] if row and row[0] else None


def set_theme_override(conn: sqlite3.Connection, deck_id: int, theme: str | None) -> None:
    with conn:
        conn.execute("UPDATE deck SET theme_override = ? WHERE deck_id = ?", (theme, deck_id))


def latest_version(conn: sqlite3.Connection, deck_id: int) -> int | None:
    row = conn.execute(
        "SELECT MAX(version) FROM deck_version WHERE deck_id = ?", (deck_id,)
    ).fetchone()
    return row[0] if row and row[0] is not None else None


def get_version(conn: sqlite3.Connection, deck_id: int, version: int) -> sqlite3.Row | None:
    return conn.execute(  # type: ignore[no-any-return]
        "SELECT * FROM deck_version WHERE deck_id = ? AND version = ?", (deck_id, version)
    ).fetchone()


def list_versions(conn: sqlite3.Connection, deck_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM deck_version WHERE deck_id = ? ORDER BY version", (deck_id,)
    ).fetchall()


def version_cards(conn: sqlite3.Connection, deck_id: int, version: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT oracle_id, qty, board, locked, slot FROM deck_version_card "
        "WHERE deck_id = ? AND version = ? ORDER BY board, slot, oracle_id",
        (deck_id, version),
    ).fetchall()


def to_deck_cards(rows: Sequence[sqlite3.Row]) -> tuple[DeckCard, ...]:
    return tuple(DeckCard(r["oracle_id"], r["qty"], r["board"], bool(r["locked"])) for r in rows)


def sync_snapshot(conn: sqlite3.Connection) -> dict[str, str]:
    """``max(finished_at)`` per source of successful syncs (docs/07 §4 ``data_snapshot``)."""
    return {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT source, MAX(finished_at) FROM sync_run WHERE status = 'ok' GROUP BY source"
        )
        if r[1]
    }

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


def chosen_themes(conn: sqlite3.Connection, deck_id: int) -> list[str]:
    """The themes the user chose for the deck, in order (first = primary); [] = automatic."""
    rows = conn.execute(
        "SELECT theme FROM deck_theme WHERE deck_id = ? ORDER BY position", (deck_id,)
    )
    return [r[0] for r in rows]


def set_chosen_themes(conn: sqlite3.Connection, deck_id: int, themes: Sequence[str]) -> None:
    """Replace the chosen themes (``[]`` goes back to automatic)."""
    with conn:
        conn.execute("DELETE FROM deck_theme WHERE deck_id = ?", (deck_id,))
        conn.executemany(
            "INSERT INTO deck_theme(deck_id, theme, position) VALUES (?, ?, ?)",
            [(deck_id, t, i) for i, t in enumerate(dict.fromkeys(themes))],
        )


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

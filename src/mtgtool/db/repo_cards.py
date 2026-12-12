"""Card queries (docs/00 §5 name lookup)."""

from __future__ import annotations

import difflib
import json
import sqlite3
from collections.abc import Iterator

from mtgtool.domain.models import Card
from mtgtool.domain.parsing import normalize_name

CLOSE_MATCH_CUTOFF = 0.8  # docs/07 §1.4
CLOSE_MATCH_COUNT = 3


def card_from_row(row: sqlite3.Row) -> Card:
    return Card(
        oracle_id=row["oracle_id"],
        name=row["name"],
        mana_cost=row["mana_cost"],
        cmc=row["cmc"],
        type_line=row["type_line"],
        oracle_text=row["oracle_text"],
        colors=tuple(json.loads(row["colors"])),
        color_identity=tuple(json.loads(row["color_identity"])),
        produced_mana=tuple(json.loads(row["produced_mana"])),
        keywords=tuple(json.loads(row["keywords"])),
        power=row["power"],
        toughness=row["toughness"],
        is_land=bool(row["is_land"]),
        is_basic=bool(row["is_basic"]),
        is_game_changer=bool(row["is_game_changer"]),
        legal_commander=bool(row["legal_commander"]),
        edhrec_rank=row["edhrec_rank"],
        salt=row["salt"],
    )


def iter_cards(conn: sqlite3.Connection) -> Iterator[Card]:
    for row in conn.execute("SELECT * FROM card ORDER BY oracle_id"):
        yield card_from_row(row)


def find_card(conn: sqlite3.Connection, name: str) -> Card | None:
    """Exact ``name_norm`` match, then ``front_name_norm`` (docs/07 §1.4)."""
    norm = normalize_name(name)
    row = conn.execute("SELECT * FROM card WHERE name_norm = ?", (norm,)).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM card WHERE front_name_norm = ?", (norm,)).fetchone()
    return card_from_row(row) if row else None


def suggest_names(conn: sqlite3.Connection, name: str) -> list[str]:
    """Closest card names (``difflib``, cutoff 0.8) for a failed lookup."""
    norm = normalize_name(name)
    by_norm = {r["name_norm"]: r["name"] for r in conn.execute("SELECT name, name_norm FROM card")}
    close = difflib.get_close_matches(
        norm, list(by_norm), n=CLOSE_MATCH_COUNT, cutoff=CLOSE_MATCH_CUTOFF
    )
    return [by_norm[c] for c in close]


def card_roles(conn: sqlite3.Connection, oracle_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT role, intensity, source FROM card_role WHERE oracle_id = ? "
        "ORDER BY intensity DESC, role",
        (oracle_id,),
    ).fetchall()


def card_features(conn: sqlite3.Connection, oracle_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT feature, value FROM card_feature WHERE oracle_id = ? ORDER BY feature", (oracle_id,)
    ).fetchall()


def card_mechanics(conn: sqlite3.Connection, oracle_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT mechanic, direction, weight FROM card_mechanic WHERE oracle_id = ? "
        "ORDER BY direction, mechanic",
        (oracle_id,),
    ).fetchall()


def cheapest_printing_cents(conn: sqlite3.Connection, oracle_id: str) -> int | None:
    """Lowest non-foil EUR price among printings (Scryfall); consolidated prices come in E1."""
    row = conn.execute(
        "SELECT MIN(price_eur_cents) FROM printing "
        "WHERE oracle_id = ? AND price_eur_cents IS NOT NULL",
        (oracle_id,),
    ).fetchone()
    return row[0] if row and row[0] is not None else None

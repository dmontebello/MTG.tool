"""Join deck rows with cards and their classification (input of the metrics)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Sequence

from mtgtool.db.repo_cards import card_from_row
from mtgtool.domain.models import DeckCard, DeckEntry


def load_entries(conn: sqlite3.Connection, cards: Sequence[DeckCard]) -> list[DeckEntry]:
    """``DeckEntry`` for every deck row, ordered commander → main → maybe, then by name."""
    ids = list(dict.fromkeys(c.oracle_id for c in cards))
    marks = ",".join("?" * len(ids)) or "NULL"
    rows = {
        r["oracle_id"]: card_from_row(r)
        for r in conn.execute(f"SELECT * FROM card WHERE oracle_id IN ({marks})", ids)
    }
    roles: dict[str, dict[str, float]] = defaultdict(dict)
    for r in conn.execute(
        f"SELECT oracle_id, role, intensity FROM card_role WHERE oracle_id IN ({marks})", ids
    ):
        roles[r[0]][r[1]] = r[2]
    feats: dict[str, dict[str, float]] = defaultdict(dict)
    for r in conn.execute(
        f"SELECT oracle_id, feature, value FROM card_feature WHERE oracle_id IN ({marks})", ids
    ):
        feats[r[0]][r[1]] = r[2]
    mechs: dict[str, dict[tuple[str, str], float]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT oracle_id, mechanic, direction, weight FROM card_mechanic "
        f"WHERE oracle_id IN ({marks})",
        ids,
    ):
        mechs[r[0]][(r[1], r[2])] = r[3]
    missing = [c.oracle_id for c in cards if c.oracle_id not in rows]
    if missing:
        raise KeyError(f"cards missing from the database: {missing[:5]}")
    order = {"commander": 0, "main": 1, "maybe": 2}
    entries = [
        DeckEntry(
            card=rows[c.oracle_id],
            qty=c.qty,
            board=c.board,
            locked=c.locked,
            roles=dict(roles[c.oracle_id]),
            features=dict(feats[c.oracle_id]),
            mechanics=dict(mechs[c.oracle_id]),
        )
        for c in cards
    ]
    entries.sort(key=lambda e: (order[e.board], e.card.name.casefold()))
    return entries

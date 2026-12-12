"""EDHREC data access (docs/02 «EDHREC»)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EdhrecCommander:
    slug: str
    potential_decks: int
    tag_counts: dict[str, int]  # theme display name -> number of decks
    fetched_at: str


def get_commander(conn: sqlite3.Connection, slug: str | None) -> EdhrecCommander | None:
    if not slug:
        return None
    row = conn.execute(
        "SELECT * FROM edhrec_commander WHERE commander_slug = ?", (slug,)
    ).fetchone()
    if row is None:
        return None
    return EdhrecCommander(
        slug=row["commander_slug"],
        potential_decks=row["potential_decks"] or 0,
        tag_counts={k: int(v) for k, v in json.loads(row["tag_counts"]).items()},
        fetched_at=row["fetched_at"],
    )


def theme_profiles(
    conn: sqlite3.Connection, slug: str
) -> dict[str, dict[str, tuple[float, float]]]:
    """``theme -> {oracle_id: (inclusion, synergy)}`` from ``edhrec_theme_card``."""
    profiles: dict[str, dict[str, tuple[float, float]]] = {}
    for row in conn.execute(
        "SELECT theme, oracle_id, inclusion, synergy FROM edhrec_theme_card "
        "WHERE commander_slug = ?",
        (slug,),
    ):
        profiles.setdefault(row["theme"], {})[row["oracle_id"]] = (row["inclusion"], row["synergy"])
    return profiles


def card_stats(conn: sqlite3.Connection, slug: str | None) -> dict[str, tuple[float, float]]:
    """``oracle_id -> (max inclusion, max synergy)`` over every EDHREC list of the commander."""
    if not slug:
        return {}
    return {
        r["oracle_id"]: (r["inc"], r["syn"])
        for r in conn.execute(
            "SELECT oracle_id, MAX(inclusion) AS inc, MAX(synergy) AS syn FROM edhrec_card "
            "WHERE commander_slug = ? GROUP BY oracle_id",
            (slug,),
        )
    }

"""EDHREC data access (docs/02 «EDHREC»)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class EdhrecCommander:
    slug: str
    potential_decks: int
    tag_counts: dict[str, int]  # theme display name -> number of decks
    fetched_at: str
    tag_slugs: dict[str, str] = field(default_factory=dict)  # theme display name -> URL slug


def get_commander(conn: sqlite3.Connection, slug: str | None) -> EdhrecCommander | None:
    if not slug:
        return None
    row = conn.execute(
        "SELECT * FROM edhrec_commander WHERE commander_slug = ?", (slug,)
    ).fetchone()
    if row is None:
        return None
    raw = json.loads(row["tag_counts"])
    # new format {theme: {"count": n, "slug": s}} (S07); the old one is {theme: n}
    counts = {k: int(v["count"] if isinstance(v, dict) else v) for k, v in raw.items()}
    slugs = {k: str(v["slug"]) for k, v in raw.items() if isinstance(v, dict) and v.get("slug")}
    return EdhrecCommander(
        slug=row["commander_slug"],
        potential_decks=row["potential_decks"] or 0,
        tag_counts=counts,
        fetched_at=row["fetched_at"],
        tag_slugs=slugs,
    )


def downloaded_themes(conn: sqlite3.Connection, slug: str | None) -> set[str]:
    """The themes of the commander whose cards are in ``edhrec_theme_card``."""
    if not slug:
        return set()
    rows = conn.execute(
        "SELECT DISTINCT theme FROM edhrec_theme_card WHERE commander_slug = ?", (slug,)
    )
    return {r[0] for r in rows}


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

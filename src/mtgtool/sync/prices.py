"""Scryfall fallback quotes and the consolidated reference price (docs/01 §7)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from mtgtool.config import Config

SCRYFALL = "scryfall"
BASIC_SOURCE = "basic"


@dataclass(frozen=True, slots=True)
class ConsolidationSummary:
    priced: int
    unpriced: int
    by_source: dict[str, int]


def refresh_scryfall_quotes(conn: sqlite3.Connection) -> int:
    """One quote per printing from the Scryfall EUR price already stored in ``printing``."""
    now = datetime.now(UTC).isoformat()
    with conn:
        conn.execute("DELETE FROM price_quote WHERE source = ?", (SCRYFALL,))
        cur = conn.execute(
            "INSERT INTO price_quote(source, scryfall_id, oracle_id, price_cents, fetched_at) "
            "SELECT ?, scryfall_id, oracle_id, price_eur_cents, ? FROM printing "
            "WHERE price_eur_cents IS NOT NULL AND price_eur_cents > 0",
            (SCRYFALL, now),
        )
    return cur.rowcount


def consolidate(conn: sqlite3.Connection, cfg: Config) -> ConsolidationSummary:
    """``card_price``: per card the minimum quote of the first source (by priority) that has one.

    Basic lands get the fixed price; cards without any quote get ``NULL`` (docs/01 §7).
    """
    now = datetime.now(UTC).isoformat()
    today = now[:10]
    best: dict[str, tuple[int, str, str]] = {}
    for source in reversed(cfg.prices.source_priority):  # higher priority overwrites
        for r in conn.execute(
            "SELECT oracle_id, price_cents, scryfall_id, ROW_NUMBER() OVER ("
            "PARTITION BY oracle_id ORDER BY price_cents, scryfall_id) AS rank "
            "FROM price_quote WHERE source = ?",
            (source,),
        ):
            if r["rank"] == 1:
                best[r["oracle_id"]] = (r["price_cents"], source, r["scryfall_id"])
    rows: list[tuple[str, int | None, str | None, str | None, str]] = []
    counts: dict[str, int] = {}
    unpriced = 0
    for oracle_id, is_basic in conn.execute("SELECT oracle_id, is_basic FROM card"):
        if is_basic:
            rows.append((oracle_id, cfg.prices.basic_land_cents, BASIC_SOURCE, None, now))
            counts[BASIC_SOURCE] = counts.get(BASIC_SOURCE, 0) + 1
        elif oracle_id in best:
            cents, source, scryfall_id = best[oracle_id]
            rows.append((oracle_id, cents, source, scryfall_id, now))
            counts[source] = counts.get(source, 0) + 1
        else:
            rows.append((oracle_id, None, None, None, now))
            unpriced += 1
    with conn:
        conn.execute("DELETE FROM card_price")
        conn.executemany(
            "INSERT INTO card_price(oracle_id, price_cents, source, scryfall_id, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO price_history(oracle_id, day, price_cents) VALUES (?, ?, ?)",
            [(oid, today, cents) for oid, cents, *_ in rows if cents is not None],
        )
    return ConsolidationSummary(len(rows) - unpriced, unpriced, counts)

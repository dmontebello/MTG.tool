"""Reference prices (docs/01 §7); falls back to Scryfall until the price sources (E1)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from mtgtool.config import Config


def reference_prices(
    conn: sqlite3.Connection, cfg: Config, oracle_ids: Sequence[str]
) -> dict[str, int | None]:
    """``oracle_id -> cents`` or ``None``: ``card_price`` first, else cheapest Scryfall printing.

    Basic lands use the fixed ``prices.basic_land_cents``.
    """
    result: dict[str, int | None] = {}
    ids = list(dict.fromkeys(oracle_ids))
    for start in range(0, len(ids), 500):
        chunk = ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        basics = {
            r[0]
            for r in conn.execute(
                f"SELECT oracle_id FROM card WHERE is_basic = 1 AND oracle_id IN ({marks})", chunk
            )
        }
        consolidated = {
            r[0]: r[1]
            for r in conn.execute(
                f"SELECT oracle_id, price_cents FROM card_price WHERE oracle_id IN ({marks})", chunk
            )
        }
        scryfall = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT oracle_id, MIN(price_eur_cents) FROM printing "
                f"WHERE price_eur_cents IS NOT NULL AND oracle_id IN ({marks}) GROUP BY oracle_id",
                chunk,
            )
        }
        for oid in chunk:
            if oid in basics:
                result[oid] = cfg.prices.basic_land_cents
            elif consolidated.get(oid) is not None:
                result[oid] = consolidated[oid]
            else:
                result[oid] = scryfall.get(oid)
    return result

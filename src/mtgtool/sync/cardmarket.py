"""Cardmarket price guide → ``price_quote(source='cardmarket')`` (docs/01 §6)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from mtgtool.config import Config
from mtgtool.sync.http import HttpClient

SOURCE = "cardmarket"
Progress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class CardmarketSummary:
    products: int  # entries in the price guide
    quotes: int  # printings that got a quote


def parse_price_guide(data: Mapping[str, Any], field: str) -> dict[int, int]:
    """``idProduct → cents`` from ``priceGuides[]`` using the configured (non-foil) field."""
    prices: dict[int, int] = {}
    for item in data.get("priceGuides", []):
        value = item.get(field)
        if value is None or value <= 0:
            continue
        prices[int(item["idProduct"])] = round(float(value) * 100)
    return prices


def sync_cardmarket(
    conn: sqlite3.Connection, http: HttpClient, cfg: Config, progress: Progress | None = None
) -> CardmarketSummary:
    """Download the daily price guide and store one quote per printing with a ``cardmarket_id``."""
    say = progress or (lambda _msg: None)
    data = http.get_json(cfg.prices.cardmarket_url, ttl_h=cfg.sync.ttl_hours["cardmarket"])
    prices = parse_price_guide(data, cfg.prices.cardmarket_field)
    say(f"cardmarket: {len(prices)} priced products")
    now = datetime.now(UTC).isoformat()
    rows = [
        (SOURCE, r["scryfall_id"], r["oracle_id"], prices[r["cardmarket_id"]], now)
        for r in conn.execute(
            "SELECT scryfall_id, oracle_id, cardmarket_id FROM printing "
            "WHERE cardmarket_id IS NOT NULL"
        )
        if r["cardmarket_id"] in prices
    ]
    with conn:
        conn.execute("DELETE FROM price_quote WHERE source = ?", (SOURCE,))
        conn.executemany(
            "INSERT OR REPLACE INTO price_quote(source, scryfall_id, oracle_id, price_cents, "
            "fetched_at) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
    return CardmarketSummary(len(prices), len(rows))

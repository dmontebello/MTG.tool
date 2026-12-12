"""Prices of the active purchase profile (docs/12 §4): the single read path for every module."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.settings import active_profile, load_settings

CHUNK = 500


@dataclass(frozen=True, slots=True)
class PriceInfo:
    """A price with its provenance: ``source`` is cardtrader | cardmarket | basic | none."""

    cents: int | None
    source: str
    n_listings: int


NO_PRICE = PriceInfo(None, "none", 0)


def active_profile_name(conn: sqlite3.Connection, cfg: Config) -> str:
    """Name of the active profile (from ``settings.toml``), mirrored in ``price_state``."""
    name = active_profile(load_settings(cfg)).name
    row = conn.execute("SELECT active FROM price_state WHERE id = 1").fetchone()
    if row is None or row[0] != name:
        with conn:
            conn.execute("INSERT OR REPLACE INTO price_state(id, active) VALUES (1, ?)", (name,))
    return name


def set_active_state(conn: sqlite3.Connection, name: str) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO price_state(id, active) VALUES (1, ?)", (name,))


def ensure_profile_prices(conn: sqlite3.Connection, cfg: Config, name: str) -> None:
    """Compute a profile's prices (offline) the first time they are needed."""
    if conn.execute(
        "SELECT 1 FROM card_price_profile WHERE profile = ? LIMIT 1", (name,)
    ).fetchone():
        return
    from mtgtool.sync.prices import compute_profile_prices  # local: db must not import sync early

    compute_profile_prices(conn, cfg, active_profile(load_settings(cfg), name))


def price_details(
    conn: sqlite3.Connection,
    cfg: Config,
    oracle_ids: Sequence[str],
    profile: str | None = None,
) -> dict[str, PriceInfo]:
    """``oracle_id -> PriceInfo`` under a profile (default: the active one)."""
    name = profile or active_profile_name(conn, cfg)
    ensure_profile_prices(conn, cfg, name)
    result: dict[str, PriceInfo] = {}
    ids = list(dict.fromkeys(oracle_ids))
    for start in range(0, len(ids), CHUNK):
        chunk = ids[start : start + CHUNK]
        marks = ",".join("?" * len(chunk))
        for r in conn.execute(
            "SELECT oracle_id, price_cents, source, n_listings FROM card_price_profile "
            f"WHERE profile = ? AND oracle_id IN ({marks})",
            (name, *chunk),
        ):
            result[r["oracle_id"]] = PriceInfo(r["price_cents"], r["source"], r["n_listings"])
    return {oid: result.get(oid, NO_PRICE) for oid in ids}


def get_price(
    conn: sqlite3.Connection, cfg: Config, oracle_id: str, profile: str | None = None
) -> int | None:
    """The price of one card in cents under a profile (default: active), ``None`` if unknown."""
    return price_details(conn, cfg, [oracle_id], profile)[oracle_id].cents


def reference_prices(
    conn: sqlite3.Connection,
    cfg: Config,
    oracle_ids: Sequence[str],
    profile: str | None = None,
) -> dict[str, int | None]:
    """``oracle_id -> cents`` (``None`` = no price) under a profile (default: the active one)."""
    return {oid: info.cents for oid, info in price_details(conn, cfg, oracle_ids, profile).items()}

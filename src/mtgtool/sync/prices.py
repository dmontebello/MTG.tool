"""Scryfall fallback quotes and the per-profile prices (docs/01 §7, docs/12 §4)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from mtgtool.config import Config, PurchaseProfile
from mtgtool.prices.profile import (
    SOURCE_BASIC,
    SOURCE_CARDMARKET,
    SOURCE_CARDTRADER,
    SOURCE_NONE,
    Listing,
    price_listings,
)

SCRYFALL = "scryfall"
CARDTRADER = "cardtrader"


@dataclass(frozen=True, slots=True)
class ProfileSummary:
    profile: str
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


def _listings_by_card(conn: sqlite3.Connection) -> dict[str, list[Listing]]:
    grouped: dict[str, list[Listing]] = defaultdict(list)
    for r in conn.execute(
        "SELECT l.oracle_id, l.product_id, l.price_cents, l.condition, l.language, l.foil, "
        "l.signed, l.altered, l.graded, l.ct_zero, l.seller_country, l.quantity, p.set_type "
        "FROM ct_listing l LEFT JOIN printing p ON p.scryfall_id = l.scryfall_id"
    ):
        grouped[r["oracle_id"]].append(
            Listing(
                product_id=r["product_id"],
                price_cents=r["price_cents"],
                condition=r["condition"],
                language=r["language"],
                foil=bool(r["foil"]),
                signed=bool(r["signed"]),
                altered=bool(r["altered"]),
                graded=bool(r["graded"]),
                ct_zero=bool(r["ct_zero"]),
                seller_country=r["seller_country"],
                quantity=r["quantity"],
                set_type=r["set_type"],
            )
        )
    return grouped


def _estimates(conn: sqlite3.Connection, cfg: Config, profile: PurchaseProfile) -> dict[str, int]:
    """Cardmarket-based estimate per card: cheapest quote among the printings the profile allows.

    Sources are tried in ``prices.source_priority`` order (Cardmarket, then Scryfall's own EUR).
    """
    excluded = tuple(profile.exclude_set_types)
    marks = ",".join("?" * len(excluded))
    sources = [s for s in cfg.prices.source_priority if s != CARDTRADER]
    best: dict[str, int] = {}
    for source in reversed(sources):  # higher priority overwrites
        for r in conn.execute(
            "SELECT q.oracle_id, MIN(q.price_cents) FROM price_quote q "
            "JOIN printing p ON p.scryfall_id = q.scryfall_id "
            f"WHERE q.source = ? AND COALESCE(p.set_type, '') NOT IN ({marks}) "
            "GROUP BY q.oracle_id",
            (source, *excluded),
        ):
            best[r[0]] = r[1]
    return best


def compute_profile_prices(
    conn: sqlite3.Connection, cfg: Config, profile: PurchaseProfile
) -> ProfileSummary:
    """Fill ``card_price_profile`` for one profile from the stored listings. Offline (docs/12 §4).

    Basic lands get the fixed ``prices.basic_land_cents``; every other card gets the CardTrader
    price of its valid listings, else (if the profile allows) the Cardmarket estimate, else none.
    """
    now = datetime.now(UTC).isoformat()
    listings = _listings_by_card(conn)
    wants_estimates = profile.source == "cardmarket" or profile.fallback == "cardmarket"
    estimates = _estimates(conn, cfg, profile) if wants_estimates else {}
    rows: list[tuple[str, str, int | None, str, int, int | None, str]] = []
    counts: dict[str, int] = defaultdict(int)
    unpriced = 0
    for oracle_id, is_basic in conn.execute("SELECT oracle_id, is_basic FROM card").fetchall():
        if is_basic:
            rows.append(
                (profile.name, oracle_id, cfg.prices.basic_land_cents, SOURCE_BASIC, 0, None, now)
            )
            counts[SOURCE_BASIC] += 1
            continue
        priced = price_listings(listings.get(oracle_id, ()), profile, estimates.get(oracle_id))
        rows.append(
            (
                profile.name,
                oracle_id,
                priced.price_cents,
                priced.source,
                priced.n_listings,
                priced.best_product_id,
                now,
            )
        )
        if priced.price_cents is None:
            unpriced += 1
        else:
            counts[priced.source] += 1
    with conn:
        conn.execute("DELETE FROM card_price_profile WHERE profile = ?", (profile.name,))
        conn.executemany(
            "INSERT INTO card_price_profile(profile, oracle_id, price_cents, source, n_listings, "
            "best_product_id, computed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return ProfileSummary(profile.name, len(rows) - unpriced, unpriced, dict(counts))


def compute_all_profiles(
    conn: sqlite3.Connection, cfg: Config, profiles: Sequence[PurchaseProfile], active: str
) -> list[ProfileSummary]:
    """Recompute every profile, drop the rows of deleted ones and snapshot the active prices."""
    summaries = [compute_profile_prices(conn, cfg, p) for p in profiles]
    names = [p.name for p in profiles]
    with conn:
        conn.execute(
            f"DELETE FROM card_price_profile WHERE profile NOT IN ({','.join('?' * len(names))})",
            names,
        )
    snapshot_history(conn, active)
    return summaries


def snapshot_history(conn: sqlite3.Connection, profile: str) -> None:
    """Today's price of every card under ``profile`` → ``price_history`` (for the price charts)."""
    today = datetime.now(UTC).date().isoformat()
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO price_history(oracle_id, day, price_cents) "
            "SELECT oracle_id, ?, price_cents FROM card_price_profile "
            "WHERE profile = ? AND price_cents IS NOT NULL",
            (today, profile),
        )


__all__ = [
    "SOURCE_CARDMARKET",
    "SOURCE_CARDTRADER",
    "SOURCE_NONE",
    "ProfileSummary",
    "compute_all_profiles",
    "compute_profile_prices",
    "refresh_scryfall_quotes",
    "snapshot_history",
]

"""CardTrader marketplace prices → ``price_quote(source='cardtrader')`` (docs/01 §5).

The API token comes from ``CARDTRADER_TOKEN`` (environment or ``secrets.env``) and is only ever
sent in the ``Authorization`` header: it is never logged, cached or put in an error message.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from mtgtool.config import Config
from mtgtool.sync.http import HttpClient

SOURCE = "cardtrader"
TOKEN_NAME = "CARDTRADER_TOKEN"
BASE_URL = "https://api.cardtrader.com/api/v2"
MAGIC_GAME_ID = 1
MIN_CANDIDATE_INCLUSION = 0.05  # docs/01 §5.4: optimizer candidates worth a price call
CONDITIONS = (
    "Mint",
    "Near Mint",
    "Slightly Played",
    "Moderately Played",
    "Played",
    "Heavily Played",
    "Poor",
)
CURRENCY = "EUR"
Progress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class CardTraderSummary:
    cards_wanted: int
    cards_without_expansion: int
    calls: int
    quotes: int
    skipped_currency: int
    stopped_at_limit: bool


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def allowed_conditions(minimum: str) -> frozenset[str]:
    """Conditions at least as good as ``minimum`` (``Slightly Played`` also accepts Near Mint)."""
    if minimum not in CONDITIONS:
        raise ValueError(f"unknown CardTrader condition {minimum!r}")
    return frozenset(CONDITIONS[: CONDITIONS.index(minimum) + 1])


def _product_cents(product: Mapping[str, Any]) -> tuple[int | None, str | None]:
    price = product.get("price")
    if isinstance(price, Mapping):
        cents, currency = price.get("cents"), price.get("currency")
    else:
        cents, currency = product.get("price_cents"), product.get("price_currency")
    return (None if cents is None else int(cents)), (None if currency is None else str(currency))


def best_price(
    products: Sequence[Mapping[str, Any]],
    minimum_condition: str,
    languages: Sequence[str],
    exclude_foil: bool,
) -> tuple[int | None, int]:
    """Lowest EUR price among products passing the filters; also counts other-currency skips."""
    conditions = allowed_conditions(minimum_condition)
    best: int | None = None
    skipped = 0
    for product in products:
        props = product.get("properties_hash") or {}
        condition = props.get("condition")
        if condition is not None and condition not in conditions:
            continue
        language = props.get("mtg_language")
        if language is not None and language not in languages:
            continue
        if exclude_foil and props.get("mtg_foil"):
            continue
        cents, currency = _product_cents(product)
        if cents is None or cents <= 0:
            continue
        if currency is not None and currency.upper() != CURRENCY:
            skipped += 1
            continue
        best = cents if best is None else min(best, cents)
    return best, skipped


def products_for(response: Any, blueprint_id: int) -> list[Mapping[str, Any]]:
    """Product list of a ``marketplace/products`` response (a dict keyed by blueprint id)."""
    if isinstance(response, Mapping):
        listing = response.get(str(blueprint_id), response.get(blueprint_id, []))
        return list(listing) if isinstance(listing, list) else []
    return list(response) if isinstance(response, list) else []


def wanted_cards(conn: sqlite3.Connection, limit: int) -> list[str]:
    """Cards worth pricing: saved decks first, then optimizer candidates by EDHREC inclusion."""
    ordered: dict[str, None] = {}
    for r in conn.execute(
        "SELECT DISTINCT v.oracle_id FROM deck_version_card v JOIN card c USING (oracle_id) "
        "WHERE c.is_basic = 0 AND v.version = (SELECT MAX(version) FROM deck_version "
        "WHERE deck_id = v.deck_id) ORDER BY v.oracle_id"
    ):
        ordered[r[0]] = None
    for r in conn.execute(
        "SELECT e.oracle_id, MAX(e.inclusion) AS inc FROM edhrec_card e JOIN card c USING "
        "(oracle_id) WHERE c.is_basic = 0 AND e.inclusion >= ? AND e.commander_slug IN "
        "(SELECT commander_slug FROM deck WHERE commander_slug IS NOT NULL) "
        "GROUP BY e.oracle_id ORDER BY inc DESC, e.oracle_id",
        (MIN_CANDIDATE_INCLUSION,),
    ):
        ordered.setdefault(r[0], None)
    return list(ordered)[:limit]


def choose_printing(
    conn: sqlite3.Connection, oracle_id: str, codes: Mapping[str, int]
) -> tuple[str, str] | None:
    """``(scryfall_id, set_code)`` of the cheapest printing sold on CardTrader (by set code)."""
    best: tuple[int, str, str] | None = None
    for r in conn.execute(
        "SELECT scryfall_id, set_code, price_eur_cents FROM printing WHERE oracle_id = ?",
        (oracle_id,),
    ):
        if r["set_code"].lower() not in codes:
            continue
        key = (
            r["price_eur_cents"] if r["price_eur_cents"] is not None else 10**9,
            r["scryfall_id"],
        )
        if best is None or key < (best[0], best[1]):
            best = (key[0], key[1], r["set_code"].lower())
    return (best[1], best[2]) if best else None


def sync_cardtrader(
    conn: sqlite3.Connection,
    http: HttpClient,
    cfg: Config,
    token: str,
    progress: Progress | None = None,
) -> CardTraderSummary:
    """Fetch marketplace minimums for the wanted cards (at most ``cardtrader_max_calls`` calls)."""
    say = progress or (lambda _msg: None)
    ttl = cfg.sync.ttl_hours["cardtrader"]
    headers = auth_headers(token)
    limit = cfg.prices.cardtrader_max_calls
    calls = 0

    def fetch(path: str, params: Mapping[str, Any] | None = None) -> Any:
        nonlocal calls
        calls += 1
        return http.get_json(f"{BASE_URL}{path}", params=params, ttl_h=ttl, headers=headers)

    expansions = fetch("/expansions")
    codes = {
        str(e["code"]).lower(): int(e["id"])
        for e in expansions
        if int(e.get("game_id", MAGIC_GAME_ID)) == MAGIC_GAME_ID
    }
    wanted = wanted_cards(conn, limit)
    chosen: dict[str, tuple[str, str]] = {}
    for oracle_id in wanted:
        printing = choose_printing(conn, oracle_id, codes)
        if printing is not None:
            chosen[oracle_id] = printing
    blueprints: dict[int, dict[str, int]] = {}  # expansion id -> scryfall_id -> blueprint id
    rows: list[tuple[str, str, str, int, str]] = []
    skipped_currency = 0
    stopped = False
    now = datetime.now(UTC).isoformat()
    cfg_ct = cfg.prices.cardtrader
    for oracle_id, (scryfall_id, set_code) in chosen.items():
        expansion = codes[set_code]
        if expansion not in blueprints:
            if calls >= limit:
                stopped = True
                break
            export = fetch("/blueprints/export", {"expansion_id": expansion})
            blueprints[expansion] = {
                str(b["scryfall_id"]): int(b["id"]) for b in export if b.get("scryfall_id")
            }
            say(f"cardtrader: expansion {set_code} ({len(blueprints[expansion])} blueprints)")
        blueprint = blueprints[expansion].get(scryfall_id)
        if blueprint is None:
            continue
        if calls >= limit:
            stopped = True
            break
        response = fetch("/marketplace/products", {"blueprint_id": blueprint})
        cents, skipped = best_price(
            products_for(response, blueprint),
            cfg_ct.condition_min,
            cfg_ct.languages,
            cfg_ct.exclude_foil,
        )
        skipped_currency += skipped
        if cents is not None:
            rows.append((SOURCE, scryfall_id, oracle_id, cents, now))
    with conn:
        conn.execute("DELETE FROM price_quote WHERE source = ?", (SOURCE,))
        conn.executemany(
            "INSERT OR REPLACE INTO price_quote(source, scryfall_id, oracle_id, price_cents, "
            "fetched_at) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
    return CardTraderSummary(
        cards_wanted=len(wanted),
        cards_without_expansion=len(wanted) - len(chosen),
        calls=calls,
        quotes=len(rows),
        skipped_currency=skipped_currency,
        stopped_at_limit=stopped,
    )

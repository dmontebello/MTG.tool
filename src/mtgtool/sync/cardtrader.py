"""CardTrader marketplace listings → ``ct_listing`` (docs/12 §3).

Raw listings are stored (only the currency is filtered) so the purchase profiles apply offline.
The API token comes from the credential store (or the ``CARDTRADER_TOKEN`` environment variable)
and is only ever sent in the ``Authorization`` header: it is never logged, cached or put in an
error message.
"""

from __future__ import annotations

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from mtgtool.config import Config
from mtgtool.sync.http import HttpClient, HttpError

SOURCE = "cardtrader"
TOKEN_NAME = "CARDTRADER_TOKEN"
BASE_URL = "https://api.cardtrader.com/api/v2"
MAGIC_GAME_ID = 1
CURRENCY = "EUR"
LISTING_COLUMNS = (
    "product_id, blueprint_id, scryfall_id, oracle_id, price_cents, currency, condition, "
    "language, foil, signed, altered, graded, ct_zero, seller_country, quantity, set_code, "
    "fetched_at"
)
Progress = Callable[[str], None]
log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CardTraderSummary:
    cards_wanted: int
    cards_without_expansion: int
    calls: int
    expansion_calls: int
    listings: int
    skipped_currency: int
    stopped_at_limit: bool


@dataclass(frozen=True, slots=True)
class Blueprint:
    """A CardTrader blueprint (one printing) of a card of interest."""

    blueprint_id: int
    scryfall_id: str
    oracle_id: str
    set_code: str


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _product_price(product: Mapping[str, Any]) -> tuple[int | None, str | None]:
    price = product.get("price")
    if isinstance(price, Mapping):
        cents, currency = price.get("cents"), price.get("currency")
    else:
        cents, currency = product.get("price_cents"), product.get("price_currency")
    return (None if cents is None else int(cents)), (None if currency is None else str(currency))


def listing_row(
    product: Mapping[str, Any], blueprint: Blueprint, fetched_at: str
) -> tuple[Any, ...] | None:
    """A ``ct_listing`` row, or ``None`` for a product that cannot be stored (price, currency)."""
    cents, currency = _product_price(product)
    if cents is None or cents <= 0 or "id" not in product:
        return None
    if currency is not None and currency.upper() != CURRENCY:
        return None
    props = product.get("properties_hash") or {}
    seller = product.get("user") or {}
    expansion = product.get("expansion") or {}
    return (
        int(product["id"]),
        blueprint.blueprint_id,
        blueprint.scryfall_id,
        blueprint.oracle_id,
        cents,
        CURRENCY,
        str(props.get("condition") or ""),
        str(props.get("mtg_language") or "en"),
        int(bool(props.get("mtg_foil"))),
        int(bool(props.get("signed"))),
        int(bool(props.get("altered"))),
        int(bool(product.get("graded") or props.get("graded"))),
        int(bool(seller.get("can_sell_via_hub"))),
        seller.get("country_code"),
        int(product.get("quantity") or 0),
        str(expansion.get("code") or blueprint.set_code),
        fetched_at,
    )


def products_for(response: Any, blueprint_id: int) -> list[Mapping[str, Any]]:
    """Product list of one blueprint in a ``marketplace/products`` response (dict by blueprint)."""
    if isinstance(response, Mapping):
        listing = response.get(str(blueprint_id), response.get(blueprint_id, []))
        return list(listing) if isinstance(listing, list) else []
    return list(response) if isinstance(response, list) else []


def wanted_cards(conn: sqlite3.Connection, cfg: Config) -> list[str]:
    """Cards worth pricing: saved decks (all versions, not archived), then optimizer candidates."""
    ordered: dict[str, None] = {}
    for r in conn.execute(
        "SELECT DISTINCT v.oracle_id FROM deck_version_card v JOIN deck d USING (deck_id) "
        "JOIN card c USING (oracle_id) WHERE d.archived = 0 AND c.is_basic = 0 "
        "ORDER BY v.oracle_id"
    ):
        ordered[r[0]] = None
    for r in conn.execute(
        "SELECT e.oracle_id, MAX(e.inclusion) AS inc FROM edhrec_card e JOIN card c USING "
        "(oracle_id) WHERE c.is_basic = 0 AND e.inclusion >= ? AND e.commander_slug IN "
        "(SELECT commander_slug FROM deck WHERE commander_slug IS NOT NULL AND archived = 0) "
        "GROUP BY e.oracle_id ORDER BY inc DESC, e.oracle_id",
        (cfg.ct.min_inclusion,),
    ):
        ordered.setdefault(r[0], None)
    return list(ordered)


def printings_by_expansion(
    conn: sqlite3.Connection, wanted: list[str], codes: Mapping[str, int]
) -> tuple[dict[int, dict[str, tuple[str, str]]], int]:
    """``expansion id -> scryfall_id -> (oracle_id, set_code)`` and the cards sold nowhere."""
    by_expansion: dict[int, dict[str, tuple[str, str]]] = defaultdict(dict)
    covered: set[str] = set()
    for start in range(0, len(wanted), 500):
        chunk = wanted[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for r in conn.execute(
            f"SELECT scryfall_id, oracle_id, set_code FROM printing WHERE oracle_id IN ({marks}) "
            "ORDER BY set_code, scryfall_id",
            chunk,
        ):
            code = r["set_code"].lower()
            if code in codes:
                by_expansion[codes[code]][r["scryfall_id"]] = (r["oracle_id"], code)
                covered.add(r["oracle_id"])
    return dict(by_expansion), len(wanted) - len(covered)


def sync_cardtrader(
    conn: sqlite3.Connection,
    http: HttpClient,
    cfg: Config,
    token: str,
    progress: Progress | None = None,
) -> CardTraderSummary:
    """Download the listings of the wanted cards (at most ``cardtrader_max_calls`` API calls).

    An expansion with at least ``ct.expansion_threshold`` blueprints of interest is fetched with
    one ``expansion_id`` call; otherwise one call per blueprint (docs/12 §3).
    """
    say = progress or (lambda _msg: None)
    ttl = cfg.sync.ttl_hours["cardtrader"]
    headers = auth_headers(token)
    limit = cfg.prices.cardtrader_max_calls
    calls = 0
    expansion_calls = 0

    def fetch(
        path: str, params: Mapping[str, Any] | None = None, timeout: float | None = None
    ) -> Any:
        nonlocal calls
        calls += 1
        return http.get_json(
            f"{BASE_URL}{path}", params=params, ttl_h=ttl, headers=headers, timeout_s=timeout
        )

    expansions = fetch("/expansions")
    codes = {
        str(e["code"]).lower(): int(e["id"])
        for e in expansions
        if int(e.get("game_id", MAGIC_GAME_ID)) == MAGIC_GAME_ID
    }
    wanted = wanted_cards(conn, cfg)
    interest, without_expansion = printings_by_expansion(conn, wanted, codes)
    now = datetime.now(UTC).isoformat()
    stored = 0
    skipped_currency = 0
    stopped = False
    # Busiest expansions first: if the call limit stops us, the least useful ones are lost.
    for expansion_id, printings in sorted(interest.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if calls >= limit:
            stopped = True
            break
        export = fetch("/blueprints/export", {"expansion_id": expansion_id})
        blueprints = [
            Blueprint(int(b["id"]), str(b["scryfall_id"]), printings[str(b["scryfall_id"])][0],
                      printings[str(b["scryfall_id"])][1])
            for b in export
            if b.get("scryfall_id") and str(b["scryfall_id"]) in printings
        ]  # fmt: skip
        if not blueprints:
            continue
        by_id = {b.blueprint_id: b for b in blueprints}
        per_expansion = len(blueprints) >= cfg.ct.expansion_threshold
        say(
            f"cardtrader: expansion {blueprints[0].set_code} ({len(blueprints)} blueprints, "
            + ("one call)" if per_expansion else "one call each)")
        )
        batches: list[dict[int, list[Mapping[str, Any]]]] = []
        try:
            if per_expansion:
                calls_before = calls
                response = fetch(
                    "/marketplace/products",
                    {"expansion_id": expansion_id},
                    cfg.ct.expansion_timeout_s,
                )
                expansion_calls += calls - calls_before
                batches.append({bid: products_for(response, bid) for bid in by_id})
            else:
                for bid in by_id:
                    if calls >= limit:
                        stopped = True
                        break
                    response = fetch("/marketplace/products", {"blueprint_id": bid})
                    batches.append({bid: products_for(response, bid)})
        except HttpError as exc:  # keep what we have: the next sync retries this expansion
            log.warning("cardtrader: expansion %s skipped: %s", expansion_id, exc)
            say(f"cardtrader: expansion {blueprints[0].set_code} skipped ({exc})")
            continue
        rows: list[tuple[Any, ...]] = []
        called: list[int] = []
        for batch in batches:
            for bid, products in batch.items():
                called.append(bid)
                for product in products:
                    row = listing_row(product, by_id[bid], now)
                    if row is None:
                        skipped_currency += 1
                    else:
                        rows.append(row)
        with conn:
            conn.executemany(
                "DELETE FROM ct_listing WHERE blueprint_id = ?", [(b,) for b in called]
            )
            conn.executemany(
                f"INSERT OR REPLACE INTO ct_listing({LISTING_COLUMNS}) "
                f"VALUES ({','.join('?' * 17)})",
                rows,
            )
        stored += len(rows)
        if stopped:
            break
    return CardTraderSummary(
        cards_wanted=len(wanted),
        cards_without_expansion=without_expansion,
        calls=calls,
        expansion_calls=expansion_calls,
        listings=stored,
        skipped_currency=skipped_currency,
        stopped_at_limit=stopped,
    )

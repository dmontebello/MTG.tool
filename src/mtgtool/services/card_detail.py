"""Card detail for a deck, including profile-filtered offers and optional Scryfall art."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import httpx

from mtgtool.config import data_dir
from mtgtool.db import repo_edhrec, repo_prices
from mtgtool.prices.profile import Listing, valid_listings
from mtgtool.services import cards, decks, prices, settings
from mtgtool.services.progress import CancelToken
from mtgtool.services.session import Session


@dataclass(frozen=True, slots=True)
class Detail:
    sheet: cards.CardSheet
    edhrec: tuple[float, float] | None
    combos: list[str]
    prices: dict[str, repo_prices.PriceInfo]
    listings: list[Listing]
    image: Path | None
    image_error: str


def detail(session: Session, deck: str, name: str, cancel: CancelToken) -> Detail:
    card = cards.find_card(session, name)
    oid = card.oracle_id
    cfg = session.cfg
    conn = session.conn
    prefs = settings.user_settings(cfg)
    offers = conn.execute(
        "SELECT product_id, l.price_cents, condition, language, foil, signed, altered, graded, "
        "ct_zero, seller_country, quantity, p.set_type FROM ct_listing l "
        "LEFT JOIN printing p USING(scryfall_id) WHERE l.oracle_id=?",
        (oid,),
    )
    active = prices.get_profile(session)
    listings = valid_listings((Listing(*r) for r in offers), active)[: cfg.gui.detail_listings]
    by_profile = {
        p.name: repo_prices.price_details(conn, cfg, [oid], p.name)[oid]
        for p in prefs.purchase_profile
    }
    combos = conn.execute(
        "SELECT GROUP_CONCAT(c.name, ' + ') FROM combo_card hit JOIN combo_card cc "
        "ON hit.variant_id=cc.variant_id JOIN card c ON c.oracle_id=cc.oracle_id "
        "WHERE hit.oracle_id=? GROUP BY hit.variant_id ORDER BY hit.variant_id",
        (oid,),
    )
    image = None
    message = ""
    if prefs.images.enabled:
        row = conn.execute(
            "SELECT scryfall_id,image_normal FROM printing WHERE oracle_id=? "
            "AND image_normal IS NOT NULL ORDER BY scryfall_id LIMIT 1",
            (oid,),
        ).fetchone()
        if row:
            image = data_dir(cfg) / "images" / f"{UUID(row[0])}_normal.jpg"
            if not image.exists():
                try:
                    url = httpx.URL(row[1])
                    if url.scheme != "https" or url.host != "cards.scryfall.io":
                        raise ValueError("URL immagine non Scryfall")
                    response = httpx.get(
                        url,
                        timeout=cfg.sync.timeout_s,
                        headers={"User-Agent": cfg.sync.user_agent, "Accept": "image/jpeg"},
                    )
                    response.raise_for_status()
                    cancel.check()
                    image.parent.mkdir(parents=True, exist_ok=True)
                    image.write_bytes(response.content)
                except (httpx.HTTPError, OSError, ValueError) as exc:
                    message, image = str(exc), None
                finally:
                    time.sleep(1 / cfg.sync.rate_limit["api.scryfall.com"])
    slug = decks.require_deck(session, deck)["commander_slug"]
    return Detail(
        cards.card_sheet(session, card),
        repo_edhrec.card_stats(conn, slug).get(oid),
        [r[0] for r in combos],
        by_profile,
        listings,
        image,
        message,
    )

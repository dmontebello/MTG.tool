"""Downloads and the tables derived from them (the only use case that uses the network)."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from typing import Any

from mtgtool.classify.pipeline import classify_all
from mtgtool.config import Config, cache_path, resolve_path
from mtgtool.db import repo_decks
from mtgtool.decks import versioning
from mtgtool.decks.data import load_entries
from mtgtool.services.errors import DeckNotFound, ServiceError, SyncFailed, UsageProblem
from mtgtool.services.progress import CancelToken, ProgressFn, message_sink, no_progress
from mtgtool.services.session import Session
from mtgtool.services.settings import read_secret, user_settings
from mtgtool.sync.cardmarket import sync_cardmarket
from mtgtool.sync.cardtrader import TOKEN_NAME as CARDTRADER_TOKEN
from mtgtool.sync.cardtrader import sync_cardtrader
from mtgtool.sync.edhrec import sync_edhrec, sync_themes
from mtgtool.sync.http import HttpClient, HttpError
from mtgtool.sync.prices import compute_all_profiles, refresh_scryfall_quotes
from mtgtool.sync.scryfall import load_game_changers, sync_cards
from mtgtool.sync.scryfall_tags import sync_tags
from mtgtool.sync.spellbook import deck_request_body, sync_deck_online, sync_spellbook


@dataclass(frozen=True, slots=True)
class SyncRequest:
    """Which steps to run. ``reparse`` re-reads the cached files and never uses the network."""

    cards: bool = False
    tags: bool = False
    edhrec: str | None = None
    edhrec_themes: tuple[str, ...] = ()  # with ``edhrec``: download only these theme pages
    combos: bool = False
    combos_deck: str | None = None
    prices: bool = False
    all: bool = False
    reparse: bool = False

    @property
    def nothing(self) -> bool:
        return not (
            self.cards
            or self.all
            or self.tags
            or self.edhrec is not None
            or self.combos
            or self.prices
            or self.combos_deck is not None
        )


def _edhrec_slugs(conn: sqlite3.Connection, target: str | None, *, all_decks: bool) -> list[str]:
    """Commander slugs to sync: an explicit slug / deck name, or every saved deck's commander."""
    slugs: list[str] = []
    if target:
        deck = repo_decks.get_deck(conn, target)
        slugs.append(deck["commander_slug"] if deck and deck["commander_slug"] else target)
    if all_decks:
        slugs.extend(
            d["commander_slug"] for d in repo_decks.list_decks(conn) if d["commander_slug"]
        )
    return list(dict.fromkeys(slugs))


def _sync_prices(
    conn: sqlite3.Connection, http: HttpClient, cfg: Config, progress: ProgressFn
) -> dict[str, Any]:
    """Cardmarket + Scryfall quotes, CardTrader listings with a token, then per-profile prices."""
    say = message_sink(progress, "prices")
    rows: dict[str, Any] = {}
    try:
        cm = sync_cardmarket(conn, http, cfg, say)
        rows["cardmarket"] = f"{cm.quotes} printings quoted ({cm.products} products in the guide)"
    except HttpError as exc:  # docs/01 §6: fall back on Scryfall prices
        progress("warn", 0, 0, f"Cardmarket price guide unavailable ({exc}); using Scryfall.")
    rows["scryfall"] = f"{refresh_scryfall_quotes(conn)} printings quoted"
    try:
        token = read_secret(CARDTRADER_TOKEN)
    except ServiceError as exc:  # credential store unavailable: sync everything else
        progress("warn", 0, 0, f"CardTrader skipped: {exc}")
        token = None
    if token:
        ct = sync_cardtrader(conn, http, cfg, token, say)
        rows["cardtrader"] = (
            f"{ct.listings} listings from {ct.calls} calls ({ct.expansion_calls} per expansion, "
            f"{ct.cards_wanted} cards wanted, "
            f"{ct.cards_without_expansion} not sold on CardTrader"
            + (", stopped at the call limit" if ct.stopped_at_limit else "")
            + (f", {ct.skipped_currency} offers skipped: not EUR" if ct.skipped_currency else "")
            + ")"
        )
    else:
        progress(
            "warn",
            0,
            0,
            "CardTrader skipped: no CARDTRADER_TOKEN (set it with `mtgtool config set-token`).",
        )
    settings = user_settings(cfg)
    for summary in compute_all_profiles(
        conn, cfg, settings.purchase_profile, settings.active_purchase_profile
    ):
        sources = ", ".join(f"{k} {v}" for k, v in sorted(summary.by_source.items()))
        rows[f"prices[{summary.profile}]"] = (
            f"{summary.priced} priced ({sources}), {summary.unpriced} without price"
        )
    return rows


def run_sync(
    session: Session,
    request: SyncRequest,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> dict[str, Any]:
    """Run the requested steps; returns the summary rows (label → value) incl. ``seconds``.

    Warnings go to ``progress`` with stage ``warn``. A failed download raises ``SyncFailed``.
    """
    conn, cfg = session.conn, session.cfg
    if request.nothing:
        raise UsageProblem(
            "Nothing to do: pass --cards, --tags, --edhrec SLUG, --combos, --prices or --all."
        )
    do_cards = request.cards or request.all
    do_tags = request.tags or request.all
    do_combos = request.combos or request.all
    do_prices = request.prices or request.all
    http = HttpClient(cfg.sync, cache_path(cfg), offline=request.reparse)
    started = time.monotonic()
    rows: dict[str, Any] = {}

    def check() -> None:
        if cancel is not None:
            cancel.check()

    say = message_sink(progress, "sync")
    try:
        if do_cards:
            check()
            gc = load_game_changers(resolve_path(cfg.paths.game_changers))
            summary = sync_cards(conn, http, cfg, gc, say)
            rows.update(
                card=summary.cards,
                printing=summary.printings,
                skipped_printings=summary.skipped_printings,
            )
        if do_tags:
            check()
            ts = sync_tags(conn, http, cfg, say)
            rows["otags"] = f"{ts.rows} card-tag rows from {len(ts.per_tag)} tags"
            if ts.missing:
                progress("warn", 0, 0, f"otags not in the bulk file: {', '.join(ts.missing)}")
        if do_cards or do_tags:  # classification uses the otags, so it runs after both
            check()
            total = conn.execute("SELECT COUNT(*) FROM card").fetchone()[0]

            def checkpoint(done: int) -> None:
                check()
                progress("classify",done,total,"Classificazione carte")

            rows["classified"] = classify_all(conn, cfg,checkpoint if cancel else None)
        for slug in _edhrec_slugs(conn, request.edhrec, all_decks=request.all):
            check()
            if request.edhrec_themes:  # only the chosen theme pages (S07)
                written = sync_themes(conn, http, cfg, slug, request.edhrec_themes, say)
                rows[f"edhrec:{slug}"] = f"{len(request.edhrec_themes)} themes ({written} rows)"
                continue
            es = sync_edhrec(conn, http, cfg, slug, say)
            rows[f"edhrec:{slug}"] = (
                f"{es.cards} cards, {len(es.themes)} themes ({es.theme_cards} rows), "
                f"{es.unresolved} unresolved, {es.salt_cards} salt"
            )
        if request.combos_deck is not None:
            check()
            deck = repo_decks.get_deck(conn, request.combos_deck)
            if deck is None:
                raise DeckNotFound(
                    request.combos_deck, [r["name"] for r in repo_decks.list_decks(conn)]
                )
            loaded = versioning.load_version(conn, deck["deck_id"])
            by_id = {e.card.oracle_id: e.card for e in load_entries(conn, loaded.meta.cards)}
            body = deck_request_body(
                [by_id[c.oracle_id] for c in loaded.meta.cards if c.board == "commander"],
                [(by_id[c.oracle_id], c) for c in loaded.meta.cards if c.board == "main"],
            )
            reply = sync_deck_online(conn, http, cfg, versioning.list_hash(loaded.meta.cards), body)
            rows["spellbook online"] = f"bracket tag {reply['estimate_bracket'].get('bracketTag')}"
        if do_prices:
            check()
            rows.update(_sync_prices(conn, http, cfg, progress))
        if do_combos:
            check()
            sb = sync_spellbook(conn, http, cfg, say)
            rows["combos"] = (
                f"{sb.combos} of {sb.variants_seen} variants "
                f"(skipped: {sb.skipped_unknown_cards} unknown cards, "
                f"{sb.skipped_not_legal} not legal, {sb.skipped_status} status)"
            )
    except HttpError as exc:
        raise SyncFailed(str(exc)) from exc
    finally:
        http.close()
    rows["seconds"] = round(time.monotonic() - started, 1)
    return rows

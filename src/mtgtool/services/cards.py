"""Card lookup, card sheet, classification and full-text search."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from time import perf_counter

from mtgtool.classify.pipeline import (
    classification_is_stale,
    classify_all,
    classify_one,
)
from mtgtool.db import repo_cards
from mtgtool.domain.models import Card
from mtgtool.services.errors import CardNotFound
from mtgtool.services.progress import CancelToken, ProgressFn, no_progress
from mtgtool.services.session import Session


@dataclass(frozen=True, slots=True)
class CardSheet:
    card: Card
    roles: list[sqlite3.Row]
    features: list[sqlite3.Row]
    mechanics: list[sqlite3.Row]
    price_cents: int | None  # cheapest printing (Scryfall)


@dataclass(frozen=True, slots=True)
class SearchHit:
    oracle_id: str
    name: str
    mana_cost: str
    type_line: str
    snippet: str


def find_card(session: Session, name: str) -> Card:
    """The card named ``name`` (case/accent-insensitive); :class:`CardNotFound` with hints."""
    card = repo_cards.find_card(session.conn, name)
    if card is None:
        raise CardNotFound(name, repo_cards.suggest_names(session.conn, name))
    return card


def cards_by_name(session: Session, names: Iterable[str]) -> dict[str, Card]:
    """The cards named in ``names`` (unknown names are left out): for the card tooltips."""
    found = {}
    for name in dict.fromkeys(names):
        card = repo_cards.find_card(session.conn, name)
        if card is not None:
            found[name] = card
    return found


def card_sheet(session: Session, card: Card) -> CardSheet:
    conn = session.conn
    return CardSheet(
        card,
        repo_cards.card_roles(conn, card.oracle_id),
        repo_cards.card_features(conn, card.oracle_id),
        repo_cards.card_mechanics(conn, card.oracle_id),
        repo_cards.cheapest_printing_cents(conn, card.oracle_id),
    )


def classify_cards(session: Session) -> int:
    """Recompute roles, features and mechanics of every card; returns how many."""
    return classify_all(session.conn, session.cfg)


def classify_card(session: Session, card: Card) -> None:
    classify_one(session.conn, session.cfg, card)


def search_cards(session: Session, text: str, limit: int = 20) -> list[SearchHit]:
    """Full-text search over name, type line and rules text (prefix match, all words)."""
    return [
        SearchHit(r["oracle_id"], r["name"], r["mana_cost"], r["type_line"], r["snippet"])
        for r in repo_cards.search_cards(session.conn, text, limit)
    ]


def refresh_classification(
    session: Session, progress: ProgressFn = no_progress, cancel: CancelToken | None = None
) -> bool:
    """Re-derive roles/features/mechanics if the rules or the app version changed (docs/03).

    Runs once after an update (~20 s on the full card pool). Returns True if it ran.
    """
    if not classification_is_stale(session.conn, session.cfg):
        return False
    total = session.conn.execute("SELECT COUNT(*) FROM card").fetchone()[0]
    progress("classify", 0, total, "Regole cambiate: aggiorno la classificazione delle carte…")
    started = perf_counter()

    def checkpoint(done: int) -> None:
        if cancel:
            cancel.check()
        progress("classify", done, total, "Classificazione carte")

    count = classify_all(session.conn, session.cfg, checkpoint)
    seconds = perf_counter() - started
    progress(
        "classify", total, total, f"Classificazione completata: {count} carte in {seconds:.0f} s"
    )
    return True

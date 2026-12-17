"""Deck report and marginal values."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from mtgtool.db import repo_cards
from mtgtool.decks.data import load_entries
from mtgtool.decks.pipeline import (
    Analysis,
    analyze,
    ensure_stats,
    save_stats,
    stats_payload,
    to_stats,
)
from mtgtool.domain.models import DeckCard, DeckEntry
from mtgtool.metrics.marginal import Marginal, efficiency_invariant, marginal_values
from mtgtool.services.decks import DeckVersion, load_deck
from mtgtool.services.progress import ProgressFn, no_progress
from mtgtool.services.session import Session
from mtgtool.services.settings import purchase_profile_label

# Basic land names by colour: the marginal analysis can swap a card for a basic (docs/04 §13).
BASIC_LANDS = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}


@dataclass(frozen=True, slots=True)
class DeckReport:
    """Everything ``deck stats`` shows: the analysis, its serialisable stats and the parent's."""

    deck: DeckVersion
    analysis: Analysis
    payload: dict[str, Any]  # JSON-ready Stats + SimStats
    previous: dict[str, object] | None  # stats of the parent version (None for the first)
    parent_version: int | None
    profile_label: str

    @property
    def banned(self) -> tuple[str, ...]:
        """Names of the cards of the version that are banned in Commander."""
        return tuple(e.card.name for e in self.deck.entries if e.card.banned)


@dataclass(frozen=True, slots=True)
class MarginalReport:
    deck: DeckVersion
    values: list[Marginal]
    seconds: float
    violations: list[str]
    checked: int
    entries: list[DeckEntry]


def deck_report(
    session: Session, name: str, version: int | None, *, simulate: bool = True
) -> DeckReport:
    """Full analysis of a version; stores its stats and loads the parent's for the deltas."""
    deck = load_deck(session, name, version)
    analysis = analyze(
        session.conn, session.cfg, deck.deck, deck.loaded, deck.entries, simulate_games=simulate
    )
    stats = to_stats(analysis.report, analysis.entries)
    save_stats(session.conn, deck.deck["deck_id"], deck.version, stats, analysis.report.sim)
    payload = stats_payload(stats, analysis.report.sim)
    parent = deck.parent_version
    previous = (
        ensure_stats(session.conn, session.cfg, deck.deck, parent, simulated=simulate)
        if parent
        else None
    )
    return DeckReport(
        deck, analysis, dict(payload), previous, parent, purchase_profile_label(session.cfg)
    )


def spend_by_role(report: DeckReport) -> list[tuple[str, int]]:
    """Sum known prices in cents by each deck card's strongest role."""
    totals: dict[str, int] = {}
    for entry in report.analysis.entries:
        if entry.board == "maybe":
            continue
        cents = report.analysis.price_info[entry.card.oracle_id].cents
        if cents is None:
            continue
        role = min(entry.roles, key=lambda code: (-entry.roles[code], code), default="")
        totals[role] = totals.get(role, 0) + cents * entry.qty
    return sorted(totals.items(), key=lambda row: (-row[1], row[0]))


def stats_json(report: DeckReport) -> dict[str, Any]:
    """The payload of ``deck stats --json``."""
    return {
        "deck": report.deck.name,
        "version": report.deck.version,
        "stats": json.loads(json.dumps(report.payload, default=str)),
    }


def load_basics(session: Session) -> dict[str, DeckEntry]:
    """Basic lands as candidate replacements, keyed by colour."""
    entries: dict[str, DeckEntry] = {}
    for color, card_name in BASIC_LANDS.items():
        card = repo_cards.find_card(session.conn, card_name)
        if card is not None:
            entries[color] = load_entries(session.conn, [DeckCard(card.oracle_id, 1, "main")])[0]
    return entries


def marginal_report(
    session: Session, name: str, version: int | None, *, progress: ProgressFn = no_progress
) -> MarginalReport:
    """Marginal value of each card: the least useful first (docs/04 §13)."""
    deck = load_deck(session, name, version)
    result = analyze(session.conn, session.cfg, deck.deck, deck.loaded, deck.entries)
    started = time.perf_counter()
    values = marginal_values(
        result.entries,
        result.report,
        result.prices,
        session.cfg,
        complete=result.context.complete,
        near=result.context.near,
        edhrec=result.context.edhrec,
        rules=result.context.rules,
        piece_prices=result.context.piece_prices,
        basics=load_basics(session),
        progress=progress,
    )
    seconds = time.perf_counter() - started
    violations, checked = efficiency_invariant(result.entries, result.report, values)
    return MarginalReport(deck, values, seconds, list(violations), checked, result.entries)


__all__ = [
    "DeckReport",
    "MarginalReport",
    "deck_report",
    "marginal_report",
    "spend_by_role",
    "stats_json",
]

"""EDHREC data of a deck's commander for the interface and the CLI (S07). Offline."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.classify.theme import ThemeResult
from mtgtool.db import repo_decks, repo_edhrec, repo_prices
from mtgtool.decks.analysis import theme_for_deck
from mtgtool.metrics.common import commander_identity
from mtgtool.services import decks
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


@dataclass(frozen=True, slots=True)
class EdhrecRow:
    """One card EDHREC lists for the commander (the list where it is most included)."""

    oracle_id: str
    name: str
    list_tag: str  # EDHREC section: topcards, highsynergycards, creatures…
    inclusion: float  # 0..1
    synergy: float
    num_decks: int
    potential_decks: int
    price_cents: int | None  # active purchase profile
    roles: tuple[str, ...]  # the two strongest role codes
    in_deck: bool


@dataclass(frozen=True, slots=True)
class EdhrecView:
    """What the EDHREC page shows: whether the commander has data, and its cards."""

    slug: str | None
    has_data: bool
    rows: tuple[EdhrecRow, ...]


@dataclass(frozen=True, slots=True)
class ThemeInfo:
    """A theme of the commander: its name, EDHREC decks and whether its cards are downloaded."""

    name: str
    slug: str
    decks: int
    downloaded: bool
    chosen: int | None  # position among the themes chosen by the user, None if not chosen


def commander_cards(session: Session, deck_name: str, version: int) -> EdhrecView:
    """A row per card of ``edhrec_card`` of the commander: best inclusion, in colours and legal."""
    deck = decks.require_deck(session, deck_name)
    slug = deck["commander_slug"]
    conn = session.conn
    if repo_edhrec.get_commander(conn, slug) is None:
        return EdhrecView(slug, False, ())
    loaded = decks.load_deck(session, deck_name, version)
    colors = commander_identity(loaded.entries)
    present = {e.card.oracle_id for e in loaded.entries}
    profile = repo_prices.active_profile_name(conn, session.cfg)
    repo_prices.ensure_profile_prices(conn, session.cfg, profile)
    roles: dict[str, list[tuple[float, str]]] = {}
    for r in conn.execute("SELECT oracle_id, role, intensity FROM card_role"):
        roles.setdefault(r[0], []).append((r[2], r[1]))
    found = conn.execute(
        "SELECT e.oracle_id, e.list_tag, e.inclusion, e.synergy, e.num_decks, e.potential_decks, "
        "c.name, c.color_identity, c.legal_commander, p.price_cents "
        "FROM edhrec_card e JOIN card c ON c.oracle_id = e.oracle_id "
        "LEFT JOIN card_price_profile p ON p.oracle_id = e.oracle_id AND p.profile = ? "
        "WHERE e.commander_slug = ? ORDER BY e.oracle_id, e.inclusion DESC, e.list_tag",
        (profile, slug),
    ).fetchall()
    best: dict[str, EdhrecRow] = {}
    for r in found:  # the first row of a card is its highest inclusion
        if r["oracle_id"] in best or not r["legal_commander"]:
            continue
        if any(color not in colors for color in json.loads(r["color_identity"])):
            continue
        top = sorted(roles.get(r["oracle_id"], ()), key=lambda x: (-x[0], x[1]))[:2]
        best[r["oracle_id"]] = EdhrecRow(
            r["oracle_id"],
            r["name"],
            r["list_tag"],
            r["inclusion"],
            r["synergy"],
            r["num_decks"],
            r["potential_decks"],
            r["price_cents"],
            tuple(name for _, name in top),
            r["oracle_id"] in present,
        )
    rows = sorted(best.values(), key=lambda x: (-x.inclusion, x.name))
    return EdhrecView(slug, True, tuple(rows))


def commander_themes(session: Session, deck_name: str) -> list[ThemeInfo]:
    """Every theme of the commander, most popular first, with the user's choice marked."""
    deck = decks.require_deck(session, deck_name)
    slug = deck["commander_slug"]
    commander = repo_edhrec.get_commander(session.conn, slug)
    if commander is None:
        return []
    chosen = repo_decks.chosen_themes(session.conn, deck["deck_id"])
    done = repo_edhrec.downloaded_themes(session.conn, slug)
    ranked = sorted(commander.tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [
        ThemeInfo(
            name,
            commander.tag_slugs.get(name, ""),
            count,
            name in done,
            chosen.index(name) if name in chosen else None,
        )
        for name, count in ranked
    ]


def automatic_theme(session: Session, deck_name: str, version: int | None = None) -> ThemeResult:
    """The theme the tool finds by itself, ignoring the user's choice (for the Temi dialog)."""
    current = decks.load_deck(session, deck_name, version)
    return theme_for_deck(session.conn, session.cfg, current.deck, current.entries, chosen=())


def set_themes(session: Session, deck_name: str, themes: Sequence[str]) -> None:
    """Store the user's themes for the deck in order (``[]`` = automatic). Nothing else changes."""
    deck = decks.require_deck(session, deck_name)
    known = {t.name for t in commander_themes(session, deck_name)}
    unknown = [t for t in themes if known and t not in known]
    if unknown:
        raise ServiceError(f"not a theme of this commander: {', '.join(unknown)}")
    repo_decks.set_chosen_themes(session.conn, deck["deck_id"], themes)


@dataclass(frozen=True, slots=True)
class ThemesView:
    """What the dialog «Temi del mazzo» needs."""

    themes: list[ThemeInfo]
    automatic: ThemeResult
    slug: str | None


def themes_view(session: Session, deck_name: str, version: int | None = None) -> ThemesView:
    deck = decks.require_deck(session, deck_name)
    return ThemesView(
        commander_themes(session, deck_name),
        automatic_theme(session, deck_name, version),
        deck["commander_slug"],
    )


def top_missing(view: EdhrecView, n: int) -> list[EdhrecRow]:
    """The ``n`` most played cards (by inclusion) that are not in the deck."""
    return [r for r in view.rows if not r.in_deck][:n]

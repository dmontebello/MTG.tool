"""Deck use cases: import/save, list, show, export, compare, history, theme, edit."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from mtgtool.classify.theme import ThemeResult
from mtgtool.config import Config
from mtgtool.db import repo_cards, repo_decks, repo_prices
from mtgtool.decks import io_text, versioning
from mtgtool.decks.analysis import theme_for_deck
from mtgtool.decks.data import load_entries
from mtgtool.decks.diff import DeckDiff, diff_versions
from mtgtool.decks.edit import apply_edit
from mtgtool.decks.pipeline import (
    Analysis,
    analyze_cards,
    ensure_stats,
    stats_payload,
    to_stats,
)
from mtgtool.domain.models import Card, DeckCard, DeckEntry, Role
from mtgtool.domain.slugs import commander_slug
from mtgtool.metrics.report import (
    BaseStats,
    MetricDelta,
    compute_base_stats,
    metric_deltas,
    sim_deltas,
)
from mtgtool.services.cards import find_card
from mtgtool.services.errors import DeckNotFound, ServiceError
from mtgtool.services.session import Session

# Display order for the role grouping of `deck show` (first role with intensity wins ties).
GROUP_ORDER = [str(r) for r in Role]
Note = Callable[[str], None]


def _ignore(_message: str) -> None:
    return None


@dataclass(frozen=True, slots=True)
class DeckVersion:
    """A deck, one of its versions and the version's cards joined with their classification."""

    deck: sqlite3.Row
    loaded: versioning.LoadedVersion
    entries: list[DeckEntry]

    @property
    def name(self) -> str:
        return str(self.deck["name"])

    @property
    def version(self) -> int:
        return self.loaded.meta.version

    @property
    def note(self) -> str:
        return self.loaded.meta.note

    @property
    def parent_version(self) -> int | None:
        return self.loaded.meta.parent_version


@dataclass(frozen=True, slots=True)
class DeckSummary:
    name: str
    version: int
    cards: int
    power: float | None
    price_cents: int


@dataclass(frozen=True, slots=True)
class VersionSummary:
    version: int
    created_at: str
    note: str
    power: float | None
    price_cents: int


@dataclass(frozen=True, slots=True)
class ImportOutcome:
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    ok: bool
    deck_id: int | None = None
    version: int | None = None
    total_cards: int = 0
    failure: str | None = None  # versioning error after a valid parse


@dataclass(frozen=True, slots=True)
class Comparison:
    """Two card lists compared: card diff, cached stats of both sides and metric deltas."""

    diff: DeckDiff
    names: dict[str, str]
    old_stats: dict[str, Any]
    new_stats: dict[str, Any]
    deltas: list[MetricDelta]


@dataclass(frozen=True, slots=True)
class EditPlan:
    """Outcome of :func:`prepare_edit`: problems, validation messages and the comparison."""

    base: DeckVersion
    problems: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    blocked: bool = False
    new_cards: tuple[DeckCard, ...] = ()
    comparison: Comparison | None = None
    sim_seconds: float | None = None


# ----------------------------------------------------------------------- lookup
def require_deck(session: Session, name: str) -> sqlite3.Row:
    deck = repo_decks.get_deck(session.conn, name)
    if deck is None:
        raise DeckNotFound(name, [r["name"] for r in repo_decks.list_decks(session.conn)])
    return deck


def load_deck(session: Session, name: str, version: int | None = None) -> DeckVersion:
    deck = require_deck(session, name)
    try:
        loaded = versioning.load_version(session.conn, deck["deck_id"], version)
    except versioning.VersioningError as exc:
        raise ServiceError(str(exc)) from exc
    return DeckVersion(deck, loaded, load_entries(session.conn, loaded.meta.cards))


def power_of(
    session: Session, deck: sqlite3.Row, version: int | None, note: Note = _ignore
) -> float | None:
    """Power level of a version (cached in ``deck_version_stats``); ``None`` if not computable."""
    try:
        return float(ensure_stats(session.conn, session.cfg, deck, version)["power"])  # type: ignore[arg-type]
    except Exception as exc:  # incomplete decks (--allow-invalid) may not be analysable
        note(f"power of {deck['name']} v{version}: {exc}")
        return None


def base_stats(session: Session, entries: Sequence[DeckEntry]) -> BaseStats:
    prices = repo_prices.reference_prices(
        session.conn, session.cfg, [e.card.oracle_id for e in entries]
    )
    return compute_base_stats(list(entries), prices, session.cfg)


def _total(session: Session, cards: Sequence[DeckCard]) -> int:
    prices = repo_prices.reference_prices(session.conn, session.cfg, [c.oracle_id for c in cards])
    return sum(c.qty * (prices.get(c.oracle_id) or 0) for c in cards if c.board != "maybe")


# ------------------------------------------------------------------ import/save
def deck_size_error(cfg: Config, cards: Sequence[DeckCard]) -> str | None:
    """A saved version must have exactly n_cards + 1 cards (commander included), maybe excluded."""
    expected = cfg.metrics.n_cards + 1
    total = sum(c.qty for c in cards if c.board != "maybe")
    if total == expected:
        return None
    return (
        f"a deck version must have exactly {expected} cards (commander included): "
        f"this list has {total}"
    )


def import_deck(
    session: Session,
    name: str,
    text: str,
    note: str,
    *,
    allow_invalid: bool,
    on_note: Note,
    commanders: Sequence[str] = (),
    check_size: bool = True,
) -> ImportOutcome:
    """Parse a Moxfield-style list and create the deck (version 1)."""
    result = io_text.import_text(
        session.conn, text, session.cfg, allow_invalid=allow_invalid, commanders=commanders
    )
    errors = (*result.errors, *result.unresolved)
    if not result.ok:
        return ImportOutcome(errors, tuple(result.warnings), False)
    size_error = deck_size_error(session.cfg, result.cards) if check_size else None
    if size_error:
        return ImportOutcome((*errors, size_error), tuple(result.warnings), False)
    try:
        deck_id, version = versioning.create_deck(
            session.conn, name, result.cards, note, commander_slug(result.commander_names) or None
        )
    except versioning.VersioningError as exc:
        return ImportOutcome(errors, tuple(result.warnings), True, failure=str(exc))
    store_stats(session, name, version, on_note)
    total = sum(c.qty for c in result.cards if c.board != "maybe")
    return ImportOutcome(errors, tuple(result.warnings), True, deck_id, version, total)


def save_version(
    session: Session,
    name: str,
    text: str,
    note: str,
    *,
    allow_invalid: bool,
    on_note: Note,
    commanders: Sequence[str] = (),
) -> ImportOutcome:
    """Parse a complete list and save it as a new version of an existing deck."""
    deck = require_deck(session, name)
    result = io_text.import_text(
        session.conn, text, session.cfg, allow_invalid=allow_invalid, commanders=commanders
    )
    errors = (*result.errors, *result.unresolved)
    if not result.ok:
        return ImportOutcome(errors, tuple(result.warnings), False)
    size_error = deck_size_error(session.cfg, result.cards)
    if size_error:
        return ImportOutcome((*errors, size_error), tuple(result.warnings), False)
    try:
        version = versioning.new_version(session.conn, deck["deck_id"], result.cards, note)
    except versioning.VersioningError as exc:
        return ImportOutcome(errors, tuple(result.warnings), True, failure=str(exc))
    store_stats(session, name, version, on_note)
    total = sum(c.qty for c in result.cards if c.board != "maybe")
    return ImportOutcome(errors, tuple(result.warnings), True, deck["deck_id"], version, total)


def store_stats(session: Session, name: str, version: int, note: Note = _ignore) -> None:
    """Compute and cache the stats of a freshly saved version (docs/07 §4)."""
    deck = repo_decks.get_deck(session.conn, name)
    if deck is not None:
        power_of(session, deck, version, note)


# ------------------------------------------------------------------- list/history
def list_decks(session: Session, note: Note = _ignore) -> list[DeckSummary]:
    rows: list[DeckSummary] = []
    for deck in repo_decks.list_decks(session.conn):
        version = repo_decks.latest_version(session.conn, deck["deck_id"])
        loaded = versioning.load_version(session.conn, deck["deck_id"], version)
        rows.append(
            DeckSummary(
                deck["name"],
                version or 0,
                sum(c.qty for c in loaded.meta.cards if c.board != "maybe"),
                power_of(session, deck, version, note),
                _total(session, loaded.meta.cards),
            )
        )
    return rows


def history(session: Session, name: str, note: Note = _ignore) -> list[VersionSummary]:
    deck = require_deck(session, name)
    rows: list[VersionSummary] = []
    for v in repo_decks.list_versions(session.conn, deck["deck_id"]):
        loaded = versioning.load_version(session.conn, deck["deck_id"], v["version"])
        rows.append(
            VersionSummary(
                v["version"],
                v["created_at"][:16],
                v["note"],
                power_of(session, deck, v["version"], note),
                _total(session, loaded.meta.cards),
            )
        )
    return rows


# ------------------------------------------------------------------- show/export
def _primary_role(e: DeckEntry) -> str:
    if not e.roles:
        return "OTHER"
    return max(e.roles, key=lambda r: (e.roles[r], -GROUP_ORDER.index(r)))


def grouped(entries: Sequence[DeckEntry]) -> dict[str, list[DeckEntry]]:
    """Cards grouped for ``deck show``: commander, primary role, other, maybe (display order)."""
    groups: dict[str, list[DeckEntry]] = {}
    for e in entries:
        key = (
            "COMMANDER"
            if e.board == "commander"
            else "MAYBE"
            if e.board == "maybe"
            else _primary_role(e)
        )
        groups.setdefault(key, []).append(e)
    order = ["COMMANDER", *GROUP_ORDER, "OTHER", "MAYBE"]
    return {k: groups[k] for k in order if k in groups}


def export_text(
    session: Session, name: str, version: int | None, *, sections: bool, include_maybe: bool
) -> str:
    """The list as Moxfield text."""
    deck = load_deck(session, name, version)
    by_id = {e.card.oracle_id: e.card for e in deck.entries}
    return io_text.export_text(
        [(by_id[c.oracle_id], c) for c in deck.loaded.meta.cards],
        sections=sections,
        include_maybe=include_maybe,
    )


# ---------------------------------------------------------------------- compare
def _stats_json(analysis: Analysis) -> dict[str, Any]:
    payload = stats_payload(to_stats(analysis.report, analysis.entries), analysis.report.sim)
    return dict(json.loads(json.dumps(payload, default=str)))


def compare_versions(session: Session, name: str, v1: int, v2: int) -> Comparison:
    """Card diff plus the cached stats and metric deltas between two versions."""
    old = load_deck(session, name, v1)
    new = load_deck(session, name, v2)
    deck = require_deck(session, name)
    return Comparison(
        diff_versions(old.loaded.meta.cards, new.loaded.meta.cards),
        {e.card.oracle_id: e.card.name for e in (*old.entries, *new.entries)},
        dict(ensure_stats(session.conn, session.cfg, deck, v1)),
        dict(ensure_stats(session.conn, session.cfg, deck, v2)),
        metric_deltas(
            base_stats(session, old.entries), base_stats(session, new.entries), session.cfg
        ),
    )


def comparison_payload(
    diff: DeckDiff,
    old_stats: dict[str, Any],
    new_stats: dict[str, Any],
    deltas: Sequence[MetricDelta],
    cfg: Config,
) -> dict[str, Any]:
    """JSON-ready comparison of two versions (``diff``, ``edit --preview``, ``optimize``)."""
    return {
        "diff": asdict(diff),
        "power": [old_stats["power"], new_stats["power"]],
        "pillars": [old_stats["pillars"], new_stats["pillars"]],
        "sim": [asdict(d) for d in sim_deltas(old_stats.get("sim"), new_stats.get("sim"), cfg)],
        "metrics": [asdict(d) for d in deltas],
    }


# ------------------------------------------------------------------------ theme
def theme(
    session: Session,
    name: str,
    version: int | None,
    *,
    set_: Sequence[str] = (),
    clear: bool = False,
) -> tuple[DeckVersion, ThemeResult]:
    """The deck theme; with ``set_``/``clear`` the chosen themes are replaced first (S07)."""
    current = load_deck(session, name, version)
    deck = current.deck
    if set_ or clear:
        repo_decks.set_chosen_themes(session.conn, deck["deck_id"], () if clear else set_)
        deck = require_deck(session, name)
        current = DeckVersion(deck, current.loaded, current.entries)
    return current, theme_for_deck(session.conn, session.cfg, deck, current.entries)


# ------------------------------------------------------------------------- edit
def _card(session: Session, name: str) -> Card:
    return find_card(session, name)


def prepare_edit(
    session: Session,
    name: str,
    add: Sequence[str],
    remove: Sequence[str],
    from_version: int | None,
    *,
    preview: bool,
    allow_invalid: bool,
    simulate: bool = True,
) -> EditPlan:
    """Apply an edit to a version in memory and compare it with the original (nothing saved)."""
    base = load_deck(session, name, from_version)
    if not add and not remove:
        raise ServiceError("nothing to do: pass --add and/or --remove")
    adds = [_card(session, n) for n in add]
    removes = [_card(session, n) for n in remove]
    new_cards, problems = apply_edit(base.loaded.meta.cards, adds, removes)
    if problems:
        return EditPlan(base, problems=tuple(problems), blocked=True)
    new_entries = load_entries(session.conn, new_cards)
    by_id = {e.card.oracle_id: e.card for e in new_entries}
    errors, warnings = io_text.validate_deck(
        [(by_id[c.oracle_id], c) for c in new_cards], session.cfg
    )
    blocked = bool(errors) and not (preview or allow_invalid)
    if blocked:
        return EditPlan(base, warnings=tuple(warnings), errors=tuple(errors), blocked=True)
    slots = versioning.inherit_slots(
        versioning.load_slots(session.conn, base.deck["deck_id"], base.version), new_cards
    )
    result = analyze_cards(
        session.conn, session.cfg, base.deck, new_cards, slots, entries=new_entries,
        simulate_games=simulate,
    )
    if simulate:
        old_stats = ensure_stats(session.conn, session.cfg, base.deck, base.version)
    else:
        old_stats = _stats_json(analyze_cards(session.conn, session.cfg, base.deck,
            base.loaded.meta.cards, base.loaded.slots, entries=base.entries, simulate_games=False))
    comparison = Comparison(
        diff_versions(base.loaded.meta.cards, new_cards),
        {e.card.oracle_id: e.card.name for e in (*base.entries, *new_entries)},
        dict(old_stats),
        _stats_json(result),
        metric_deltas(base_stats(session, base.entries), result.report.base, session.cfg),
    )
    return EditPlan(
        base,
        warnings=tuple(warnings),
        errors=tuple(errors),
        new_cards=tuple(new_cards),
        comparison=comparison,
        sim_seconds=result.sim_seconds,
    )


def save_edit(session: Session, plan: EditPlan, note: str, on_note: Note = _ignore) -> int:
    """Save the edited list of a plan as a new version; returns its number."""
    size_error = deck_size_error(session.cfg, plan.new_cards)
    if size_error:
        raise ServiceError(size_error)
    try:
        number = versioning.new_version(
            session.conn,
            plan.base.deck["deck_id"],
            plan.new_cards,
            note or "edit",
            parent=plan.base.version,
        )
    except versioning.VersioningError as exc:
        raise ServiceError(str(exc)) from exc
    store_stats(session, plan.base.name, number, on_note)
    return number


__all__ = [
    "Comparison",
    "DeckSummary",
    "DeckVersion",
    "EditPlan",
    "ImportOutcome",
    "VersionSummary",
    "base_stats",
    "compare_versions",
    "comparison_payload",
    "export_text",
    "grouped",
    "history",
    "import_deck",
    "list_decks",
    "load_deck",
    "power_of",
    "prepare_edit",
    "require_deck",
    "save_edit",
    "save_version",
    "store_stats",
    "theme",
]


def commander_candidates(session: Session, text: str) -> tuple[str, ...]:
    """Cards of a pasted list that could be its commander (for the import form)."""
    names: dict[str, str] = {}
    for line in io_text.parse_text(text).lines:
        card = repo_cards.find_card(session.conn, line.name)
        if card is not None and io_text.can_be_commander(card):
            names[card.oracle_id] = card.name
    return tuple(sorted(names.values(), key=str.casefold))

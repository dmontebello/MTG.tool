"""Budget optimizer, saved suggestion sets and card suggestions (docs/06). Saves no version."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from mtgtool.config import resolve_path
from mtgtool.db import repo_combos, repo_edhrec
from mtgtool.decks.pipeline import analyze
from mtgtool.domain.models import Role
from mtgtool.metrics.power import power_base
from mtgtool.optimize.candidates import Pool, build_pool, load_user_exclude
from mtgtool.optimize.local_search import Evaluator, Selection
from mtgtool.optimize.model import BUDGET_MODES, OptimizerError, Settings
from mtgtool.optimize.proposal import delete_proposal, list_proposals, load_proposal
from mtgtool.optimize.run import OptimizeResult as OptimizeResult
from mtgtool.optimize.run import optimize_deck
from mtgtool.optimize.suggestions import Suggestion, picked_edit, suggestions_from_json
from mtgtool.services import goals as goals_service
from mtgtool.services.cards import find_card
from mtgtool.services.decks import DeckVersion, EditPlan, load_deck, prepare_edit, require_deck
from mtgtool.services.errors import ServiceError, UnknownRole
from mtgtool.services.progress import CancelToken, ProgressFn, no_progress
from mtgtool.services.session import Session


@dataclass(frozen=True, slots=True)
class OptimizeOutcome:
    deck: DeckVersion
    result: OptimizeResult


@dataclass(frozen=True, slots=True)
class SuggestRow:
    name: str
    price_cents: int
    value: float
    roles: tuple[str, ...]  # the three strongest roles, lower case, without LAND
    swap_out: str | None
    delta_power: float | None
    delta_base: float | None


@dataclass(frozen=True, slots=True)
class SuggestReport:
    deck: DeckVersion
    role: str | None
    rows: list[SuggestRow]


def optimize(
    session: Session,
    name: str,
    budget_eur: float,
    *,
    max_changes: int | None = None,
    keep_theme: bool = True,
    from_version: int | None = None,
    max_bracket: int | None = None,
    allow_break_combo: bool = False,
    lands: int | None = None,
    budget_mode: str = "total",
    replace: Sequence[str] = (),
    respect_goals: bool | None = None,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> OptimizeOutcome:
    """Suggestions for a budget: stores a numbered set and returns it. The deck is NEVER changed
    (AGENTS.md rule 9). ``cancel`` is honoured at every progress message."""
    deck = load_deck(session, name, from_version)
    if budget_mode not in BUDGET_MODES:
        raise ServiceError(f"budget mode must be one of {', '.join(BUDGET_MODES)}")
    in_deck = {e.card.oracle_id: e for e in deck.entries if e.board == "main"}
    replace_ids: set[str] = set()
    for card_name in replace:
        card = find_card(session, card_name)
        entry = in_deck.get(card.oracle_id)
        if entry is None:
            raise ServiceError(f"{card.name} is not in the main deck: it cannot be replaced")
        if entry.locked:
            raise ServiceError(f"{card.name} is locked: unlock it before replacing it")
        replace_ids.add(card.oracle_id)
    effect = None
    if (
        respect_goals is not False
    ):  # default: respect the deck's goals when it has some (docs/06 §8.4)
        wanted = goals_service.effect(session, name)
        effect = wanted if wanted.tags or wanted.goals else None
    settings = Settings(
        budget_cents=round(budget_eur * 100),
        max_changes=max_changes if max_changes is not None else session.cfg.opt.max_changes_default,
        keep_theme=keep_theme,
        max_bracket=max_bracket,
        allow_break_combo=allow_break_combo,
        lands=lands,
        budget_mode=budget_mode,
        replace_ids=frozenset(replace_ids),
        goals=effect,
    )

    def say(message: str) -> None:
        if cancel is not None:
            cancel.check()
        progress("optimize", 0, 0, message)

    try:
        result = optimize_deck(session.conn, session.cfg, deck.deck, deck.loaded, settings, say)
    except OptimizerError as exc:
        raise ServiceError(str(exc)) from exc
    return OptimizeOutcome(deck, result)


@dataclass(frozen=True, slots=True)
class SuggestionSet:
    """A saved result of ``optimize``: numbered suggestions, never a deck version."""

    proposal_id: int
    base_version: int
    budget_cents: int
    created_at: str
    suggestions: tuple[Suggestion, ...]
    report: dict[str, Any]


def _suggestion_set(row: sqlite3.Row) -> SuggestionSet:
    report = json.loads(row["report"])
    return SuggestionSet(
        row["proposal_id"],
        row["base_version"],
        row["budget_cents"],
        row["created_at"],
        tuple(suggestions_from_json(report.get("suggestions", []))),
        report,
    )


def suggestion_sets(session: Session, name: str) -> list[SuggestionSet]:
    """The saved suggestion sets of a deck, newest first."""
    deck = require_deck(session, name)
    return [_suggestion_set(r) for r in list_proposals(session.conn, deck["deck_id"])]


def get_suggestion_set(session: Session, name: str, proposal_id: int) -> SuggestionSet:
    deck = require_deck(session, name)
    row = load_proposal(session.conn, proposal_id)
    if row is None or row["deck_id"] != deck["deck_id"]:
        raise ServiceError(f"Suggestion set #{proposal_id} not found for deck {name}")
    return _suggestion_set(row)


def drop_suggestion_set(session: Session, name: str, proposal_id: int) -> None:
    """Delete a saved set (only suggestions are lost; no deck is touched)."""
    get_suggestion_set(session, name, proposal_id)
    delete_proposal(session.conn, proposal_id)


def edit_from_suggestions(
    session: Session,
    name: str,
    proposal_id: int,
    picks: Sequence[int],
    add: Sequence[str] = (),
    remove: Sequence[str] = (),
    *,
    preview: bool = True,
    allow_invalid: bool = False,
    simulate: bool = True,
) -> EditPlan:
    """The edit made of the suggestions the user picked BY NUMBER plus their own ``add``/``remove``.

    Nothing is pre-selected: ``picks`` must be non-empty. The result is an in-memory plan; only
    ``decks.save_edit`` (an explicit user command) stores a version.
    """
    if not picks:
        raise ServiceError(
            "choose at least one suggestion (--pick N,N,...): nothing is pre-selected"
        )
    chosen = get_suggestion_set(session, name, proposal_id)
    try:
        adds, removes = picked_edit(chosen.suggestions, picks)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    return prepare_edit(
        session,
        name,
        [*adds, *add],
        [*removes, *remove],
        chosen.base_version,
        preview=preview,
        allow_invalid=allow_invalid,
        simulate=simulate,
    )


def _locked(pool: Pool, oracle_id: str) -> bool:
    return any(c.oracle_id == oracle_id and c.locked for c in pool.candidates)


def suggest(
    session: Session,
    name: str,
    *,
    role: str | None,
    max_price_eur: float | None,
    version: int | None,
    top: int | None,
) -> SuggestReport:
    """Best cards not in the deck (by v_c) with the estimated delta of swapping them in."""
    cfg, conn = session.cfg, session.conn
    deck = load_deck(session, name, version)
    roles = None
    if role is not None:
        if role.upper() not in {str(r) for r in Role}:
            raise UnknownRole(role, [str(r) for r in Role])
        roles = [role.upper()]
    base = analyze(conn, cfg, deck.deck, deck.loaded)
    pool = build_pool(
        conn, cfg, deck.deck, deck.loaded.meta.cards, base.entries, base.report,
        base.report.base.price_total_cents, load_user_exclude(resolve_path(cfg.paths.user_exclude)),
        include_roles=roles,
    )  # fmt: skip
    ids = [c.oracle_id for c in pool.candidates] + [
        e.card.oracle_id for e in base.entries if e.board == "commander"
    ]
    pool_complete, pool_near = repo_combos.find_combos(conn, ids, pool.identity)
    prices: dict[str, int | None] = {c.oracle_id: c.price_cents for c in pool.candidates}
    prices.update({b.entry.card.oracle_id: b.price_cents for b in pool.basics})
    evaluator = Evaluator(
        cfg, pool, base.entries, base.report, prices,
        repo_edhrec.card_stats(conn, deck.deck["commander_slug"]), base.context.rules,
        pool_complete, pool_near,
    )  # fmt: skip
    current = Selection(
        frozenset(c.oracle_id for c in pool.candidates if c.in_base),
        {b.color: b.in_base for b in pool.basics},
    )
    current_report = evaluator.report(current)
    cut = [
        m for m in evaluator.marginals(current, current_report) if not _locked(pool, m.oracle_id)
    ]
    limit = round(max_price_eur * 100) if max_price_eur is not None else None
    options = sorted(
        (c for c in pool.candidates if not c.in_base and (limit is None or c.price_cents <= limit)),
        key=lambda c: (-c.value, c.oracle_id),
    )[: top if top is not None else cfg.report.suggest_top]
    rows: list[SuggestRow] = []
    for cand in options:
        swap_out = next(
            (m for m in cut if evaluator.by_id.get(m.oracle_id) is not None
             and evaluator.by_id[m.oracle_id].entry.card.is_land == cand.entry.card.is_land),
            None,
        )  # fmt: skip
        delta_power = delta_base = None
        if swap_out is not None:
            move = evaluator.swap(current, swap_out.oracle_id, cand.oracle_id)
            if move is not None:
                report = evaluator.report(move)
                delta_power = report.power_exact - current_report.power_exact
                delta_base = power_base(report.pillars, cfg) - power_base(
                    current_report.pillars, cfg
                )
        top_roles = sorted(cand.entry.roles.items(), key=lambda kv: -kv[1])[:3]
        rows.append(
            SuggestRow(
                cand.entry.card.name,
                cand.price_cents,
                cand.value,
                tuple(r.lower() for r, _ in top_roles if r != "LAND"),
                swap_out.name if swap_out else None,
                delta_power,
                delta_base,
            )
        )
    return SuggestReport(deck, roles[0] if roles else None, rows)

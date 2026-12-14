"""Optimizer orchestration: pool → MIP solver → local search → full re-simulation → proposal."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from mtgtool.config import Config, resolve_path
from mtgtool.db import repo_combos, repo_edhrec
from mtgtool.decks import versioning
from mtgtool.decks.diff import DeckDiff, diff_versions
from mtgtool.decks.pipeline import analyze, analyze_cards, ensure_stats, stats_payload, to_stats
from mtgtool.domain.models import DeckCard, DeckEntry
from mtgtool.metrics.goals import REGISTRY, evaluate_goal, values_from_payload
from mtgtool.metrics.playstyles import boosted
from mtgtool.metrics.report import MetricDelta, metric_deltas, sim_deltas
from mtgtool.optimize.candidates import build_pool, load_user_exclude
from mtgtool.optimize.local_search import Evaluator, Selection, local_search, objective
from mtgtool.optimize.model import (
    OptimizerError,
    Settings,
    over_quota_roles,
    small_combos,
    solve,
)
from mtgtool.optimize.proposal import Change, ReasonContext, pair_changes, save_proposal
from mtgtool.optimize.solver import backend_available
from mtgtool.optimize.suggestions import Suggestion, build_suggestions

Progress = Callable[[str], None]


class OptimizerUnavailableError(OptimizerError):
    """The configured solver backend is not installed (OR-Tools is an optional extra)."""


@dataclass(frozen=True, slots=True)
class OptimizeResult:
    proposal_id: int
    base_version: int
    budget_cents: int
    spent_cents: int
    base_cost_cents: int
    changes: list[Change]
    relaxed: tuple[str, ...]
    diff: DeckDiff
    names: dict[str, str]
    old_stats: dict[str, object]
    new_stats: dict[str, object]
    deltas: list[MetricDelta]
    solver_seconds: float
    search_seconds: float
    iterations: int
    start_score: float
    end_score: float
    max_changes_used: int
    cards: tuple[DeckCard, ...]
    cards_out: int
    combos_kept: tuple[str, ...]
    combos_lost: tuple[str, ...]
    ls_timed_out: bool
    solver: str
    basics_out: tuple[tuple[str, int], ...] = ()  # basic lands taken out: (name, copies)
    basics_in: tuple[tuple[str, int], ...] = ()  # basic lands added: (name, copies)
    suggestions: tuple[Suggestion, ...] = ()  # numbered, each valued alone on V0 (docs/06 §6bis)
    goals: dict[str, Any] = field(default_factory=dict)  # playstyles/goals respected (docs/06 §8)


def _goals_report(
    settings: Settings,
    old_stats: dict[str, object],
    old_entries: Sequence[DeckEntry],
    new_stats: dict[str, object],
    new_entries: Sequence[DeckEntry],
    cfg: Config,
) -> dict[str, Any]:
    """The goals the run respected and how each stands in V0 and in the end set (doc 06 §8.3)."""
    effect = settings.goals
    if effect is None or not (effect.goals or effect.tags):
        return {"used": False, "playstyles": [], "goals": []}
    before = values_from_payload(old_stats, old_entries, cfg)
    after = values_from_payload(new_stats, new_entries, cfg)
    rows = []
    for goal in effect.goals:
        a, b = evaluate_goal(goal, before, cfg), evaluate_goal(goal, after, cfg)
        rows.append(
            {
                "metric": goal.metric,
                "label": REGISTRY[goal.metric].label,
                "min": goal.lo,
                "max": goal.hi,
                "before": {"value": a.value, "score": a.score, "state": a.state},
                "after": {"value": b.value, "score": b.score, "state": b.state},
            }
        )
    return {"used": True, "playstyles": list(effect.tags), "goals": rows}


def _require_backend(backend: str) -> None:
    """The configured solver backend must be importable (OR-Tools is an optional extra)."""
    if not backend_available(backend):
        raise OptimizerUnavailableError(
            f"Il solver '{backend}' non è installato: "
            + (
                "`uv sync --extra ortools` (non disponibile su Windows ARM64) oppure "
                '`[opt] solver = "highs"` in config'
                if backend == "ortools"
                else "reinstalla le dipendenze (`uv sync`)"
            )
        )


def optimize_deck(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    loaded: versioning.LoadedVersion,
    settings: Settings,
    progress: Progress | None = None,
) -> OptimizeResult:
    """Run the two-phase optimization and store the proposal (docs/06)."""
    _require_backend(cfg.opt.solver)
    say = progress or (lambda _msg: None)
    base = analyze(conn, cfg, deck, loaded)
    keep = small_combos(base.context.complete)
    base_cost = base.report.base.price_total_cents
    if settings.budget_mode == "net":  # T05: what you take out pays for what you put in
        settings = replace(
            settings, budget_cents=base_cost + settings.budget_cents, budget_mode="total"
        )
    pool_budget = (
        base_cost + settings.budget_cents
        if settings.budget_mode == "spend"
        else settings.budget_cents
    )
    if (
        settings.max_changes == 0
        and settings.max_bracket is None
        and base_cost <= settings.budget_cents
        and not settings.replace_ids
    ):
        new_cards, slots, final = loaded.meta.cards, loaded.slots, base
        spent, cards_out, max_changes_used, iterations = base_cost, 0, 0, 0
        search_seconds, solver_seconds = 0.0, 0.0
        start_score = end_score = objective(base.report, 0, cfg)
        prices: dict[str, int | None] = base.prices
        values: dict[str, float] = {}
        scoring: tuple[Evaluator, Selection, Selection] | None = None
        on_theme = set(base.report.theme.on_theme)
        final_ids = {e.card.oracle_id for e in base.entries if e.board != "maybe"}
        relaxed: tuple[str, ...] = ()
        timed_out = False
        say("zero changes: keeping the base version")
    else:
        banned = load_user_exclude(resolve_path(cfg.paths.user_exclude))
        pool = build_pool(
            conn,
            boosted(cfg, settings.goals),  # the active playstyles weigh the roles (docs/06 §8.2)
            deck,
            loaded.meta.cards,
            base.entries,
            base.report,
            pool_budget,
            banned,
        )
        say(f"pool: {len(pool.candidates)} candidates")
        values = {c.oracle_id: c.value for c in pool.candidates}
        solution = solve(pool, base.entries, base.report, cfg, settings, base.context.complete)
        say(f"{cfg.opt.solver}: {solution.status} in {solution.solve_seconds:.1f} s")

        commanders = [e.card.oracle_id for e in base.entries if e.board == "commander"]
        pool_ids = [c.oracle_id for c in pool.candidates] + commanders
        pool_complete, pool_near = repo_combos.find_combos(conn, pool_ids, pool.identity)
        prices = {c.oracle_id: c.price_cents for c in pool.candidates}
        prices.update({b.entry.card.oracle_id: b.price_cents for b in pool.basics})
        prices.update({e.card.oracle_id: base.prices.get(e.card.oracle_id) for e in base.entries})
        evaluator = Evaluator(
            cfg,
            pool,
            base.entries,
            base.report,
            prices,
            repo_edhrec.card_stats(conn, deck["commander_slug"]),
            base.context.rules,
            pool_complete,
            pool_near,
            active=solution.active,
            max_changes=solution.max_changes_used,
            keep_combos=keep,
            allow_break_combo=settings.allow_break_combo,
            goals=settings.goals,
        )
        started = time.perf_counter()
        result = local_search(
            evaluator, Selection(frozenset(solution.cards), solution.basics), settings, say
        )
        search_seconds = time.perf_counter() - started

        final_entries = evaluator.entries(result.selection)
        v0 = Selection(
            frozenset(c.oracle_id for c in pool.candidates if c.in_base),
            {b.color: b.in_base for b in pool.basics},
        )
        scoring = (evaluator, v0, result.selection)
        new_cards = tuple(
            DeckCard(e.card.oracle_id, e.qty, e.board, e.locked)
            for e in sorted(final_entries, key=lambda e: (e.board, e.card.oracle_id))
        )
        slots = versioning.inherit_slots(
            versioning.load_slots(conn, deck["deck_id"], loaded.meta.version), new_cards
        )
        final = analyze_cards(conn, cfg, deck, new_cards, slots, entries=final_entries)
        spent = evaluator.budget_used(result.selection, settings)
        cards_out = len(evaluator.base_ids - set(result.selection.cards))
        final_ids = set(result.selection.cards) | evaluator.commander_ids
        on_theme = set(base.report.theme.on_theme) | {
            c.oracle_id for c in pool.candidates if c.on_theme
        }
        relaxed = solution.relaxed
        solver_seconds = solution.solve_seconds
        max_changes_used = solution.max_changes_used
        iterations, start_score, end_score = result.iterations, result.start_score, result.end_score
        timed_out = result.timed_out
    old_stats = ensure_stats(conn, cfg, deck, loaded.meta.version)
    new_stats = json.loads(
        json.dumps(
            stats_payload(to_stats(final.report, final.entries), final.report.sim), default=str
        )
    )
    deltas = metric_deltas(base.report.base, final.report.base, cfg)
    diff = diff_versions(loaded.meta.cards, new_cards)
    by_old = {e.card.oracle_id: e for e in base.entries}
    by_new = {e.card.oracle_id: e for e in final.entries}
    names = {oid: e.card.name for oid, e in {**by_old, **by_new}.items()}
    removed = [(by_old[o], q) for o, q in diff.removed]
    added = [(by_new[o], q) for o, q in diff.added]
    for oid, before, after in diff.qty_changed:  # basics: net change
        (added if after > before else removed).append(
            (by_new[oid] if after > before else by_old[oid], abs(after - before))
        )
    basics_out = tuple(sorted((e.card.name, q) for e, q in removed if e.card.is_basic))
    basics_in = tuple(sorted((e.card.name, q) for e, q in added if e.card.is_basic))
    removed = [(e, q) for e, q in removed if not e.card.is_basic]  # basics: own report line
    added = [(e, q) for e, q in added if not e.card.is_basic]
    reasons = ReasonContext(
        values=values,
        avg_cents=pool_budget // cfg.metrics.n_cards,
        over_quota_roles=over_quota_roles(cfg, base.entries),
    )
    changes = pair_changes(
        removed, added, {**base.prices, **prices}, base.report.theme.primary, on_theme, reasons
    )
    suggestions: list[Suggestion] = []
    if scoring is not None:  # docs/06 §6bis: each change valued alone on V0, then numbered
        ids = {e.card.name: e.card.oracle_id for e, _q in (*removed, *added)}
        suggestions = build_suggestions(*scoring, changes, ids)
    kept_names: list[str] = []
    lost_names: list[str] = []
    for combo in keep:
        label = " + ".join(combo.pieces)
        (kept_names if set(combo.piece_ids) <= final_ids else lost_names).append(label)
    goals_json = _goals_report(settings, old_stats, base.entries, new_stats, final.entries, cfg)
    report_json = {
        "power": [old_stats["power"], new_stats["power"]],
        "pillars": [old_stats["pillars"], new_stats["pillars"]],
        "sim": [asdict(d) for d in sim_deltas(old_stats.get("sim"), new_stats.get("sim"), cfg)],  # type: ignore[arg-type]
        "metrics": [asdict(d) for d in deltas],
        "changes": [asdict(c) for c in changes],
        "relaxed": list(relaxed),
        "spent_cents": spent,
        "base_cost_cents": base.report.base.price_total_cents,
        "solver_seconds": solver_seconds,
        "search_seconds": search_seconds,
        "iterations": iterations,
        "cards_out": cards_out,
        "max_changes": max_changes_used,
        "combos_kept": kept_names,
        "combos_lost": lost_names,
        "basics_out": [list(b) for b in basics_out],
        "basics_in": [list(b) for b in basics_in],
        "suggestions": [asdict(x) for x in suggestions],
        "goals": goals_json,
        "all_applied": {
            "spent_cents": spent,
            "power": new_stats["power"],
            "pillars": new_stats["pillars"],
        },
    }
    proposal_id = save_proposal(
        conn,
        deck["deck_id"],
        loaded.meta.version,
        settings.budget_cents,
        new_cards,
        slots,
        report_json,
        cfg.opt.keep_suggestion_sets,
    )
    return OptimizeResult(
        proposal_id=proposal_id,
        base_version=loaded.meta.version,
        budget_cents=settings.budget_cents,
        spent_cents=spent,
        base_cost_cents=base.report.base.price_total_cents,
        changes=changes,
        relaxed=relaxed,
        diff=diff,
        names=names,
        old_stats=old_stats,
        new_stats=new_stats,
        deltas=deltas,
        solver_seconds=solver_seconds,
        search_seconds=search_seconds,
        iterations=iterations,
        start_score=start_score,
        end_score=end_score,
        max_changes_used=max_changes_used,
        cards=new_cards,
        cards_out=cards_out,
        combos_kept=tuple(kept_names),
        combos_lost=tuple(lost_names),
        ls_timed_out=timed_out,
        solver=cfg.opt.solver,
        basics_out=basics_out,
        basics_in=basics_in,
        suggestions=tuple(suggestions),
        goals=goals_json,
    )

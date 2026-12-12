"""CP-SAT model of the budget optimizer with automatic relaxations (docs/06 §4).

OR-Tools has no wheel for Windows ARM: this module is imported lazily and only runs where the
``ortools`` package is installed (Linux, macOS, WSL2).
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.domain.parsing import parse_mana_cost
from mtgtool.metrics.assemble import FullReport
from mtgtool.metrics.common import main_entries
from mtgtool.metrics.lands import source_weight
from mtgtool.optimize.candidates import Candidate, Pool

SCALE = 10  # coefficients on 1/10 of a point (quotas, colour sources)
VALUE_SCALE = 1000  # V_c = round(1000 * v_c)
MAX_BASIC_COPIES = 40
MAX_RECOMMENDED_PIPS = 3
GC_LIMIT_BRACKET_3 = 3
RAMP_GROUP = (Role.RAMP_ROCK, Role.RAMP_DORK, Role.RAMP_LAND, Role.RAMP_RITUAL)
# Relaxation order of docs/06 §4: theme (7), role quotas (6), colour sources (8), max changes (4).
RELAXATIONS = ("theme", "quotas", "sources", "changes")
CHANGES_STEP = 10


class OptimizerError(Exception):
    """The problem cannot be solved (e.g. budget too low); the message is user-facing."""


@dataclass(frozen=True, slots=True)
class Settings:
    budget_cents: int
    max_changes: int
    keep_theme: bool = True
    max_bracket: int | None = None


@dataclass(frozen=True, slots=True)
class Solution:
    cards: tuple[str, ...]  # oracle_ids of the chosen non-basic cards
    basics: dict[str, int]  # colour -> copies
    objective: int
    status: str
    relaxed: tuple[str, ...]  # human readable list of relaxed constraints
    max_changes_used: int
    solve_seconds: float


def _quota_roles(key: str) -> tuple[Role | str, ...]:
    return RAMP_GROUP if key == "RAMP" else (key,)


def _coefficient(entry: DeckEntry, roles: Sequence[Role | str]) -> int:
    return round(SCALE * sum(entry.intensity(r) for r in roles))


def recommended_minimums(entries: Sequence[DeckEntry], report: FullReport) -> dict[str, int]:
    """``src_min(col)``: recommended sources for the most demanding pip count of V0 (doc 04 §3)."""
    needed: dict[str, int] = {}
    for e in main_entries(entries):
        for pip in parse_mana_cost(e.card.mana_cost).pips:
            for color in pip.options:
                needed[color] = max(needed.get(color, 1), math.ceil(pip.weight))
    table = report.base.castability.recommended_sources
    return {
        color: table[color][min(needed.get(color, 1), MAX_RECOMMENDED_PIPS)]
        for color in report.base.identity
        if color in table
    }


def quota_bounds(cfg: Config, entries: Sequence[DeckEntry]) -> dict[str, tuple[int, int]]:
    """Quota ``(min, max)`` on ``Σ round(10·int)``; a V0 below its minimum may not get worse."""
    bounds: dict[str, tuple[int, int]] = {}
    for key, (low, high) in cfg.opt.quota.items():
        roles = _quota_roles(key)
        base = sum(
            e.qty * _coefficient(e, roles) for e in main_entries(entries) if not e.card.is_basic
        )
        bounds[key] = (min(round(SCALE * low), base), round(SCALE * high))
    return bounds


def _build_and_solve(
    pool: Pool,
    entries: Sequence[DeckEntry],
    report: FullReport,
    cfg: Config,
    settings: Settings,
    active: frozenset[str],
    max_changes: int,
    *,
    cost_only: bool = False,
) -> tuple[str, Solution | None, int]:
    """Solve once. ``active`` lists the optional constraint groups still enforced."""
    from ortools.sat.python import cp_model  # lazy: not installable on Windows ARM

    opt = cfg.opt
    model = cp_model.CpModel()
    x = {c.oracle_id: model.NewBoolVar(f"x_{i}") for i, c in enumerate(pool.candidates)}
    y = {b.color: model.NewIntVar(0, MAX_BASIC_COPIES, f"y_{b.color}") for b in pool.basics}
    by_id: dict[str, Candidate] = {c.oracle_id: c for c in pool.candidates}
    base_ids = [c.oracle_id for c in pool.candidates if c.in_base]

    model.Add(sum(x.values()) + sum(y.values()) == cfg.metrics.n_cards)  # (1)
    if not cost_only:  # the minimum-cost estimate must not be capped by the budget itself
        model.Add(  # (2)
            sum(by_id[o].price_cents * v for o, v in x.items())
            + sum(b.price_cents * y[b.color] for b in pool.basics)
            <= settings.budget_cents - pool.commander_price_cents
        )
    for c in pool.candidates:  # (3)
        if c.locked:
            model.Add(x[c.oracle_id] == 1)
    if "changes" in active:  # (4)
        model.Add(sum(1 - x[o] for o in base_ids) <= max_changes)
    l_rec = report.base.lands.l_rec  # (5)
    lands = sum(x[c.oracle_id] for c in pool.candidates if c.entry.card.is_land) + sum(y.values())
    model.Add(lands >= math.floor(l_rec) - 1)
    model.Add(lands <= math.ceil(l_rec) + 1)
    if "quotas" in active:  # (6)
        for key, (low, high) in quota_bounds(cfg, entries).items():
            roles = _quota_roles(key)
            total = sum(_coefficient(c.entry, roles) * x[c.oracle_id] for c in pool.candidates)
            model.Add(total >= low)
            model.Add(total <= high)
    on_theme = [c for c in pool.candidates if c.on_theme]
    if "theme" in active and settings.keep_theme and report.theme.primary:  # (7)
        model.Add(
            sum(x[c.oracle_id] for c in on_theme)
            >= math.ceil(opt.theme_keep * report.theme.n_on_theme)
        )
    if "sources" in active:  # (8)
        minimum = recommended_minimums(entries, report)
        for color, need in minimum.items():
            terms = sum(
                round(SCALE * source_weight(c.entry, cfg.metrics)) * x[c.oracle_id]
                for c in pool.candidates
                if color in c.entry.card.produced_mana
            )
            terms = terms + sum(SCALE * y[b.color] for b in pool.basics if b.color == color)
            model.Add(terms >= SCALE * need)
    if settings.max_bracket is not None:  # (9)
        gc = sum(x[c.oracle_id] for c in pool.candidates if c.entry.card.is_game_changer)
        if settings.max_bracket <= GC_LIMIT_BRACKET_3:
            model.Add(gc <= GC_LIMIT_BRACKET_3)
            for c in pool.candidates:
                if c.entry.intensity(Role.MASS_LAND_DENIAL) > 0:
                    model.Add(x[c.oracle_id] == 0)
        if settings.max_bracket <= 2:
            model.Add(gc == 0)
            model.Add(
                sum(
                    x[c.oracle_id]
                    for c in pool.candidates
                    if c.entry.intensity(Role.EXTRA_TURN) > 0
                )
                <= 1
            )
    value = {c.oracle_id: round(VALUE_SCALE * c.value) for c in pool.candidates}
    if cost_only:
        model.Minimize(
            sum(by_id[o].price_cents * v for o, v in x.items())
            + sum(b.price_cents * y[b.color] for b in pool.basics)
        )
    else:
        model.Maximize(
            sum(value[o] * v for o, v in x.items())
            - opt.change_penalty * sum(1 - x[o] for o in base_ids)
        )
    solver = cp_model.CpSolver()
    # Deterministic search: same input and seed give the same proposal (docs/06 §7).
    solver.parameters.max_deterministic_time = float(opt.time_limit_s)
    solver.parameters.max_time_in_seconds = float(opt.time_limit_s) * WALL_FACTOR
    solver.parameters.num_search_workers = opt.num_workers
    solver.parameters.interleave_search = True
    solver.parameters.random_seed = cfg.sim.seed % MAX_SEED
    started = time.perf_counter()
    status = solver.Solve(model)
    elapsed = time.perf_counter() - started
    name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return name, None, 0
    if cost_only:
        return name, None, int(solver.ObjectiveValue())
    chosen = tuple(sorted(o for o, v in x.items() if solver.Value(v)))
    return (
        name,
        Solution(
            cards=chosen,
            basics={b.color: int(solver.Value(y[b.color])) for b in pool.basics},
            objective=int(solver.ObjectiveValue()),
            status=name,
            relaxed=(),
            max_changes_used=max_changes,
            solve_seconds=elapsed,
        ),
        0,
    )


WALL_FACTOR = 5  # wall-clock safety cap relative to the deterministic time limit
MAX_SEED = 2**31 - 1
RELAX_LABELS = {
    "theme": "tema (7)",
    "quotas": "quote per ruolo (6)",
    "sources": "fonti di colore (8)",
    "changes": "numero massimo di cambi (4)",
}


def solve(
    pool: Pool,
    entries: Sequence[DeckEntry],
    report: FullReport,
    cfg: Config,
    settings: Settings,
) -> Solution:
    """Optimal 99-card list; relaxes (7) → (6) → (8) → (4) when infeasible and reports it."""
    active = {"theme", "quotas", "sources", "changes"}
    relaxed: list[str] = []
    max_changes = settings.max_changes
    base_nonbasic = sum(1 for c in pool.candidates if c.in_base)
    total_time = 0.0
    while True:
        _status, solution, _ = _build_and_solve(
            pool, entries, report, cfg, settings, frozenset(active), max_changes
        )
        if solution is not None:
            total_time += solution.solve_seconds
            return Solution(
                solution.cards,
                solution.basics,
                solution.objective,
                solution.status,
                tuple(relaxed),
                max_changes,
                total_time,
            )
        if "theme" in active:
            active.discard("theme")
            relaxed.append(RELAX_LABELS["theme"])
        elif "quotas" in active:
            active.discard("quotas")
            relaxed.append(RELAX_LABELS["quotas"])
        elif "sources" in active:
            active.discard("sources")
            relaxed.append(RELAX_LABELS["sources"])
        elif "changes" in active and max_changes < base_nonbasic:
            max_changes += CHANGES_STEP
            relaxed.append(
                f"{RELAX_LABELS['changes']}: {max_changes - CHANGES_STEP} → {max_changes}"
            )
        else:
            break
    _status, _none, cheapest = _build_and_solve(
        pool, entries, report, cfg, settings, frozenset({"sources"}), max_changes, cost_only=True
    )
    needed = (cheapest + pool.commander_price_cents) / 100
    raise OptimizerError(
        f"Budget insufficiente: minimo stimato {needed:.2f} € "
        "(vincoli: 99 carte, carte bloccate, terre, fonti di colore)"
        if cheapest
        else "nessuna soluzione ammissibile anche con i vincoli rilassati"
    )

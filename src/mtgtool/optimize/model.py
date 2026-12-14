"""MIP model of the budget optimizer with automatic relaxations (docs/06 §4).

The model is built backend-independently (:mod:`mtgtool.optimize.solver`): HiGHS by default,
OR-Tools CP-SAT if installed and selected with ``[opt] solver``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.domain.parsing import parse_mana_cost
from mtgtool.metrics.assemble import FullReport
from mtgtool.metrics.common import main_entries
from mtgtool.metrics.lands import source_weight
from mtgtool.metrics.playstyles import GoalEffect
from mtgtool.optimize.candidates import Candidate, Pool
from mtgtool.optimize.solver import MipModel
from mtgtool.optimize.solver import solve as solve_mip

SCALE = 10  # coefficients on 1/10 of a point (quotas, colour sources)
VALUE_SCALE = 1000  # V_c = round(1000 * v_c)
MAX_BASIC_COPIES = 40
MAX_RECOMMENDED_PIPS = 3
GC_LIMIT_BRACKET_3 = 3
RAMP_GROUP = (Role.RAMP_ROCK, Role.RAMP_DORK, Role.RAMP_LAND, Role.RAMP_RITUAL)
# Relaxation order of docs/06 §4: theme (7), role quotas (6), colour sources (8), max changes (4).
RELAXATIONS = ("theme", "quotas", "sources", "changes", "combo")
SMALL_COMBO_PIECES = 3  # docs/06 §4 (10): K0 = complete combos of V0 with n_cards <= 3
CHANGES_STEP = 10
BUDGET_MODES = ("total", "spend", "net")  # docs/06 §1 (T05)


class OptimizerError(Exception):
    """The problem cannot be solved (e.g. budget too low); the message is user-facing."""


@dataclass(frozen=True, slots=True)
class Settings:
    budget_cents: int
    max_changes: int
    keep_theme: bool = True
    max_bracket: int | None = None
    allow_break_combo: bool = False
    lands: int | None = None  # --lands N: force exactly N lands (L_min = L_max = N)
    budget_mode: str = "total"  # "total" | "spend" | "net" (docs/06 §1, T05)
    replace_ids: frozenset[str] = frozenset()  # oracle_ids the user wants out (x_c = 0, T05)
    goals: GoalEffect | None = None  # the deck's playstyles and goals (docs/06 §8); None = off


@dataclass(frozen=True, slots=True)
class Solution:
    cards: tuple[str, ...]  # oracle_ids of the chosen non-basic cards
    basics: dict[str, int]  # colour -> copies
    objective: int
    status: str
    relaxed: tuple[str, ...]  # human readable list of relaxed constraints
    max_changes_used: int
    solve_seconds: float
    active: frozenset[str] = frozenset()  # constraint groups still enforced (after relaxation)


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
    """Quota ``(min, max)`` on ``Σ round(10·int)`` (docs/06 §4 (6)), "do not get worse" both ways.

    A V0 below its minimum may not get worse (``min(q_min, V0)``); a V0 above its maximum may not
    grow, but is not forced to shrink either (``max(q_max, V0)``).
    """
    bounds: dict[str, tuple[int, int]] = {}
    for key, (low, high) in cfg.opt.quota.items():
        roles = _quota_roles(key)
        base = sum(
            e.qty * _coefficient(e, roles) for e in main_entries(entries) if not e.card.is_basic
        )
        bounds[key] = (min(round(SCALE * low), base), max(round(SCALE * high), base))
    return bounds


def over_quota_roles(cfg: Config, entries: Sequence[DeckEntry]) -> frozenset[str]:
    """Roles of the quotas whose configured maximum V0 already exceeds (for the report reasons)."""
    over: set[str] = set()
    for key, (_low, high) in cfg.opt.quota.items():
        roles = _quota_roles(key)
        base = sum(
            e.qty * _coefficient(e, roles) for e in main_entries(entries) if not e.card.is_basic
        )
        if base > round(SCALE * high):
            over.update(str(r) for r in roles)
    return frozenset(over)


def land_window(
    l_rec: float, entries: Sequence[DeckEntry], forced: int | None = None
) -> tuple[int, int]:
    """Allowed land count ``(L_min, L_max)`` (docs/06 §4 (5)); V0's own count is always allowed."""
    if forced is not None:
        return forced, forced
    l0 = sum(e.qty for e in main_entries(entries) if e.card.is_land)
    return min(l0, math.floor(l_rec) - 1), max(l0, math.ceil(l_rec) + 1)


def _build_and_solve(
    pool: Pool,
    entries: Sequence[DeckEntry],
    report: FullReport,
    cfg: Config,
    settings: Settings,
    active: frozenset[str],
    max_changes: int,
    *,
    combos: Sequence[ComboInfo] = (),
    cost_only: bool = False,
) -> tuple[str, Solution | None, int]:
    """Build the MIP of docs/06 §4 and solve it. ``active``: optional constraint groups enforced."""
    opt = cfg.opt
    model = MipModel()
    cands = list(pool.candidates)
    x = {c.oracle_id: model.add_binary(f"x_{i}") for i, c in enumerate(cands)}
    y = {
        b.color: model.add_var(f"y_{b.color}", 0, MAX_BASIC_COPIES, integer=True)
        for b in pool.basics
    }
    by_id: dict[str, Candidate] = {c.oracle_id: c for c in cands}
    base_ids = [c.oracle_id for c in cands if c.in_base]
    cost_terms = {x[o]: float(by_id[o].price_cents) for o in x}
    cost_terms.update({y[b.color]: float(b.price_cents) for b in pool.basics})

    count_terms = {**dict.fromkeys(x.values(), 1.0), **dict.fromkeys(y.values(), 1.0)}
    model.add_row(count_terms, cfg.metrics.n_cards, cfg.metrics.n_cards)  # (1)
    if not cost_only and settings.budget_mode == "spend":  # (2') only what you buy (T05)
        spend_terms = {x[c.oracle_id]: float(c.price_cents) for c in cands if not c.in_base}
        for b in pool.basics:
            extra = model.add_var(f"extra_{b.color}", 0, MAX_BASIC_COPIES, integer=True)
            model.add_row({extra: 1.0, y[b.color]: -1.0}, lo=-float(b.in_base))
            spend_terms[extra] = float(b.price_cents)
        model.add_row(spend_terms, hi=float(settings.budget_cents))
    elif not cost_only:  # the minimum-cost estimate must not be capped by the budget itself
        model.add_row(cost_terms, hi=settings.budget_cents - pool.commander_price_cents)  # (2)
    for c in cands:  # (3)
        if c.locked:
            model.add_row({x[c.oracle_id]: 1.0}, lo=1.0)
        if c.oracle_id in settings.replace_ids:  # T05: the user wants this card out
            model.add_row({x[c.oracle_id]: 1.0}, hi=0.0)
    if "changes" in active:  # (4)  Σ(1−x) ≤ max_changes  ⇔  Σ x ≥ |V0| − max_changes
        model.add_row({x[o]: 1.0 for o in base_ids}, lo=len(base_ids) - max_changes)
    l_rec = report.base.lands.l_rec  # (5)
    land_terms = {x[c.oracle_id]: 1.0 for c in cands if c.entry.card.is_land}
    land_terms.update(dict.fromkeys(y.values(), 1.0))
    model.add_row(land_terms, *land_window(l_rec, entries, settings.lands))
    if "quotas" in active:  # (6)
        for key, (low, high) in quota_bounds(cfg, entries).items():
            roles = _quota_roles(key)
            terms = {x[c.oracle_id]: float(_coefficient(c.entry, roles)) for c in cands}
            model.add_row(terms, low, high)
    if "theme" in active and settings.keep_theme and report.theme.primary:  # (7)
        floor = math.ceil(opt.theme_keep * report.theme.n_on_theme)
        model.add_row({x[c.oracle_id]: 1.0 for c in cands if c.on_theme}, lo=floor)
    if "sources" in active:  # (8)
        for color, need in recommended_minimums(entries, report).items():
            terms = {
                x[c.oracle_id]: float(round(SCALE * source_weight(c.entry, cfg.metrics)))
                for c in cands
                if color in c.entry.card.produced_mana
            }
            terms.update({y[b.color]: float(SCALE) for b in pool.basics if b.color == color})
            model.add_row(terms, lo=SCALE * need)
    if settings.max_bracket is not None:  # (9)
        gc = {x[c.oracle_id]: 1.0 for c in cands if c.entry.card.is_game_changer}
        if settings.max_bracket <= GC_LIMIT_BRACKET_3:
            model.add_row(gc, hi=GC_LIMIT_BRACKET_3)
            for c in cands:
                if c.entry.intensity(Role.MASS_LAND_DENIAL) > 0:
                    model.add_row({x[c.oracle_id]: 1.0}, hi=0.0)
        if settings.max_bracket <= 2:
            model.add_row(gc, hi=0.0)
            turns = {x[c.oracle_id]: 1.0 for c in cands if c.entry.intensity(Role.EXTRA_TURN) > 0}
            model.add_row(turns, hi=1.0)
    kept = [] if cost_only else _combo_terms(model, x, combos, entries)
    if kept and "combo" in active and not settings.allow_break_combo:  # (10)
        model.add_row(dict.fromkeys(kept, 1.0), lo=1.0)
    if cost_only:
        model.set_objective({i: -c for i, c in cost_terms.items()})  # minimize the cost
        offset = 0.0
    else:
        # maximize Σ V_c x − penalty·Σ_{V0}(1−x) + w·Σ z; the constant −penalty·|V0| is kept apart
        obj = {x[c.oracle_id]: float(round(VALUE_SCALE * c.value)) for c in cands}
        for o in base_ids:
            obj[x[o]] += opt.change_penalty
        # a basic land is worth opt.land.base (docs/06 §3): a non-basic must beat it to enter
        obj.update({y[b.color]: float(round(VALUE_SCALE * opt.land.base)) for b in pool.basics})
        for b in pool.basics:  # d_b >= y0_b - y_b: every basic taken out costs change_penalty (O6)
            if b.in_base > 0:
                d = model.add_var(f"d_{b.color}", 0, b.in_base, integer=False)
                model.add_row({d: 1.0, y[b.color]: 1.0}, lo=float(b.in_base))
                obj[d] = -float(opt.change_penalty)
        obj.update(dict.fromkeys(kept, float(opt.w_combo_kept)))
        model.set_objective(obj)
        offset = -float(opt.change_penalty * len(base_ids))
    result = solve_mip(model, time_limit_s=opt.time_limit_s, seed=cfg.sim.seed, backend=opt.solver)
    if not result.usable:
        return result.status, None, 0
    if cost_only:
        return result.status, None, round(-result.objective)
    chosen = tuple(sorted(o for o, i in x.items() if result.values[i] > 0.5))
    return (
        result.status,
        Solution(
            cards=chosen,
            basics={b.color: round(result.values[y[b.color]]) for b in pool.basics},
            objective=round(result.objective + offset),
            status=result.status,
            relaxed=(),
            max_changes_used=max_changes,
            solve_seconds=result.seconds,
        ),
        0,
    )


RELAX_LABELS = {
    "theme": "tema (7)",
    "quotas": "quote per ruolo (6)",
    "sources": "fonti di colore (8)",
    "changes": "numero massimo di cambi (4)",
    "combo": "mantenimento combo (10)",
}


def small_combos(combos: Sequence[ComboInfo]) -> list[ComboInfo]:
    """K0 of docs/06 §4 (10): complete combos of V0 with at most three pieces."""
    return [c for c in combos if c.n_cards <= SMALL_COMBO_PIECES]


def _combo_terms(
    model: MipModel,
    x: Mapping[str, int],
    combos: Sequence[ComboInfo],
    entries: Sequence[DeckEntry],
) -> list[int]:
    """``z_k`` variables: 1 only if every non-commander piece of combo ``k`` is in the deck."""
    commanders = {e.card.oracle_id for e in entries if e.board == "commander"}
    terms: list[int] = []
    for index, combo in enumerate(combos):
        pieces = [o for o in combo.piece_ids if o not in commanders]
        if any(o not in x for o in pieces):
            continue  # a piece is not in the pool (banned/unpriced): the combo cannot be kept
        z = model.add_binary(f"z_{index}")
        for oid in pieces:
            model.add_row({z: 1.0, x[oid]: -1.0}, hi=0.0)  # z ≤ x_piece
        terms.append(z)
    return terms


def solve(
    pool: Pool,
    entries: Sequence[DeckEntry],
    report: FullReport,
    cfg: Config,
    settings: Settings,
    combos: Sequence[ComboInfo] = (),
) -> Solution:
    """Optimal 99-card list; relaxes (7)→(6)→(8)→(4)→(10) when infeasible, and says which."""
    combos = small_combos(combos)
    active = {"theme", "quotas", "sources", "changes", "combo"}
    if settings.allow_break_combo:
        active.discard("combo")  # breaking combos is allowed: no constraint, only the bonus
    relaxed: list[str] = []
    max_changes = settings.max_changes
    base_nonbasic = sum(1 for c in pool.candidates if c.in_base)
    total_time = 0.0
    while True:
        _status, solution, _ = _build_and_solve(
            pool, entries, report, cfg, settings, frozenset(active), max_changes, combos=combos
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
                frozenset(active),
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
        elif "combo" in active:
            active.discard("combo")
            relaxed.append(RELAX_LABELS["combo"])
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

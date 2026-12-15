"""Local search with the real metrics, refining the CP-SAT solution (docs/06 §5)."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from mtgtool.config import Config
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.assemble import FullReport, compute_full_report, sim_onboard
from mtgtool.metrics.castability import seen
from mtgtool.metrics.drivers import DriverRule
from mtgtool.metrics.goals import total_score, values_from_report
from mtgtool.metrics.lands import source_weight
from mtgtool.metrics.marginal import Marginal, marginal_values
from mtgtool.metrics.pillars import PILLAR_NAMES
from mtgtool.metrics.playstyles import GoalEffect
from mtgtool.optimize.candidates import Candidate, Pool
from mtgtool.optimize.model import (
    GC_LIMIT_BRACKET_3,
    SCALE,
    Settings,
    _coefficient,
    _quota_roles,
    land_window,
    quota_bounds,
    recommended_minimums,
)

BRACKET_NO_GC = 2  # --max-bracket 2 allows no Game Changer at all
BASIC_PREFIX = "basic:"


@dataclass(frozen=True, slots=True)
class Selection:
    """A candidate deck: chosen non-basic cards and basic land counts."""

    cards: frozenset[str]
    basics: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class SearchResult:
    selection: Selection
    report: FullReport
    iterations: int
    start_score: float
    end_score: float
    timed_out: bool = False


def combos_for(
    selection_ids: set[str],
    pool_complete: Sequence[ComboInfo],
    pool_near: Sequence[ComboInfo],
) -> tuple[list[ComboInfo], list[ComboInfo]]:
    """Complete/near combos of a selection from the combos found once for the whole pool."""
    complete = [c for c in pool_complete if set(c.piece_ids) <= selection_ids]
    near: dict[tuple[str, ...], ComboInfo] = {}
    for combo in pool_complete:
        missing = [o for o in combo.piece_ids if o not in selection_ids]
        if len(missing) == 1:
            near.setdefault((missing[0],), replace(combo, missing_ids=(missing[0],)))
    for combo in pool_near:
        if all(o in selection_ids or o in combo.missing_ids for o in combo.piece_ids):
            near.setdefault(combo.missing_ids, combo)
    return complete, list(near.values())


def objective(
    report: FullReport,
    changes: int,
    cfg: Config,
    goals: GoalEffect | None = None,
    entries: Sequence[DeckEntry] = (),
) -> float:
    """``power + w_pillars × Σ weight_p × pillar_p + w_goals × Σ goal scores − w_changes × changes``
    (docs/06 §5 and §8.3). Without ``goals`` it is the plain objective of §5."""
    weights = goals.pillar_weights if goals else {}
    pillars = sum(weights.get(p, 1.0) * report.pillars[p] for p in PILLAR_NAMES)
    score = report.power_exact + cfg.opt.ls_w_pillars * pillars - cfg.opt.ls_w_changes * changes
    if goals and goals.goals:
        values = values_from_report(report, entries, cfg)
        score += cfg.opt.w_goals * total_score(goals.goals, values, cfg)
    return score


class Evaluator:
    """Scores selections with the real metrics, reusing V0's simulation (docs/06 §5)."""

    def __init__(
        self,
        cfg: Config,
        pool: Pool,
        base_entries: Sequence[DeckEntry],
        base_report: FullReport,
        prices: Mapping[str, int | None],
        edhrec: Mapping[str, tuple[float, float]],
        rules: Sequence[DriverRule],
        pool_complete: Sequence[ComboInfo],
        pool_near: Sequence[ComboInfo],
        *,
        active: frozenset[str] = frozenset(),
        max_changes: int | None = None,
        keep_combos: Sequence[ComboInfo] = (),
        allow_break_combo: bool = False,
        goals: GoalEffect | None = None,
    ) -> None:
        self.goals = goals
        self.cfg = cfg
        self.pool = pool
        self.base_entries = base_entries
        self.base_report = base_report
        self.prices = prices
        self.edhrec = edhrec
        self.rules = rules
        self.pool_complete = pool_complete
        self.pool_near = pool_near
        self.fixed = [e for e in base_entries if e.board != "main"]
        self.by_id: dict[str, Candidate] = {c.oracle_id: c for c in pool.candidates}
        self.commander_ids = {e.card.oracle_id for e in self.fixed if e.board == "commander"}
        self.basic_color = {b.entry.card.oracle_id: b.color for b in pool.basics}
        self.base_ids = {c.oracle_id for c in pool.candidates if c.in_base}
        self.base_basics = {b.color: b.in_base for b in pool.basics}
        self.minimums = recommended_minimums(base_entries, base_report)
        # the constraints of the FINAL model, as relaxed by the CP-SAT phase (docs/06 §5)
        self.active = active
        self.max_changes = max_changes
        self.keep_combos = [
            [o for o in c.piece_ids if o not in self.commander_ids] for c in keep_combos
        ]
        self.allow_break_combo = allow_break_combo
        self.quotas = quota_bounds(cfg, base_entries)
        self.coefficients = {
            key: {c.oracle_id: _coefficient(c.entry, _quota_roles(key)) for c in pool.candidates}
            for key in self.quotas
        }
        self.theme_floor = math.ceil(cfg.opt.theme_keep * base_report.theme.n_on_theme)
        self._cast = base_report.base.castability.by_card
        self._sim = sim_onboard(base_report.sim) if base_report.sim else None
        self._cmc = {c.oracle_id: c.entry.card.cmc for c in pool.candidates}

    # ------------------------------------------------------------------ scoring
    def onboard(self, oracle_id: str, turn: int) -> float:
        """V0's simulated onboard; cards new to the deck use the analytic approximation."""
        sim = self.base_report.sim
        if self._sim is not None and sim is not None and oracle_id in sim.onboard:
            return self._sim(oracle_id, turn)
        if max(1, math.ceil(self._cmc.get(oracle_id, 0.0))) > turn:
            return 0.0
        share = min(1.0, seen(turn, self.cfg.metrics) / self.cfg.metrics.n_cards)
        return share * self._cast.get(oracle_id, 1.0)

    def entries(self, sel: Selection) -> list[DeckEntry]:
        rows = [*self.fixed]
        for oid in sorted(sel.cards):
            cand = self.by_id[oid]
            rows.append(replace(cand.entry, locked=cand.locked))
        for basic in self.pool.basics:
            if sel.basics.get(basic.color, 0) > 0:
                rows.append(replace(basic.entry, qty=sel.basics[basic.color]))
        return rows

    def report(self, sel: Selection) -> FullReport:
        complete, near = self.combos(sel)
        theme = replace(
            self.base_report.theme,
            n_on_theme=sum(1 for o in sel.cards if self.by_id[o].on_theme),
        )
        return compute_full_report(
            self.entries(sel),
            self.prices,
            self.cfg,
            complete=complete,
            near=near,
            edhrec=self.edhrec,
            theme=theme,
            rules=self.rules,
            sim=self.base_report.sim,
            onboard=self.onboard,
            piece_prices=self.prices,
        )

    def score(self, sel: Selection, report: FullReport) -> float:
        """The local search objective of a selection (with the deck's goals, if any)."""
        entries = self.entries(sel) if self.goals and self.goals.goals else ()
        return objective(report, self.changes(sel), self.cfg, self.goals, entries)

    def combos(self, sel: Selection) -> tuple[list[ComboInfo], list[ComboInfo]]:
        return combos_for(set(sel.cards) | self.commander_ids, self.pool_complete, self.pool_near)

    def changes(self, sel: Selection) -> int:
        removed = len(self.base_ids - set(sel.cards))
        basics = sum(max(0, n - sel.basics.get(c, 0)) for c, n in self.base_basics.items())
        return removed + basics

    # ------------------------------------------------------------------ constraints
    def cost(self, sel: Selection) -> int:
        spent = sum(self.by_id[o].price_cents for o in sel.cards)
        spent += sum(b.price_cents * sel.basics.get(b.color, 0) for b in self.pool.basics)
        return spent + self.pool.commander_price_cents

    def spend(self, sel: Selection) -> int:
        """What the user has to buy: cards not in V0 plus basic copies beyond V0's (T05)."""
        new = sum(self.by_id[o].price_cents for o in sel.cards if o not in self.base_ids)
        extra = sum(
            b.price_cents * max(0, sel.basics.get(b.color, 0) - b.in_base) for b in self.pool.basics
        )
        return new + extra

    def budget_used(self, sel: Selection, settings: Settings) -> int:
        return self.spend(sel) if settings.budget_mode == "spend" else self.cost(sel)

    def feasible(self, sel: Selection, settings: Settings) -> bool:
        """Constraints (1)(2)(3)(5)(8)(9) of docs/06 §4 (the soft ones are the objective's job)."""
        cfg = self.cfg
        cards = [self.by_id[o].entry for o in sel.cards]
        if sum(sel.basics.values()) + len(sel.cards) != cfg.metrics.n_cards:  # (1)
            return False
        if self.budget_used(sel, settings) > settings.budget_cents:  # (2)
            return False
        if settings.replace_ids & set(sel.cards):  # T05
            return False
        if any(c.locked and c.oracle_id not in sel.cards for c in self.pool.candidates):  # (3)
            return False
        lands = sum(sel.basics.values()) + sum(1 for e in cards if e.card.is_land)
        l_rec = self.base_report.base.lands.l_rec  # (5): same window as the model
        low, high = land_window(l_rec, self.base_entries, settings.lands)
        if not low <= lands <= high:
            return False
        for color, need in self.minimums.items():  # (8)
            total = SCALE * sel.basics.get(color, 0) + sum(
                round(SCALE * source_weight(e, cfg.metrics))
                for e in cards
                if color in e.card.produced_mana
            )
            if total < SCALE * need:
                return False
        return self._soft_constraints_ok(sel, settings) and self._bracket_ok(cards, settings)

    def _soft_constraints_ok(self, sel: Selection, settings: Settings) -> bool:
        """(4) max changes, (6) quotas, (7) theme, (10) combo: the ones the model can relax."""
        cards = set(sel.cards)
        checks: tuple[tuple[str, Callable[[], bool]], ...] = (
            ("changes", lambda: self._changes_ok(cards)),
            ("quotas", lambda: self._quotas_ok(cards)),
            ("theme", lambda: self._theme_ok(cards, settings)),
            ("combo", lambda: self._combo_ok(cards)),
        )
        return all(check() for name, check in checks if name in self.active)

    def _changes_ok(self, cards: set[str]) -> bool:  # (4)
        return self.max_changes is None or len(self.base_ids - cards) <= self.max_changes

    def _quotas_ok(self, cards: set[str]) -> bool:  # (6)
        return all(
            low <= sum(self.coefficients[key][o] for o in cards) <= high
            for key, (low, high) in self.quotas.items()
        )

    def _theme_ok(self, cards: set[str], settings: Settings) -> bool:  # (7)
        if not (settings.keep_theme and self.base_report.theme.primary):
            return True
        return sum(1 for o in cards if self.by_id[o].on_theme) >= self.theme_floor

    def _combo_ok(self, cards: set[str]) -> bool:  # (10)
        if self.allow_break_combo or not self.keep_combos:
            return True
        return any(all(o in cards for o in pieces) for pieces in self.keep_combos)

    @staticmethod
    def _bracket_ok(cards: Sequence[DeckEntry], settings: Settings) -> bool:  # (9)
        k = settings.max_bracket
        if k is None:
            return True
        gc = sum(1 for e in cards if e.card.is_game_changer)
        if k <= GC_LIMIT_BRACKET_3 and (
            gc > GC_LIMIT_BRACKET_3 or any(e.intensity(Role.MASS_LAND_DENIAL) > 0 for e in cards)
        ):
            return False
        if k <= BRACKET_NO_GC and gc > 0:
            return False
        return not (
            k <= BRACKET_NO_GC and sum(1 for e in cards if e.intensity(Role.EXTRA_TURN) > 0) > 1
        )

    # ------------------------------------------------------------------ moves
    def swap(self, sel: Selection, out_id: str, in_id: str) -> Selection | None:
        """``sel`` without ``out_id`` and with ``in_id`` (``basic:<colour>`` = a basic land)."""
        cards = set(sel.cards)
        basics = dict(sel.basics)
        if out_id in cards:
            cards.discard(out_id)
        elif self.basic_color.get(out_id) and basics.get(self.basic_color[out_id], 0) > 0:
            basics[self.basic_color[out_id]] -= 1
        else:
            return None
        if in_id.startswith(BASIC_PREFIX):
            color = in_id[len(BASIC_PREFIX) :]
            basics[color] = basics.get(color, 0) + 1
        else:
            cards.add(in_id)
        return Selection(frozenset(cards), basics)

    def marginals(self, sel: Selection, report: FullReport) -> list[Marginal]:
        complete, near = self.combos(sel)
        return marginal_values(
            self.entries(sel),
            report,
            self.prices,
            self.cfg,
            complete=complete,
            near=near,
            edhrec=self.edhrec,
            rules=self.rules,
            piece_prices=self.prices,
            basics={b.color: b.entry for b in self.pool.basics},
        )


def local_search(
    evaluator: Evaluator,
    start: Selection,
    settings: Settings,
    progress: Callable[[str], None] | None = None,
) -> SearchResult:
    """First-improvement hill climbing from the CP-SAT solution (docs/06 §5).

    Pairs are tried in ``v_c`` order and a swap that improves the objective by ``ε × mult`` is
    taken at once; if none does, the best swap tried is accepted when it beats ``ε``. Stops at the
    time limit, keeping the best deck found. Every swap respects the final model's constraints.
    """
    cfg = evaluator.cfg
    opt = cfg.opt
    say = progress or (lambda _msg: None)
    started = time.perf_counter()
    best = start
    best_report = evaluator.report(best)
    best_score = evaluator.score(best, best_report)
    start_score = best_score
    locked = {c.oracle_id for c in evaluator.pool.candidates if c.locked}
    ranked = sorted(evaluator.pool.candidates, key=lambda c: (-c.value, c.oracle_id))
    basic_moves = [f"{BASIC_PREFIX}{b.color}" for b in evaluator.pool.basics]
    jump = opt.ls_epsilon * opt.ls_first_improvement_mult
    iterations = 0
    timed_out = False
    while iterations < opt.ls_max_iter and not timed_out:
        iterations += 1
        outs = [m for m in evaluator.marginals(best, best_report) if m.oracle_id not in locked]
        outs = outs[: opt.ls_out_candidates]  # least useful first (docs/04 §13 order)
        residual = settings.budget_cents - evaluator.budget_used(best, settings)
        out_prices = [
            evaluator.by_id[m.oracle_id].price_cents for m in outs if m.oracle_id in evaluator.by_id
        ]
        priciest = max(out_prices, default=0)
        pool_ins = [
            c.oracle_id
            for c in ranked
            if c.oracle_id not in best.cards
            and c.oracle_id not in settings.replace_ids
            and c.price_cents <= residual + priciest
        ]
        ins = pool_ins[: max(0, opt.ls_in_candidates - len(basic_moves))] + basic_moves
        champion: tuple[float, Selection, FullReport] | None = None
        accepted: tuple[float, Selection, FullReport] | None = None
        tried = 0
        for in_id in ins:
            for out in outs:
                if time.perf_counter() - started > opt.ls_time_limit_s:
                    timed_out = True
                    break
                move = evaluator.swap(best, out.oracle_id, in_id)
                if move is None or not evaluator.feasible(move, settings):
                    continue
                tried += 1
                if tried > opt.ls_max_pairs:
                    break
                report = evaluator.report(move)
                score = evaluator.score(move, report)
                if champion is None or score > champion[0]:
                    champion = (score, move, report)
                if score > best_score + jump:  # first improvement
                    accepted = (score, move, report)
                    break
            if accepted is not None or timed_out or tried > opt.ls_max_pairs:
                break
        choice = accepted or (
            champion if champion and champion[0] > best_score + opt.ls_epsilon else None
        )
        if choice is None:
            break
        best_score, best, best_report = choice
        say(f"local search #{iterations}: objective {best_score:.3f} ({tried} swaps tried)")
    if timed_out:
        say(f"local search stopped at the {opt.ls_time_limit_s:g} s limit")
    return SearchResult(best, best_report, iterations, start_score, best_score, timed_out)

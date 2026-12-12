"""Local search with the real metrics, refining the CP-SAT solution (docs/06 §5)."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from mtgtool.config import Config
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.assemble import FullReport, compute_full_report, sim_onboard
from mtgtool.metrics.castability import seen
from mtgtool.metrics.drivers import DriverRule
from mtgtool.metrics.lands import source_weight
from mtgtool.metrics.marginal import Marginal, marginal_values
from mtgtool.metrics.pillars import PILLAR_NAMES
from mtgtool.optimize.candidates import Candidate, Pool
from mtgtool.optimize.model import (
    GC_LIMIT_BRACKET_3,
    SCALE,
    Settings,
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


def objective(report: FullReport, changes: int, cfg: Config) -> float:
    """``power + w_pillars × Σ pillars − w_changes × changes`` (docs/06 §5)."""
    pillars = sum(report.pillars[p] for p in PILLAR_NAMES)
    return report.power_exact + cfg.opt.ls_w_pillars * pillars - cfg.opt.ls_w_changes * changes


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
    ) -> None:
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

    def feasible(self, sel: Selection, settings: Settings) -> bool:
        """Constraints (1)(2)(3)(5)(8)(9) of docs/06 §4 (the soft ones are the objective's job)."""
        cfg = self.cfg
        cards = [self.by_id[o].entry for o in sel.cards]
        if sum(sel.basics.values()) + len(sel.cards) != cfg.metrics.n_cards:  # (1)
            return False
        if self.cost(sel) > settings.budget_cents:  # (2)
            return False
        if any(c.locked and c.oracle_id not in sel.cards for c in self.pool.candidates):  # (3)
            return False
        lands = sum(sel.basics.values()) + sum(1 for e in cards if e.card.is_land)
        l_rec = self.base_report.base.lands.l_rec  # (5): same window as the model
        if not math.floor(l_rec) - 1 <= lands <= math.ceil(l_rec) + 1:
            return False
        for color, need in self.minimums.items():  # (8)
            total = SCALE * sel.basics.get(color, 0) + sum(
                round(SCALE * source_weight(e, cfg.metrics))
                for e in cards
                if color in e.card.produced_mana
            )
            if total < SCALE * need:
                return False
        return self._bracket_ok(cards, settings)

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
    """Best-swap hill climbing from the CP-SAT solution until no swap improves by ε."""
    cfg = evaluator.cfg
    opt = cfg.opt
    say = progress or (lambda _msg: None)
    best = start
    best_report = evaluator.report(best)
    best_score = objective(best_report, evaluator.changes(best), cfg)
    start_score = best_score
    locked = {c.oracle_id for c in evaluator.pool.candidates if c.locked}
    ranked = sorted(evaluator.pool.candidates, key=lambda c: (-c.value, c.oracle_id))
    basic_moves = [f"{BASIC_PREFIX}{b.color}" for b in evaluator.pool.basics]
    iterations = 0
    while iterations < opt.ls_max_iter:
        iterations += 1
        outs = [m for m in evaluator.marginals(best, best_report) if m.oracle_id not in locked]
        outs = outs[: opt.ls_out_candidates]  # least useful first (docs/04 §13 order)
        residual = settings.budget_cents - evaluator.cost(best)
        priciest = max(
            (
                evaluator.by_id[m.oracle_id].price_cents
                for m in outs
                if m.oracle_id in evaluator.by_id
            ),
            default=0,
        )
        pool_ins = [
            c.oracle_id
            for c in ranked
            if c.oracle_id not in best.cards and c.price_cents <= residual + priciest
        ]
        ins = pool_ins[: max(0, opt.ls_in_candidates - len(basic_moves))] + basic_moves
        champion: tuple[float, Selection, FullReport] | None = None
        tried = 0
        for out in outs:
            for in_id in ins:
                move = evaluator.swap(best, out.oracle_id, in_id)
                if move is None or not evaluator.feasible(move, settings):
                    continue
                tried += 1
                if tried > opt.ls_max_pairs:
                    break
                report = evaluator.report(move)
                score = objective(report, evaluator.changes(move), cfg)
                if champion is None or score > champion[0]:
                    champion = (score, move, report)
        if champion is None or champion[0] <= best_score + opt.ls_epsilon:
            break
        best_score, best, best_report = champion
        say(f"local search #{iterations}: objective {best_score:.3f} ({tried} swaps tried)")
    return SearchResult(best, best_report, iterations, start_score, best_score)

"""Deck goals: the metric registry and the score of a goal band (docs/04 §16). Pure.

A goal is a metric plus a band ``[lo, hi]`` (one end may be open). The user chooses goals and
playstyles; this module only reads and scores them (AGENTS.md rule 9).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from mtgtool.config import Config
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import nonland

if TYPE_CHECKING:
    from mtgtool.metrics.assemble import FullReport

MORE = "more"  # higher is better: above the band's max nothing is lost, nothing is gained
LESS = "less"  # lower is better: the max is a limit, below the min nothing is gained
BAND = "band"  # both sides are penalised

OK, OFF, UNKNOWN = "ok", "off", "unknown"  # the interface shows them blue, orange, grey
RAMP_ROLES = (Role.RAMP_ROCK, Role.RAMP_DORK, Role.RAMP_LAND)
COMMANDER_TURN = 4  # "commander in play by T4"
COMBO_TURN = 8  # "combo assembled by T8"


@dataclass(frozen=True, slots=True)
class GoalMetric:
    key: str
    label: str  # Italian name ("{commander}" is replaced by the commander's name in the interface)
    unit: str  # shown after the value ("%" means the value is a 0–1 probability shown as percent)
    direction: str  # MORE | LESS | BAND
    needs_sim: bool
    source: str  # where the value is read (documentation)

    @property
    def percent(self) -> bool:
        return self.unit == "%"


REGISTRY: dict[str, GoalMetric] = {
    m.key: m
    for m in (
        GoalMetric(
            "drain_per_turn",
            "Drain per turno",
            "PV a giro",
            MORE,
            False,
            "Stats.drain[drain_round]",
        ),
        GoalMetric(
            "commander_by_t4",
            "{commander} in campo entro T4",
            "%",
            MORE,
            True,
            "SimStats.commander_cast_turn[p_by_turn][4]",
        ),
        GoalMetric(
            "commander_turn_mean",
            "Turno medio del comandante",
            "turno",
            LESS,
            True,
            "SimStats.commander_cast_turn[mean]",
        ),
        GoalMetric(
            "combo_by_t8",
            "Combo assemblata entro T8",
            "%",
            MORE,
            True,
            "SimStats.p_combo_by_turn[8]",
        ),
        GoalMetric(
            "removal_count",
            "Rimozioni",
            "carte",
            MORE,
            False,
            "Stats.interaction[counts] REMOVAL + BOARD_WIPE",
        ),
        GoalMetric("draw_count", "Pescate", "carte", MORE, False, "non-lands with role DRAW"),
        GoalMetric(
            "ramp_count", "Ramp", "carte", MORE, False, "non-lands with RAMP_ROCK/DORK/LAND"
        ),
        GoalMetric("lands", "Terre", "carte", BAND, False, "Stats.lands[land_count]"),
        GoalMetric("avg_mv", "Costo medio", "", BAND, False, "Stats.curve[avg_mv]"),
        GoalMetric("price_total", "Prezzo totale", "€", LESS, False, "Stats.price_total_cents"),
        GoalMetric("bracket", "Bracket massimo", "", LESS, False, "Stats.bracket"),
    )
}


@dataclass(frozen=True, slots=True)
class Goal:
    """One goal of a deck: a metric of the registry and its band (``None`` = open end)."""

    metric: str
    lo: float | None = None
    hi: float | None = None


@dataclass(frozen=True, slots=True)
class GoalResult:
    metric: str
    value: float | None
    lo: float | None
    hi: float | None
    score: float | None  # None when the value cannot be computed
    state: str  # OK | OFF | UNKNOWN


class GoalError(ValueError):
    """A goal that does not make sense (unknown metric, no band, inverted band)."""


def check_goal(goal: Goal) -> Goal:
    """The goal itself, or :class:`GoalError` for an unknown metric, an empty or inverted band."""
    if goal.metric not in REGISTRY:
        raise GoalError(f"unknown metric {goal.metric!r} (known: {', '.join(REGISTRY)})")
    if goal.lo is None and goal.hi is None:
        raise GoalError(f"{goal.metric}: give at least a min or a max")
    if goal.lo is not None and goal.hi is not None and goal.lo > goal.hi:
        raise GoalError(f"{goal.metric}: min {goal.lo:g} is above max {goal.hi:g}")
    return goal


def to_shown(metric: str, value: float) -> float:
    """A stored value as the user reads it (probabilities in percent)."""
    return value * 100 if REGISTRY[metric].percent else value


def from_shown(metric: str, value: float) -> float:
    """What the user typed as a stored value (percent → probability)."""
    return value / 100 if REGISTRY[metric].percent else value


def goal_score(
    direction: str, value: float, lo: float | None, hi: float | None, width: float
) -> float:
    """Score of ``value`` against the band in ``[0, 1]`` (docs/04 §16.2)."""
    below = max(0.0, lo - value) if lo is not None else 0.0
    above = max(0.0, value - hi) if hi is not None else 0.0
    if direction == MORE:
        above = 0.0
    elif direction == LESS:
        below = 0.0
    return max(0.0, 1.0 - (below + above) / width)


def evaluate_goal(goal: Goal, values: Mapping[str, float | None], cfg: Config) -> GoalResult:
    value = values.get(goal.metric)
    if value is None:
        return GoalResult(goal.metric, None, goal.lo, goal.hi, None, UNKNOWN)
    metric = REGISTRY[goal.metric]
    score = goal_score(metric.direction, value, goal.lo, goal.hi, cfg.goals.reference[goal.metric])
    return GoalResult(goal.metric, value, goal.lo, goal.hi, score, OK if score >= 1.0 else OFF)


def total_score(goals: Sequence[Goal], values: Mapping[str, float | None], cfg: Config) -> float:
    """Σ of the scores of the computable goals (the optimizer's goal term, doc 06 §8.3)."""
    return sum(r.score for g in goals if (r := evaluate_goal(g, values, cfg)).score is not None)


# ------------------------------------------------------------------ the values of a deck
def _by_turn(table: Mapping[Any, float] | None, turn: int) -> float | None:
    """A ``{turn: value}`` table whose keys are ints (live) or strings (stored JSON)."""
    if not table:
        return None
    value = table.get(turn, table.get(str(turn)))
    return None if value is None else float(value)


def _role_count(entries: Sequence[DeckEntry], roles: Sequence[Role]) -> int:
    return sum(e.qty for e in nonland(entries) if any(e.intensity(r) > 0 for r in roles))


def _values(
    entries: Sequence[DeckEntry],
    *,
    drain: float | None,
    removal: int,
    lands: float,
    avg_mv: float,
    price_cents: int,
    bracket: int,
    commander: Mapping[str, Any] | None,
    combo: Mapping[Any, float] | None,
) -> dict[str, float | None]:
    mean = commander.get("mean") if commander else None
    return {
        "drain_per_turn": drain,
        "commander_by_t4": _by_turn(
            commander.get("p_by_turn") if commander else None, COMMANDER_TURN
        ),
        "commander_turn_mean": None if mean is None else float(mean),
        "combo_by_t8": _by_turn(combo, COMBO_TURN),
        "removal_count": float(removal),
        "draw_count": float(_role_count(entries, (Role.DRAW,))),
        "ramp_count": float(_role_count(entries, RAMP_ROLES)),
        "lands": float(lands),
        "avg_mv": float(avg_mv),
        "price_total": price_cents / 100,
        "bracket": float(bracket),
    }


def values_from_report(
    report: FullReport, entries: Sequence[DeckEntry], cfg: Config
) -> dict[str, float | None]:
    """Metric values of a live report (the optimizer's local search)."""
    counts = report.base.interaction.counts
    sim = report.sim
    return _values(
        entries,
        drain=_by_turn(report.drain.drain_round, cfg.metrics.drain_score_turn),
        removal=counts.get(str(Role.REMOVAL), 0) + counts.get(str(Role.BOARD_WIPE), 0),
        lands=report.base.lands.land_count,
        avg_mv=report.base.curve.avg_mv,
        price_cents=report.base.price_total_cents,
        bracket=report.bracket,
        commander=sim.commander_cast_turn if sim else None,
        combo=sim.p_combo_by_turn if sim else None,
    )


def values_from_payload(
    payload: Mapping[str, Any], entries: Sequence[DeckEntry], cfg: Config
) -> dict[str, float | None]:
    """Metric values of stored stats (``Stats`` as JSON plus ``sim``)."""
    counts = payload["interaction"]["counts"]
    sim = payload.get("sim")
    return _values(
        entries,
        drain=_by_turn(payload["drain"]["drain_round"], cfg.metrics.drain_score_turn),
        removal=int(counts.get(str(Role.REMOVAL), 0)) + int(counts.get(str(Role.BOARD_WIPE), 0)),
        lands=payload["lands"]["land_count"],
        avg_mv=payload["curve"]["avg_mv"],
        price_cents=int(payload["price_total_cents"]),
        bracket=int(payload["bracket"]),
        commander=sim.get("commander_cast_turn") if sim else None,
        combo=sim.get("p_combo_by_turn") if sim else None,
    )

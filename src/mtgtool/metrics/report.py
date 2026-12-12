"""Base report (docs/07 §7, partial) and metric deltas (docs/04 §14). Pure computation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.domain.models import DeckEntry
from mtgtool.metrics.castability import CastabilityStats, compute_castability
from mtgtool.metrics.common import commander_identity, commanders
from mtgtool.metrics.curve import CurveStats, compute_curve
from mtgtool.metrics.interaction import InteractionStats, compute_interaction
from mtgtool.metrics.lands import LandStats, compute_lands
from mtgtool.metrics.roles import RoleCount, ramp_total, role_table
from mtgtool.metrics.tutors import TutorStats, compute_tutors

ALGO_VERSION = "metrics-base-1.0"


@dataclass(frozen=True, slots=True)
class BaseStats:
    """Statistics available without EDHREC, combos or simulation (phase B)."""

    algo_version: str
    commanders: tuple[str, ...]
    identity: tuple[str, ...]
    curve: CurveStats
    lands: LandStats
    castability: CastabilityStats
    tutors: TutorStats
    interaction: InteractionStats
    roles: dict[str, RoleCount]
    ramp: RoleCount
    game_changers: tuple[str, ...]
    price_total_cents: int
    price_missing: tuple[str, ...]


def compute_base_stats(
    entries: Sequence[DeckEntry], prices: Mapping[str, int | None], cfg: Config
) -> BaseStats:
    """All phase-B metrics for a deck. ``prices`` maps oracle_id → cents (``None`` = unknown)."""
    curve = compute_curve(entries, cfg.metrics)
    lands = compute_lands(entries, curve.avg_mv, cfg.metrics)
    cast = compute_castability(entries, lands, cfg.metrics)
    table = role_table(entries, cast.by_card, cfg.metrics.cast_exp)
    played = [e for e in entries if e.board != "maybe"]
    total = sum(e.qty * (prices.get(e.card.oracle_id) or 0) for e in played)
    missing = tuple(sorted(e.card.name for e in played if prices.get(e.card.oracle_id) is None))
    return BaseStats(
        algo_version=ALGO_VERSION,
        commanders=tuple(e.card.name for e in commanders(entries)),
        identity=commander_identity(entries),
        curve=curve,
        lands=lands,
        castability=cast,
        tutors=compute_tutors(entries, cfg.metrics),
        interaction=compute_interaction(entries, cast.by_card),
        roles=table,
        ramp=ramp_total(table, cfg.pillars.efficiency.ritual_weight),
        game_changers=tuple(sorted(e.card.name for e in played if e.card.is_game_changer)),
        price_total_cents=total,
        price_missing=missing,
    )


def recommended_quota(role: str, cfg: Config) -> tuple[float, float] | None:
    """Quota ``(min, max)`` from ``[opt.quota]`` (doc 06 §4 (6)); ``"RAMP"`` is the total."""
    if role.startswith("RAMP_"):
        return None  # the quota applies to the RAMP total (`recommended_quota("RAMP")`)
    return cfg.opt.quota.get(role)


@dataclass(frozen=True, slots=True)
class MetricDelta:
    name: str
    old: float
    new: float
    delta: float
    arrow: str  # "↑" "↓" "="
    good: bool | None  # None when the direction has no good/bad reading


# metric → (getter, higher_is_better, threshold key in [report.thresholds])
def _metrics(s: BaseStats) -> dict[str, tuple[float, bool | None, str]]:
    return {
        "avg_mv": (s.curve.avg_mv, False, "avg_mv"),
        "land_count": (s.lands.land_count, None, "other"),
        "castability_mean": (s.castability.castability_mean, True, "castability_mean"),
        "ramp_eff": (s.ramp.eff, True, "other"),
        "tutor_count": (float(s.tutors.tutor_count), True, "other"),
        "removal_eff": (s.interaction.effective.get("REMOVAL", 0.0), True, "other"),
        "board_wipe_eff": (s.interaction.effective.get("BOARD_WIPE", 0.0), True, "other"),
        "counter_eff": (s.interaction.effective.get("COUNTER", 0.0), True, "other"),
        "instant_ratio": (s.interaction.instant_ratio, True, "other"),
        "price_eur": (s.price_total_cents / 100, False, "price_cents"),
    }


def metric_deltas(old: BaseStats, new: BaseStats, cfg: Config) -> list[MetricDelta]:
    """``new − old`` per metric with direction arrow (docs/04 §14)."""
    thresholds = cfg.report.thresholds
    a, b = _metrics(old), _metrics(new)
    result: list[MetricDelta] = []
    for name, (new_value, higher_is_better, key) in b.items():
        old_value = a[name][0]
        delta = new_value - old_value
        limit = float(getattr(thresholds, key))
        if key == "price_cents":
            limit /= 100  # threshold is in cents, the metric in euro
        arrow = "↑" if delta > limit else "↓" if delta < -limit else "="
        good = (
            None if higher_is_better is None or arrow == "=" else (arrow == "↑") == higher_is_better
        )
        result.append(MetricDelta(name, old_value, new_value, delta, arrow, good))
    return result

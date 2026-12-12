"""Power level from pillars, drivers, caps and floors (docs/04 §10). Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.domain.models import Driver
from mtgtool.metrics.common import clamp
from mtgtool.metrics.drivers import DriverRule, evaluate


@dataclass(frozen=True, slots=True)
class PowerResult:
    power_base: float
    power: float
    drivers: tuple[Driver, ...]
    power_exact: float = 0.0  # before rounding (marginal values need the unrounded score)


def power_base(pillars: Mapping[str, float], cfg: Config) -> float:
    """``10 × Σ w_p × pillar_p / 100`` with weights from ``[power.weights]``."""
    w = cfg.power.weights
    return (
        10.0
        * (
            w.consistency * pillars["Consistency"]
            + w.efficiency * pillars["Efficiency"]
            + w.interaction * pillars["Interaction"]
            + w.win * pillars["Win"]
        )
        / 100.0
    )


def _severity(magnitude: float, cfg: Config) -> str:
    if magnitude >= cfg.power.severity.major:
        return "Major"
    return "Notable" if magnitude >= cfg.power.severity.notable else "Minor"


def compute_power(
    pillars: Mapping[str, float],
    rules: Sequence[DriverRule],
    metrics: Mapping[str, float],
    card_lists: Mapping[str, Sequence[str]],
    cfg: Config,
) -> PowerResult:
    """Boosts/penalties first (``clamp``), then floors, then caps; rounded to 1 decimal."""
    base = power_base(pillars, cfg)
    active = [r for r in rules if evaluate(r.condition, metrics)]
    values = {r.code: float(evaluate(r.value, metrics)) for r in active}
    lo, hi = cfg.power.min, cfg.power.max
    delta_sum = sum(values[r.code] for r in active if r.kind in ("boost", "penalty"))
    power = clamp(base + delta_sum, lo, hi)
    applied: dict[str, float] = {
        r.code: values[r.code] for r in active if r.kind in ("boost", "penalty")
    }
    for kind in ("floor", "cap"):  # floors first, then caps
        for r in active:
            if r.kind != kind:
                continue
            new = max(power, values[r.code]) if kind == "floor" else min(power, values[r.code])
            applied[r.code] = new - power
            power = new
    drivers = tuple(
        Driver(
            code=r.code,
            label_it=r.label_it,
            kind=r.kind,  # type: ignore[arg-type]
            value=values[r.code],
            applied_delta=applied[r.code],
            severity=_severity(abs(applied[r.code]), cfg),  # type: ignore[arg-type]
            cards=tuple(card_lists.get(r.cards, ())),
        )
        for r in active
    )
    return PowerResult(
        round(base, cfg.power.decimals), round(power, cfg.power.decimals), drivers, power
    )

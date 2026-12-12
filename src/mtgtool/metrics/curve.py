"""Mana curve (docs/04 §1). Pure."""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.config import Metrics
from mtgtool.domain.models import DeckEntry
from mtgtool.metrics.common import nonland


@dataclass(frozen=True, slots=True)
class CurveStats:
    avg_mv: float
    median_mv: float
    histogram: tuple[int, ...]  # index 0..hist_max_bucket (last bucket = "N+")
    peak_mv: int
    cheap_count: int
    top_end_count: int
    curve_label: str  # "bassa" | "bilanciata" | "alta"


def compute_curve(entries: Sequence[DeckEntry], cfg: Metrics) -> CurveStats:
    """Curve statistics over the non-land main cards, with multiplicity."""
    values: list[float] = []
    for e in nonland(entries):
        values.extend([e.card.cmc] * e.qty)
    buckets = [0] * (cfg.hist_max_bucket + 1)
    for v in values:
        buckets[min(int(v), cfg.hist_max_bucket)] += 1
    if not values:
        return CurveStats(0.0, 0.0, tuple(buckets), 0, 0, 0, "bassa")
    avg = sum(values) / len(values)
    peak = max(range(len(buckets)), key=lambda i: (buckets[i], -i))
    if avg < cfg.curve_low_avg:
        label = "bassa"
    elif avg < cfg.curve_mid_avg:
        label = "bilanciata"
    else:
        label = "alta"
    return CurveStats(
        avg_mv=avg,
        median_mv=float(statistics.median(values)),
        histogram=tuple(buckets),
        peak_mv=peak,
        cheap_count=sum(1 for v in values if v <= cfg.curve_cheap_max),
        top_end_count=sum(1 for v in values if v >= cfg.curve_top_end_min),
        curve_label=label,
    )

"""Tutors (docs/04 §4). Pure."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.config import Metrics
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import main_entries


@dataclass(frozen=True, slots=True)
class TutorStats:
    tutor_count: int
    tutor_eff: float  # Σ intensity
    tutor_quality: float  # 0-20 scale
    tutors: tuple[tuple[str, float, float, float], ...]  # (name, intensity, scope, dest)


def compute_tutors(entries: Sequence[DeckEntry], cfg: Metrics) -> TutorStats:
    cards = [e for e in main_entries(entries) if e.intensity(Role.TUTOR) > 0]
    intensities = [e.intensity(Role.TUTOR) for e in cards for _ in range(e.qty)]
    eff = sum(intensities)
    mean = eff / len(intensities) if intensities else 0.0
    listing = sorted(
        (
            (
                e.card.name,
                e.intensity(Role.TUTOR),
                e.feature("tutor_scope"),
                e.feature("tutor_dest"),
            )
            for e in cards
        ),
        key=lambda t: (-t[1], t[0]),
    )
    return TutorStats(
        tutor_count=sum(e.qty for e in cards),
        tutor_eff=eff,
        tutor_quality=cfg.tutor_quality_scale * mean,
        tutors=tuple(listing),
    )

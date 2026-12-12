"""Interaction counts and timing (docs/04 §5). Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import INTERACTION_ROLES, has_any_role, nonland

REPORTED_ROLES = (
    Role.REMOVAL,
    Role.BOARD_WIPE,
    Role.COUNTER,
    Role.PROTECTION,
    Role.GRAVEYARD_HATE,
)


@dataclass(frozen=True, slots=True)
class InteractionStats:
    counts: dict[str, int]
    effective: dict[str, float]  # Σ qty × intensity
    instant_ratio: float


def compute_interaction(
    entries: Sequence[DeckEntry], cast_by_card: Mapping[str, float] | None = None
) -> InteractionStats:
    """Counts and intensity sums per interaction role, plus the instant-speed share.

    ``instant_ratio`` = instant-speed interaction cards / interaction cards (see OPEN_QUESTIONS).
    """
    del cast_by_card  # castability weighting happens in the pillars (task C6)
    nl = nonland(entries)
    counts = {str(r): sum(e.qty for e in nl if e.intensity(r) > 0) for r in REPORTED_ROLES}
    effective = {str(r): sum(e.qty * e.intensity(r) for e in nl) for r in REPORTED_ROLES}
    interactive = [e for e in nl if has_any_role(e, INTERACTION_ROLES)]
    total = sum(e.qty for e in interactive)
    fast = sum(e.qty for e in interactive if e.feature("is_instant_speed") > 0)
    return InteractionStats(counts, effective, fast / total if total else 0.0)

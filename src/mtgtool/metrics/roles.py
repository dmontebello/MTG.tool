"""Role table: count and castability-weighted effective count (docs/04 §9 ``eff``). Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import RAMP_ROLES, main_entries


@dataclass(frozen=True, slots=True)
class RoleCount:
    count: int
    eff: float


def role_table(
    entries: Sequence[DeckEntry], cast_by_card: Mapping[str, float], cast_exp: float
) -> dict[str, RoleCount]:
    """``eff(r) = Σ qty × int(c,r) × castability(c)^cast_exp`` (lands have castability 1)."""
    table: dict[str, RoleCount] = {}
    for e in main_entries(entries):
        cast = 1.0 if e.card.is_land else cast_by_card.get(e.card.oracle_id, 1.0)
        for role, intensity in e.roles.items():
            prev = table.get(role, RoleCount(0, 0.0))
            table[role] = RoleCount(
                prev.count + e.qty, prev.eff + e.qty * intensity * cast**cast_exp
            )
    return table


def ramp_total(table: Mapping[str, RoleCount], ritual_weight: float) -> RoleCount:
    """``eff(RAMP)`` = ROCK + DORK + LAND + ritual_weight × RITUAL (docs/04 §9)."""
    count = 0
    eff = 0.0
    for role in RAMP_ROLES:
        rc = table.get(str(role), RoleCount(0, 0.0))
        count += rc.count
        eff += rc.eff * (ritual_weight if role == Role.RAMP_RITUAL else 1.0)
    return RoleCount(count, eff)

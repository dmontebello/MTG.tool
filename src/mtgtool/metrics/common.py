"""Helpers shared by the metric modules. Pure."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from mtgtool.domain.models import DeckEntry, Role

RAMP_ROLES = (Role.RAMP_ROCK, Role.RAMP_DORK, Role.RAMP_LAND, Role.RAMP_RITUAL)
INTERACTION_ROLES = (Role.REMOVAL, Role.BOARD_WIPE, Role.COUNTER, Role.PROTECTION)
COLOR_ORDER = ("W", "U", "B", "R", "G")


def main_entries(entries: Iterable[DeckEntry]) -> list[DeckEntry]:
    """Main board rows (the 99 cards ``D``; the commander is excluded)."""
    return [e for e in entries if e.board == "main"]


def nonland(entries: Iterable[DeckEntry]) -> list[DeckEntry]:
    """``NL``: non-land cards of the main board."""
    return [e for e in main_entries(entries) if not e.card.is_land]


def commanders(entries: Iterable[DeckEntry]) -> list[DeckEntry]:
    return [e for e in entries if e.board == "commander"]


def commander_identity(entries: Sequence[DeckEntry]) -> tuple[str, ...]:
    """Union of the commanders' colour identity in WUBRG order."""
    found = {c for e in commanders(entries) for c in e.card.color_identity}
    return tuple(c for c in COLOR_ORDER if c in found)


def count(entries: Iterable[DeckEntry]) -> int:
    return sum(e.qty for e in entries)


def has_any_role(entry: DeckEntry, roles: Iterable[Role | str]) -> bool:
    return any(entry.intensity(r) > 0 for r in roles)


def round_half_up(value: float) -> int:
    """Deterministic ``round`` (Python's built-in rounds half to even)."""
    return math.floor(value + 0.5)


def has_land_face(entry: DeckEntry) -> bool:
    """Modal/transform card whose non-front face is a land (MDFC with a land side)."""
    faces = entry.card.type_line.split(" // ")
    return not entry.card.is_land and any("Land" in f for f in faces[1:])


def sat(n: float, k: float) -> float:
    """Saturation with diminishing returns: ``1 - exp(-n / k)`` (docs/04 intro)."""
    return 1.0 - math.exp(-max(0.0, n) / k)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))

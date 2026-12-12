"""Lands and colour sources (docs/04 §2). Pure."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.config import Metrics
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import (
    RAMP_ROLES,
    commander_identity,
    has_land_face,
    main_entries,
    nonland,
)

_CHEAP_RAMP_DRAW = (Role.RAMP_ROCK, Role.RAMP_DORK, Role.RAMP_LAND, Role.DRAW)


@dataclass(frozen=True, slots=True)
class LandStats:
    land_count: float  # MDFC land faces count `mdfc_land_weight`
    basic_count: int
    nonbasic_count: int
    tapped_land_count: int
    multicolor_land_count: int
    utility_land_count: int
    sources: dict[str, float]  # colour -> weighted number of sources
    cheap_ramp_draw: int
    l_rec: float  # recommended land count (Karsten, 99 cards)
    land_delta: float  # land_count - l_rec
    n_cheap_ramp: int  # RAMP_* cards with cmc <= cheap_cmc


def _source_weight(e: DeckEntry, cfg: Metrics) -> float:
    if e.card.is_land:
        return 1.0
    if e.intensity(Role.RAMP_ROCK) > 0:
        return cfg.rock_src_weight if e.card.cmc <= cfg.cheap_cmc else cfg.rock_src_weight_hi
    if e.intensity(Role.RAMP_DORK) > 0:
        return cfg.dork_src_weight
    return 0.0


def compute_lands(entries: Sequence[DeckEntry], avg_mv: float, cfg: Metrics) -> LandStats:
    """Land counts, coloured sources per commander colour, recommended land count."""
    main = main_entries(entries)
    lands = [e for e in main if e.card.is_land]
    land_count = float(sum(e.qty for e in lands))
    land_count += cfg.mdfc_land_weight * sum(e.qty for e in main if has_land_face(e))
    nonbasic = [e for e in lands if not e.card.is_basic]
    sources: dict[str, float] = {}
    for col in commander_identity(entries):
        sources[col] = sum(
            e.qty * _source_weight(e, cfg) for e in main if col in e.card.produced_mana
        )
    cheap = [e for e in nonland(entries) if e.card.cmc <= cfg.cheap_cmc]
    cheap_ramp_draw = sum(e.qty for e in cheap if any(e.intensity(r) > 0 for r in _CHEAP_RAMP_DRAW))
    n_cheap_ramp = sum(e.qty for e in cheap if any(e.intensity(r) > 0 for r in RAMP_ROLES))
    l_rec = round(
        cfg.karsten_base + cfg.karsten_per_mv * avg_mv - cfg.karsten_per_cheap * cheap_ramp_draw, 1
    )
    return LandStats(
        land_count=land_count,
        basic_count=sum(e.qty for e in lands if e.card.is_basic),
        nonbasic_count=sum(e.qty for e in nonbasic),
        tapped_land_count=sum(e.qty for e in lands if e.feature("enters_tapped") > 0),
        multicolor_land_count=sum(e.qty for e in lands if e.feature("land_colors") >= 2),
        utility_land_count=sum(
            e.qty for e in nonbasic if any(r != str(Role.LAND) for r in e.roles)
        ),
        sources=sources,
        cheap_ramp_draw=cheap_ramp_draw,
        l_rec=l_rec,
        land_delta=round(land_count - l_rec, 1),
        n_cheap_ramp=n_cheap_ramp,
    )

"""Hypergeometric castability (docs/04 §3). Pure, exact (``math.comb``)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Metrics
from mtgtool.domain.models import Card, DeckEntry
from mtgtool.domain.parsing import parse_mana_cost, resolve_pips
from mtgtool.metrics.common import (
    COLOR_ORDER,
    commander_identity,
    commanders,
    nonland,
    round_half_up,
)
from mtgtool.metrics.lands import LandStats

MAX_PIPS_TABLE = 3


def seen(turn: int, cfg: Metrics) -> int:
    """Cards seen by turn ``t``: ``7 + t - 1 + draw_on_turn_one``."""
    return 7 + turn - 1 + cfg.draw_on_turn_one


def p_atleast(k: int, successes: int, population: int, draws: int) -> float:
    """P(at least ``k`` of ``successes`` in ``draws`` cards from ``population``)."""
    if k <= 0:
        return 1.0
    draws = min(draws, population)
    successes = min(successes, population)
    if successes < k or draws < k:
        return 0.0
    total = math.comb(population, draws)
    ways = sum(
        math.comb(successes, i) * math.comb(population - successes, draws - i)
        for i in range(k, min(successes, draws) + 1)
    )
    return ways / total


@dataclass(frozen=True, slots=True)
class CastabilityStats:
    castability_mean: float
    commander_on_curve: float | None
    by_card: dict[str, float]  # oracle_id -> castability (non-lands)
    least_castable: tuple[tuple[str, float], ...]  # (name, castability), worst first
    recommended_sources: dict[str, dict[int, int]]  # colour -> {pips: min sources}
    n_cheap_ramp: int
    land_slots: int  # round(land_count + ramp_as_mana * n_cheap_ramp)


def card_castability(
    card: Card,
    sources: Mapping[str, float],
    mana_sources: int,
    cfg: Metrics,
) -> float:
    """``P_col × P_mana`` for one card; free spells are always castable."""
    if card.cmc <= 0:
        return 1.0
    turn = max(1, math.ceil(card.cmc))
    draws = seen(turn, cfg)
    cost = parse_mana_cost(card.mana_cost)
    needs = resolve_pips(cost, sources)
    p_col = 1.0
    for col, pips in needs.items():
        p_col *= p_atleast(
            math.ceil(pips), round_half_up(sources.get(col, 0.0)), cfg.n_cards, draws
        )
    p_mana = p_atleast(math.ceil(card.cmc), mana_sources, cfg.n_cards, draws)
    return p_col * p_mana


def recommended_sources(colors: Sequence[str], cfg: Metrics) -> dict[str, dict[int, int]]:
    """Minimum sources K per colour/pips with ``P ≥ color_target`` at turn ``pips + 1``."""
    table: dict[str, dict[int, int]] = {}
    for col in colors:
        table[col] = {}
        for pips in range(1, MAX_PIPS_TABLE + 1):
            draws = seen(pips + 1, cfg)
            needed = next(
                (
                    k
                    for k in range(cfg.n_cards + 1)
                    if p_atleast(pips, k, cfg.n_cards, draws) >= cfg.color_target
                ),
                cfg.n_cards,
            )
            table[col][pips] = needed
    return table


def compute_castability(
    entries: Sequence[DeckEntry], lands: LandStats, cfg: Metrics, *, worst: int = 5
) -> CastabilityStats:
    """Per-card castability, weighted mean, commander on curve, source table."""
    mana_sources = round_half_up(lands.land_count + cfg.ramp_as_mana * lands.n_cheap_ramp)
    by_card: dict[str, float] = {}
    weighted = 0.0
    weights = 0.0
    default_w = cfg.cast_weight_by_role.get("default", 1.0)
    names: dict[str, str] = {}
    for e in nonland(entries):
        value = card_castability(e.card, lands.sources, mana_sources, cfg)
        by_card[e.card.oracle_id] = value
        names[e.card.oracle_id] = e.card.name
        w = max((cfg.cast_weight_by_role.get(r, default_w) for r in e.roles), default=default_w)
        weighted += w * e.qty * value
        weights += w * e.qty
    cmdrs = commanders(entries)
    on_curve = (
        sum(card_castability(c.card, lands.sources, mana_sources, cfg) for c in cmdrs) / len(cmdrs)
        if cmdrs
        else None
    )
    ordered = sorted(by_card.items(), key=lambda kv: (kv[1], names[kv[0]]))
    return CastabilityStats(
        castability_mean=weighted / weights if weights else 0.0,
        commander_on_curve=on_curve,
        by_card=by_card,
        least_castable=tuple((names[o], v) for o, v in ordered[:worst]),
        recommended_sources=recommended_sources(
            [c for c in COLOR_ORDER if c in commander_identity(entries)], cfg
        ),
        n_cheap_ramp=lands.n_cheap_ramp,
        land_slots=mana_sources,
    )

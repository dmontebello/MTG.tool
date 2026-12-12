"""The four pillars: Consistency, Efficiency, Interaction, Win (docs/04 §9). Pure."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.metrics.castability import p_atleast, seen
from mtgtool.metrics.common import clamp, round_half_up, sat
from mtgtool.metrics.roles import RoleCount

PILLAR_NAMES = ("Consistency", "Efficiency", "Interaction", "Win")


@dataclass(frozen=True, slots=True)
class PillarInputs:
    """Everything the pillar formulas read (already computed by the other metric modules)."""

    land_count: float
    l_rec: float
    tapped_land_count: float
    avg_mv: float
    castability_mean: float
    instant_ratio: float
    tutor_eff: float
    roles: Mapping[str, RoleCount]  # castability-weighted eff per role
    ramp_eff: float
    n_on_theme: float
    combo_access: float
    drain_score: float
    synergy_score: float  # 0-100
    keep_rate: float | None = None  # simulation (task D2); None → ``no_sim_keep_rate``
    land_drops: float | None = None  # P(4 land drops by T4); None → analytic estimate


def _eff(inputs: PillarInputs, role: str) -> float:
    rc = inputs.roles.get(role)
    return rc.eff if rc else 0.0


def compute_pillars(inputs: PillarInputs, cfg: Config) -> dict[str, float]:
    """Pillar scores in 0-100 (100 = reference "very good")."""
    m = cfg.metrics
    p = cfg.pillars
    keep = m.no_sim_keep_rate if inputs.keep_rate is None else inputs.keep_rate
    drops = (
        p_atleast(4, round_half_up(inputs.land_count), m.n_cards, seen(4, m))
        if inputs.land_drops is None
        else inputs.land_drops
    )

    c = p.consistency
    land_ok = clamp(1.0 - abs(inputs.land_count - inputs.l_rec) / c.land_ok_range, 0.0, 1.0)
    theme_red = sat(inputs.n_on_theme, m.theme_red_k)
    consistency = 100.0 * (
        c.w_tutor * sat(inputs.tutor_eff, c.tutor_k)
        + c.w_draw * sat(_eff(inputs, "DRAW"), c.draw_k)
        + c.w_land_ok * land_ok
        + c.w_keep_rate * keep
        + c.w_land_drops * drops
        + c.w_theme * theme_red
    )

    e = p.efficiency
    curve_score = clamp((e.curve_ref_avg - inputs.avg_mv) / e.curve_ref_span, 0.0, 1.0)
    tapped_pen = 1.0 - e.tapped_penalty * inputs.tapped_land_count / max(1.0, inputs.land_count)
    efficiency = 100.0 * (
        e.w_curve * curve_score * tapped_pen
        + e.w_ramp * sat(inputs.ramp_eff, e.ramp_k)
        + e.w_fast_mana * sat(_eff(inputs, "FAST_MANA"), e.fast_mana_k)
        + e.w_castability * inputs.castability_mean
    )

    i = p.interaction
    interaction = 100.0 * (
        i.w_removal * sat(_eff(inputs, "REMOVAL"), i.removal_k)
        + i.w_wipe * sat(_eff(inputs, "BOARD_WIPE"), i.wipe_k)
        + i.w_counter * sat(_eff(inputs, "COUNTER"), i.counter_k)
        + i.w_protection * sat(_eff(inputs, "PROTECTION"), i.protection_k)
        + i.w_instant * inputs.instant_ratio
    )

    w = p.win
    win = 100.0 * (
        w.w_combo * inputs.combo_access
        + w.w_finisher * sat(_eff(inputs, "FINISHER"), w.finisher_k)
        + w.w_drain * inputs.drain_score
        + w.w_synergy * inputs.synergy_score / 100.0
    )
    return {
        "Consistency": consistency,
        "Efficiency": efficiency,
        "Interaction": interaction,
        "Win": win,
    }

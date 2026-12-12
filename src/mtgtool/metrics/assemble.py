"""Assemble every metric into one report (docs/04 §12). Pure given the loaded inputs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.classify.theme import ThemeResult
from mtgtool.config import Config
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.domain.models import DeckEntry, Driver, Role, SimStats
from mtgtool.metrics.bracket import estimate_bracket
from mtgtool.metrics.combos import CombosStats, apply_combo_finishers, compute_combos
from mtgtool.metrics.common import has_any_role, main_entries
from mtgtool.metrics.drain import DrainStats, Onboard, compute_drain
from mtgtool.metrics.drivers import DriverRule
from mtgtool.metrics.pillars import PillarInputs, compute_pillars
from mtgtool.metrics.power import compute_power
from mtgtool.metrics.report import BaseStats, compute_base_stats
from mtgtool.metrics.synergy import SynergyStats, compute_synergy

ALGO_VERSION = "metrics-1.1"
NOSIM_SUFFIX = "-nosim"  # stats computed without the simulation are cached apart


@dataclass(frozen=True, slots=True)
class FullReport:
    """All deck metrics (without simulation)."""

    algo_version: str
    base: BaseStats
    theme: ThemeResult
    synergy: SynergyStats
    combos: CombosStats
    drain: DrainStats
    pillars: dict[str, float]
    power_base: float
    power: float
    drivers: tuple[Driver, ...]
    bracket: int
    spellbook_tag: str | None  # Spellbook's own bracket tag (E/C/O/P/S/R), if fetched
    sim: SimStats | None = None
    power_exact: float = 0.0


def sim_onboard(sim: SimStats) -> Onboard:
    """``onboard(c,T)`` from the simulation (turns beyond the simulated horizon use the last)."""
    last = max(next(iter(sim.onboard.values()), {1: 0.0}))

    def onboard(oracle_id: str, turn: int) -> float:
        return sim.onboard.get(oracle_id, {}).get(min(turn, last), 0.0)

    return onboard


def _count(entries: Sequence[DeckEntry], role: Role) -> int:
    return sum(e.qty for e in main_entries(entries) if e.intensity(role) > 0)


def card_lists(
    entries: Sequence[DeckEntry], base: BaseStats, synergy: SynergyStats, combos: CombosStats
) -> dict[str, tuple[str, ...]]:
    """Named card lists that drivers can show (``cards = "..."`` in drivers.toml)."""
    main = main_entries(entries)
    interaction = (Role.REMOVAL, Role.BOARD_WIPE)
    return {
        "game_changers": base.game_changers,
        "fast_mana": tuple(sorted(e.card.name for e in main if e.intensity(Role.FAST_MANA) > 0)),
        "tutors": tuple(t[0] for t in base.tutors.tutors),
        "two_card_pieces": combos.two_card_pieces,
        "least_castable": tuple(n for n, _ in base.castability.least_castable),
        "interaction": tuple(sorted(e.card.name for e in main if has_any_role(e, interaction))),
        "hubs": tuple(n for n, _ in synergy.hubs),
    }


def compute_full_report(
    entries: Sequence[DeckEntry],
    prices: Mapping[str, int | None],
    cfg: Config,
    *,
    complete: Sequence[ComboInfo],
    near: Sequence[ComboInfo],
    edhrec: Mapping[str, tuple[float, float]],
    theme: ThemeResult,
    rules: Sequence[DriverRule],
    spellbook_tag: str | None = None,
    onboard: Onboard | None = None,
    sim: SimStats | None = None,
    piece_prices: Mapping[str, int | None] | None = None,
) -> FullReport:
    """Pillars, power, drivers, bracket, drain, synergy and combos for one deck."""
    entries = apply_combo_finishers(entries, complete)
    base = compute_base_stats(entries, prices, cfg)
    syn = compute_synergy(entries, edhrec, cfg.metrics)
    combos = compute_combos(complete, near, base.tutors.tutor_eff, cfg, piece_prices)
    if onboard is None and sim is not None:
        onboard = sim_onboard(sim)
    drain = compute_drain(entries, base.castability.by_card, cfg, onboard)
    pillars = compute_pillars(
        PillarInputs(
            land_count=base.lands.land_count,
            l_rec=base.lands.l_rec,
            tapped_land_count=base.lands.tapped_land_count,
            avg_mv=base.curve.avg_mv,
            castability_mean=base.castability.castability_mean,
            instant_ratio=base.interaction.instant_ratio,
            tutor_eff=base.tutors.tutor_eff,
            roles=base.roles,
            ramp_eff=base.ramp.eff,
            n_on_theme=theme.n_on_theme,
            combo_access=combos.combo_access,
            drain_score=drain.drain_score,
            synergy_score=syn.synergy_score,
            keep_rate=sim.keep7_rate if sim else None,
            land_drops=sim.p_land_drops_t4 if sim else None,
        ),
        cfg,
    )
    played = [e for e in entries if e.board != "maybe"]
    gc_count = sum(e.qty for e in played if e.card.is_game_changer)
    fast_mana = _count(entries, Role.FAST_MANA)
    roles = base.roles
    metrics: dict[str, float] = {
        "gc_count": float(gc_count),
        "fast_mana_count": float(fast_mana),
        "tutor_count": float(base.tutors.tutor_count),
        "two_card_combos": float(combos.two_card_combos),
        "early_two_card": float(combos.early_two_card),
        "combo_score": combos.combo_score,
        "avg_mv": base.curve.avg_mv,
        "ramp_eff": base.ramp.eff,
        "synergy_score": syn.synergy_score,
        "land_delta": base.lands.land_delta,
        "castability_mean": base.castability.castability_mean,
        "removal_eff": roles["REMOVAL"].eff if "REMOVAL" in roles else 0.0,
        "wipe_eff": roles["BOARD_WIPE"].eff if "BOARD_WIPE" in roles else 0.0,
        "finisher_eff": roles["FINISHER"].eff if "FINISHER" in roles else 0.0,
        "drain_score": drain.drain_score,
        "consistency": pillars["Consistency"],
        "efficiency": pillars["Efficiency"],
        "interaction": pillars["Interaction"],
        "win": pillars["Win"],
    }
    power = compute_power(pillars, rules, metrics, card_lists(entries, base, syn, combos), cfg)
    bracket = estimate_bracket(
        gc_count,
        _count(entries, Role.MASS_LAND_DENIAL),
        _count(entries, Role.EXTRA_TURN),
        combos.two_card_combos,
        combos.early_two_card,
        cfg.bracket,
    )
    return FullReport(
        algo_version=ALGO_VERSION if sim else ALGO_VERSION + NOSIM_SUFFIX,
        base=base,
        theme=theme,
        synergy=syn,
        combos=combos,
        drain=drain,
        pillars=pillars,
        power_base=power.power_base,
        power=power.power,
        drivers=power.drivers,
        bracket=bracket,
        spellbook_tag=spellbook_tag,
        sim=sim,
        power_exact=power.power_exact,
    )

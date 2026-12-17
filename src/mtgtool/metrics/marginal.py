"""Marginal value of each card: what the deck loses without it (docs/04 §13). Pure.

The simulation of the full deck is reused for every ``D'`` (keep rate, land drops, onboard);
combos, theme and every other metric are recomputed.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from mtgtool.config import Config
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.domain.models import DeckEntry
from mtgtool.domain.parsing import parse_mana_cost
from mtgtool.metrics.assemble import FullReport, compute_full_report
from mtgtool.metrics.common import COLOR_ORDER, main_entries
from mtgtool.metrics.drivers import DriverRule
from mtgtool.metrics.pillars import PILLAR_NAMES
from mtgtool.metrics.power import power_base

MAX_RECOMMENDED_PIPS = 3  # the recommended-sources table covers 1..3 pips


@dataclass(frozen=True, slots=True)
class Marginal:
    name: str
    oracle_id: str
    delta_power: float  # power(D) - power(D'), after drivers, floors and caps
    delta_base: float  # same on the base power (pillars only): not hidden by floors/caps
    delta_pillars: dict[str, float]  # pillar(D) - pillar(D')
    replaced_by: str | None  # basic land that replaces a removed land


def remove_card_from_combos(
    complete: Sequence[ComboInfo], near: Sequence[ComboInfo], oracle_id: str, name: str
) -> tuple[list[ComboInfo], list[ComboInfo]]:
    """Combos after dropping a card: its complete combos become near combos missing it."""
    kept = [c for c in complete if oracle_id not in c.piece_ids]
    best: ComboInfo | None = None
    for combo in complete:
        if oracle_id in combo.piece_ids and (best is None or combo.popularity > best.popularity):
            best = combo
    new_near = [c for c in near if oracle_id not in c.piece_ids]
    if best is not None:
        new_near.append(replace(best, missing_ids=(oracle_id,), missing_names=(name,)))
    return kept, new_near


def pick_basic_color(
    entries: Sequence[DeckEntry], report: FullReport, basics: Mapping[str, DeckEntry]
) -> str | None:
    """Colour whose sources fall furthest below the recommendation (docs/04 §13)."""
    needed: dict[str, int] = {}
    for e in main_entries(entries):
        for pip in parse_mana_cost(e.card.mana_cost).pips:
            for color in pip.options:
                if color in COLOR_ORDER:
                    needed[color] = max(needed.get(color, 0), math.ceil(pip.weight))
    sources = report.base.lands.sources
    recommended = report.base.castability.recommended_sources
    gaps: dict[str, float] = {}
    for color, have in sources.items():
        if color not in basics:
            continue
        pips = min(max(needed.get(color, 1), 1), MAX_RECOMMENDED_PIPS)
        gaps[color] = have - recommended.get(color, {}).get(pips, 0)
    return min(gaps, key=lambda c: (gaps[c], c)) if gaps else None


def _without(
    entries: Sequence[DeckEntry], target: DeckEntry, extra: DeckEntry | None
) -> list[DeckEntry]:
    """``D'``: one copy of ``target`` removed, one copy of ``extra`` (a basic land) added."""
    result: list[DeckEntry] = []
    added = False
    for e in entries:
        if e is target:
            if e.qty > 1:
                result.append(replace(e, qty=e.qty - 1))
            continue
        if extra is not None and e.board == "main" and e.card.oracle_id == extra.card.oracle_id:
            result.append(replace(e, qty=e.qty + 1))
            added = True
            continue
        result.append(e)
    if extra is not None and not added:
        result.append(replace(extra, qty=1, board="main"))
    return result


def marginal_values(
    entries: Sequence[DeckEntry],
    report: FullReport,
    prices: Mapping[str, int | None],
    cfg: Config,
    *,
    complete: Sequence[ComboInfo],
    near: Sequence[ComboInfo],
    edhrec: Mapping[str, tuple[float, float]],
    rules: Sequence[DriverRule],
    piece_prices: Mapping[str, int | None],
    basics: Mapping[str, DeckEntry],
    progress: Callable[[str, int, int, str], None] | None = None,
) -> list[Marginal]:
    """Marginal value of every main-board card, least useful first.

    Order (docs/04 §13): ``delta_base`` (power before floors/caps) ascending, then the sum of the
    pillar deltas ascending. Each delta is ``value(D) - value(D without the card)``.
    """
    color = pick_basic_color(entries, report, basics)
    replacement = basics.get(color) if color else None
    on_theme = set(report.theme.on_theme)
    results: list[Marginal] = []
    targets = list(main_entries(entries))
    for i, target in enumerate(targets, start=1):
        used = replacement if target.card.is_land and not target.card.is_basic else None
        if target.card.is_basic and replacement is not None:
            used = replacement if target.card.oracle_id != replacement.card.oracle_id else None
        deck = _without(entries, target, used)
        oid = target.card.oracle_id
        comp, nr = remove_card_from_combos(complete, near, oid, target.card.name)
        theme = replace(
            report.theme,
            n_on_theme=report.theme.n_on_theme - (1 if oid in on_theme else 0),
            on_theme=tuple(o for o in report.theme.on_theme if o != oid or target.qty > 1),
        )
        other = compute_full_report(
            deck,
            prices,
            cfg,
            complete=comp,
            near=nr,
            edhrec=edhrec,
            theme=theme,
            rules=rules,
            spellbook_tag=report.spellbook_tag,
            sim=report.sim,
            piece_prices=piece_prices,
        )
        results.append(
            Marginal(
                name=target.card.name,
                oracle_id=oid,
                delta_power=report.power_exact - other.power_exact,
                delta_base=power_base(report.pillars, cfg) - power_base(other.pillars, cfg),
                delta_pillars={p: report.pillars[p] - other.pillars[p] for p in PILLAR_NAMES},
                replaced_by=used.card.name if used is not None else None,
            )
        )
        if progress is not None:
            progress("marginal", i, len(targets), "Valori marginali")
    results.sort(key=lambda m: (m.delta_base, sum(m.delta_pillars.values()), m.name))
    return results


RAMP_LIKE = ("RAMP_ROCK", "RAMP_DORK", "RAMP_LAND", "RAMP_RITUAL", "FAST_MANA")


def efficiency_invariant(
    entries: Sequence[DeckEntry], report: FullReport, values: Sequence[Marginal]
) -> tuple[list[str], int]:
    """Check docs/04 §13: removing a non-ramp, non-land card costlier than the average must not
    lower Efficiency (``Δ = value(D) - value(D')`` must be ≤ 0). Returns ``(violations, checked)``.
    """
    by_id = {e.card.oracle_id: e for e in main_entries(entries)}
    avg = report.base.curve.avg_mv
    violations: list[str] = []
    checked = 0
    for m in values:
        e = by_id.get(m.oracle_id)
        if e is None or e.card.is_land or e.card.cmc <= avg:
            continue
        if any(e.intensity(role) > 0 for role in RAMP_LIKE):
            continue
        checked += 1
        if m.delta_pillars["Efficiency"] > 0:
            violations.append(m.name)
    return violations, checked

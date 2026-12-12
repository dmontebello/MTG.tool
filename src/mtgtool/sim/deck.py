"""Precomputed simulation deck: parallel integer arrays per card (docs/05 §2). Pure."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.domain.parsing import parse_mana_cost, resolve_pips

COLOR_BITS = {"W": 1, "U": 2, "B": 4, "R": 8, "G": 16, "C": 32}
COLORLESS = COLOR_BITS["C"]

# Card kinds (what happens when the card is cast / played).
LAND, ROCK, DORK, RITUAL, RAMP_LAND, DRAW, TUTOR, OTHER = range(8)
# Cast order classes (docs/05 §3): ramp, commander (2), draw, tutor, everything else.
CLASS_RAMP, CLASS_COMMANDER, CLASS_DRAW, CLASS_TUTOR, CLASS_OTHER = 1, 2, 3, 4, 5
_CLASS_OF_KIND = {
    ROCK: CLASS_RAMP,
    DORK: CLASS_RAMP,
    RITUAL: CLASS_RAMP,
    RAMP_LAND: CLASS_RAMP,
    DRAW: CLASS_DRAW,
    TUTOR: CLASS_TUTOR,
    OTHER: CLASS_OTHER,
    LAND: CLASS_OTHER,
}
SORT_CLASS_WEIGHT = 1000
SORT_DESC_BASE = 100  # "other" cards are cast by decreasing cmc: key = base - cmc


@dataclass(frozen=True, slots=True)
class SimDeck:
    """Card attributes as parallel tuples indexed by card index (commanders are last)."""

    names: tuple[str, ...]
    oracle_ids: tuple[str, ...]
    cmc: tuple[int, ...]
    kind: tuple[int, ...]
    needs: tuple[tuple[tuple[int, int], ...], ...]  # ((color bit, pips), ...)
    n_colored: tuple[int, ...]
    mana_mask: tuple[int, ...]  # colours a land / producer can make
    enters_tapped: tuple[bool, ...]
    amount: tuple[int, ...]  # mana produced by rocks, dorks and rituals
    draw_amount: tuple[int, ...]
    repeatable: tuple[bool, ...]
    key: tuple[bool, ...]
    priority: tuple[int, ...]
    cheap_ramp: tuple[bool, ...]
    sort_key: tuple[int, ...]
    library: tuple[int, ...]  # card index per deck position, ordered by slot
    combos: tuple[frozenset[int], ...]  # complete combos as sets of card indexes (docs/05 §4)
    commanders: tuple[int, ...]


def identity_mask(identity: Sequence[str]) -> int:
    mask = COLORLESS
    for color in identity:
        mask |= COLOR_BITS[color]
    return mask


def _mask(colors: Sequence[str], allowed: int) -> int:
    mask = 0
    for color in colors:
        mask |= COLOR_BITS.get(color, 0)
    mask &= allowed
    return mask or COLORLESS


def _kind(e: DeckEntry, amount: int) -> int:
    if e.card.is_land:
        return LAND
    if amount > 0:
        if "Creature" in e.card.type_line:
            return DORK
        if "Instant" in e.card.type_line or "Sorcery" in e.card.type_line:
            return RITUAL
        return ROCK
    if e.intensity(Role.RAMP_LAND) > 0:
        return RAMP_LAND
    if e.intensity(Role.DRAW) > 0:
        return DRAW
    return TUTOR if e.intensity(Role.TUTOR) > 0 else OTHER


def build_sim_deck(
    entries: Sequence[DeckEntry],
    slots: Mapping[tuple[str, str], int],
    sources: Mapping[str, float],
    identity: Sequence[str],
    combos: Sequence[Sequence[str]],
    cfg: Config,
) -> SimDeck:
    """Build the simulation arrays. ``slots`` gives each main row its stable slot (docs/05 §6)."""
    sim = cfg.sim
    allowed = identity_mask(identity)
    rows = [e for e in entries if e.board in ("main", "commander")]
    rows.sort(key=lambda e: (e.board == "commander", e.card.oracle_id))
    index = {e.card.oracle_id: i for i, e in enumerate(rows) if e.board == "main"}
    every = {e.card.oracle_id: i for i, e in enumerate(rows)}  # main + commanders
    small = {
        oid for combo in combos if len(combo) <= sim.key_max_combo_pieces for oid in combo
    }  # pieces of small complete combos are key pieces
    names, oids, cmcs, kinds, needs_l, ncol = [], [], [], [], [], []
    masks, tapped, amounts, draws, reps, keys, prios, cheap, skeys = (
        [],
        [],
        [],
        [],
        [],
        [],
        [],
        [],
        [],
    )
    for e in rows:
        cost = parse_mana_cost(e.card.mana_cost)
        cmc = round(cost.cmc) if e.card.mana_cost else math.ceil(e.card.cmc)
        pips = {COLOR_BITS[c]: math.ceil(v) for c, v in resolve_pips(cost, sources).items()}
        needs = tuple(sorted(pips.items()))
        amount = int(e.feature("mana_produced"))
        kind = _kind(e, amount)
        finisher_key = e.intensity(Role.FINISHER) >= sim.key_finisher_min
        in_combo = e.card.oracle_id in small
        names.append(e.card.name)
        oids.append(e.card.oracle_id)
        cmcs.append(cmc)
        kinds.append(kind)
        needs_l.append(needs)
        ncol.append(sum(n for _, n in needs))
        masks.append(_mask(e.card.produced_mana, allowed))
        tapped.append(e.feature("enters_tapped") > 0)
        amounts.append(amount)
        draws.append(max(1, int(e.feature("draw_amount"))))
        reps.append(e.feature("is_repeatable") > 0)
        keys.append((finisher_key or in_combo) and e.board == "main")
        prios.append(
            (sim.priority_finisher if finisher_key else 0) + (sim.priority_combo if in_combo else 0)
        )
        cheap.append(kind in (ROCK, DORK, RITUAL, RAMP_LAND) and cmc <= sim.keep_ramp_cmc)
        cls = _CLASS_OF_KIND[kind]
        skeys.append(cls * SORT_CLASS_WEIGHT + (cmc if cls < CLASS_OTHER else SORT_DESC_BASE - cmc))
    positions: list[tuple[int, int]] = []
    next_free = max((s for (_, b), s in slots.items() if b == "main"), default=-1) + 1
    for e in rows:
        if e.board != "main":
            continue
        start = slots.get((e.card.oracle_id, "main"))
        if start is None:
            start, next_free = next_free, next_free + e.qty
        positions.extend((start + k, index[e.card.oracle_id]) for k in range(e.qty))
    positions.sort()
    return SimDeck(
        names=tuple(names),
        oracle_ids=tuple(oids),
        cmc=tuple(cmcs),
        kind=tuple(kinds),
        needs=tuple(needs_l),
        n_colored=tuple(ncol),
        mana_mask=tuple(masks),
        enters_tapped=tuple(tapped),
        amount=tuple(amounts),
        draw_amount=tuple(draws),
        repeatable=tuple(reps),
        key=tuple(keys),
        priority=tuple(prios),
        cheap_ramp=tuple(cheap),
        sort_key=tuple(skeys),
        library=tuple(card for _, card in positions),
        combos=tuple(
            frozenset(every[o] for o in combo) for combo in combos if all(o in every for o in combo)
        ),
        commanders=tuple(i for i, e in enumerate(rows) if e.board == "commander"),
    )

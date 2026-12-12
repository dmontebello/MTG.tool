"""Internal (mechanics graph) and EDHREC synergy (docs/04 §6). Pure."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Metrics
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import clamp, commanders, has_any_role, main_entries, nonland, sat

TYPAL_PREFIX = "TYPAL:"
MIN_TYPAL_CARDS = 3  # a typal mechanic needs the commander or >= 3 cards naming the type
ORPHAN_EXEMPT_ROLES = (
    Role.RAMP_ROCK,
    Role.RAMP_DORK,
    Role.RAMP_LAND,
    Role.RAMP_RITUAL,
    Role.FAST_MANA,
    Role.DRAW,
    Role.TUTOR,
    Role.REMOVAL,
    Role.BOARD_WIPE,
    Role.COUNTER,
    Role.PROTECTION,
    Role.RECURSION,
)


@dataclass(frozen=True, slots=True)
class SynergyStats:
    internal_synergy: float
    edhrec_synergy: float
    avg_inclusion: float
    synergy_score: float  # 0-100
    hubs: tuple[tuple[str, float], ...]  # (card, syn_raw)
    orphans: tuple[str, ...]
    edhrec_available: bool
    syn_raw: dict[str, float]  # oracle_id -> raw synergy of main cards


def allowed_typal(entries: Sequence[DeckEntry]) -> set[str]:
    """Typal mechanics worth keeping: named by the commander or by >= 3 cards (docs/04 §6.1)."""
    named: dict[str, int] = defaultdict(int)
    for e in main_entries(entries):
        for mechanic, direction in e.mechanics:
            if direction == "consume" and mechanic.startswith(TYPAL_PREFIX):
                named[mechanic] += 1
    allowed = {m for m, n in named.items() if n >= MIN_TYPAL_CARDS}
    for c in commanders(entries):
        allowed.update(m for m, d in c.mechanics if d == "consume" and m.startswith(TYPAL_PREFIX))
    return allowed


def _vectors(e: DeckEntry, typal_ok: set[str]) -> tuple[dict[str, float], dict[str, float]]:
    prod: dict[str, float] = {}
    cons: dict[str, float] = {}
    for (mechanic, direction), weight in e.mechanics.items():
        if mechanic.startswith(TYPAL_PREFIX) and mechanic not in typal_ok:
            continue
        (prod if direction == "produce" else cons)[mechanic] = weight
    return prod, cons


def compute_synergy(
    entries: Sequence[DeckEntry],
    edhrec: Mapping[str, tuple[float, float]],
    cfg: Metrics,
) -> SynergyStats:
    """Internal synergy graph plus EDHREC synergy → ``synergy_score`` 0-100."""
    typal_ok = allowed_typal(entries)
    nodes = [(e, *_vectors(e, typal_ok)) for e in entries if e.board in ("main", "commander")]
    prod_tot: dict[str, float] = defaultdict(float)
    cons_tot: dict[str, float] = defaultdict(float)
    for e, prod, cons in nodes:
        mult = cfg.commander_synergy_mult if e.board == "commander" else 1.0
        for m, w in prod.items():
            prod_tot[m] += e.qty * mult * w
        for m, w in cons.items():
            cons_tot[m] += e.qty * mult * w

    syn_raw: dict[str, float] = {}
    for e, prod, cons in nodes:
        if e.board != "main":
            continue
        raw = sum(w * (cons_tot[m] - e.qty * cons.get(m, 0.0)) for m, w in prod.items())
        raw += sum(w * (prod_tot[m] - e.qty * prod.get(m, 0.0)) for m, w in cons.items())
        syn_raw[e.card.oracle_id] = raw

    nl = nonland(entries)
    n_nl = sum(e.qty for e in nl)
    internal = (
        sum(e.qty * sat(syn_raw.get(e.card.oracle_id, 0.0), cfg.syn_k) for e in nl) / n_nl
        if n_nl
        else 0.0
    )
    edh_syn = {e.card.oracle_id: edhrec.get(e.card.oracle_id, (0.0, 0.0))[1] for e in nl}
    edh_incl = {e.card.oracle_id: edhrec.get(e.card.oracle_id, (0.0, 0.0))[0] for e in nl}
    edhrec_syn = (
        clamp(
            sum(e.qty * max(0.0, edh_syn[e.card.oracle_id]) for e in nl) / n_nl / cfg.edh_syn_ref,
            0.0,
            1.0,
        )
        if n_nl
        else 0.0
    )
    avg_inclusion = sum(e.qty * edh_incl[e.card.oracle_id] for e in nl) / n_nl if n_nl else 0.0

    names = {e.card.oracle_id: e.card.name for e in entries}
    ranked = sorted(syn_raw.items(), key=lambda kv: (-kv[1], names[kv[0]]))
    orphans = tuple(
        sorted(
            e.card.name
            for e in nl
            if syn_raw.get(e.card.oracle_id, 0.0) <= 0.0
            and edh_syn[e.card.oracle_id] <= 0.0
            and not has_any_role(e, ORPHAN_EXEMPT_ROLES)
        )
    )
    return SynergyStats(
        internal_synergy=internal,
        edhrec_synergy=edhrec_syn,
        avg_inclusion=avg_inclusion,
        synergy_score=100.0 * (cfg.w_internal * internal + cfg.w_edhrec * edhrec_syn),
        hubs=tuple((names[o], v) for o, v in ranked[: cfg.hubs_top]),
        orphans=orphans,
        edhrec_available=bool(edhrec),
        syn_raw=syn_raw,
    )


@dataclass(frozen=True, slots=True)
class SynergyTotals:
    """Mechanic totals of a deck: lets a card outside the deck be scored against it."""

    produce: dict[str, float]
    consume: dict[str, float]
    typal_ok: frozenset[str]


def synergy_totals(entries: Sequence[DeckEntry], cfg: Metrics) -> SynergyTotals:
    """Totals of produce/consume weights (commander weighted ``commander_synergy_mult``)."""
    typal_ok = allowed_typal(entries)
    prod_tot: dict[str, float] = defaultdict(float)
    cons_tot: dict[str, float] = defaultdict(float)
    for e in entries:
        if e.board not in ("main", "commander"):
            continue
        prod, cons = _vectors(e, typal_ok)
        mult = cfg.commander_synergy_mult if e.board == "commander" else 1.0
        for m, w in prod.items():
            prod_tot[m] += e.qty * mult * w
        for m, w in cons.items():
            cons_tot[m] += e.qty * mult * w
    return SynergyTotals(dict(prod_tot), dict(cons_tot), frozenset(typal_ok))


def external_syn_raw(entry: DeckEntry, totals: SynergyTotals) -> float:
    """``syn_raw`` of a card that is *not* in the deck against the deck's totals (docs/06 §3)."""
    prod, cons = _vectors(entry, set(totals.typal_ok))
    raw = sum(w * totals.consume.get(m, 0.0) for m, w in prod.items())
    return raw + sum(w * totals.produce.get(m, 0.0) for m, w in cons.items())

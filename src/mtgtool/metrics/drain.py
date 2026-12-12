"""Life-drain model without simulation (docs/04 §7). Pure.

``onboard(c,T)`` is approximated as ``(seen(T)/N) × castability(c)`` once ``t(c) ≤ T``;
task D2 replaces it with the simulated probability.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from mtgtool.classify.text import clean_text
from mtgtool.config import Config
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.castability import seen
from mtgtool.metrics.common import clamp, main_entries

ONESHOT = "ONESHOT"
LIFEGAIN_TRIGGER = "LIFEGAIN"
_EACH_RE = re.compile(r"\beach (opponent|player)\b")

Onboard = Callable[[str, int], float]


@dataclass(frozen=True, slots=True)
class DrainStats:
    drain_round: dict[int, float]  # T -> drain per table round
    cum_per_opp: dict[int, float]  # T -> cumulative drain per opponent
    turns_to_kill: int | None  # None = more than drain_max_turn
    sources: tuple[tuple[str, float], ...]  # (card, cumulative per-opponent drain at score turn)
    drain_score: float  # 0-1


def opponents_hit(text: str, n_opponents: int) -> int:
    """``n_opponents`` for ``each opponent/player``; 1 for ``target ...`` and anything else."""
    return n_opponents if _EACH_RE.search(text) else 1


def trigger_code(entry: DeckEntry, codes: Sequence[str]) -> str:
    """Trigger of a card from its 1-based ``drain_trigger`` feature (``ONESHOT`` if absent)."""
    index = int(entry.feature("drain_trigger"))
    return codes[index - 1] if 1 <= index <= len(codes) else ONESHOT


def default_onboard(
    cast_by_card: Mapping[str, float], entries: Sequence[DeckEntry], cfg: Config
) -> Onboard:
    """Analytic ``onboard(c,T)`` used when no simulation is available."""
    cmc = {e.card.oracle_id: e.card.cmc for e in entries}

    def onboard(oracle_id: str, turn: int) -> float:
        if max(1, math.ceil(cmc.get(oracle_id, 0.0))) > turn:
            return 0.0
        share = min(1.0, seen(turn, cfg.metrics) / cfg.metrics.n_cards)
        return share * cast_by_card.get(oracle_id, 1.0)

    return onboard


def compute_drain(
    entries: Sequence[DeckEntry],
    cast_by_card: Mapping[str, float],
    cfg: Config,
    onboard: Onboard | None = None,
) -> DrainStats:
    """Per-round and cumulative drain, turns to kill and the 0-1 drain score."""
    m = cfg.metrics
    codes = tuple(cfg.drain.trigger_rate)
    on = onboard or default_onboard(cast_by_card, entries, cfg)
    main = main_entries(entries)
    drainers = [e for e in main if e.intensity(Role.DRAIN) > 0 and e.feature("drain_amount") > 0]
    lifegain_engines = [
        e
        for e in main
        if e.intensity(Role.LIFEGAIN) > 0
        and e.feature("is_repeatable") > 0
        and trigger_code(e, codes) != ONESHOT
    ]
    info = {e.card.oracle_id: (opponents_hit(clean_text(e.card), m.n_opponents)) for e in drainers}

    def per_card(e: DeckEntry, turn: int) -> tuple[float, float]:
        """``(repeating drain in round T, one-shot drain by T)`` of one card."""
        oid = e.card.oracle_id
        base = on(oid, turn) * e.feature("drain_amount") * info[oid]
        code = trigger_code(e, codes)
        if code == ONESHOT:
            return 0.0, base
        if code == LIFEGAIN_TRIGGER:
            rate = 1.0 + sum(
                on(g.card.oracle_id, turn) * cfg.drain.trigger_rate[trigger_code(g, codes)]
                for g in lifegain_engines
                if g.card.oracle_id != oid
            )
        else:
            rate = cfg.drain.trigger_rate[code]
        return base * rate, 0.0

    def totals(turn: int) -> tuple[float, float]:
        parts = [per_card(e, turn) for e in drainers]
        return sum(p[0] for p in parts), sum(p[1] for p in parts)

    rounds = {t: totals(t)[0] for t in range(1, m.drain_max_turn + 1)}
    oneshot = {t: totals(t)[1] for t in range(1, m.drain_max_turn + 1)}

    def cum(turn: int) -> float:
        return (sum(rounds[t] for t in range(1, turn + 1)) + oneshot[turn]) / m.n_opponents

    kill = next((t for t in range(1, m.drain_max_turn + 1) if cum(t) >= m.drain_kill_life), None)
    score_turn = m.drain_score_turn
    contributions = []
    for e in drainers:
        series = [per_card(e, t) for t in range(1, score_turn + 1)]
        contributions.append(
            (e.card.name, (sum(s[0] for s in series) + series[-1][1]) / m.n_opponents)
        )
    contributions.sort(key=lambda kv: (-kv[1], kv[0]))
    return DrainStats(
        drain_round={t: rounds[t] for t in m.drain_round_turns},
        cum_per_opp={t: cum(t) for t in m.drain_cum_turns},
        turns_to_kill=kill,
        sources=tuple(contributions),
        drain_score=clamp(cum(score_turn) / m.drain_kill_life, 0.0, 1.0),
    )

"""Combo detection and access (docs/04 §8). Pure given the combos found in the deck."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from mtgtool.config import Config, Metrics
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.metrics.common import sat

EARLY_TAGS = frozenset({"S", "R"})
WIN_FEATURES = ("win the game", "infinite damage", "infinite lifeloss", "infinite life loss")
COMBO_FINISHER_INTENSITY = 1.0  # docs/03 §2.4


@dataclass(frozen=True, slots=True)
class CombosStats:
    combos_complete: int
    combos_near: int
    two_card_combos: int
    early_two_card: int
    combo_score: float
    combo_access: float
    top_complete: tuple[ComboInfo, ...]
    top_near: tuple[ComboInfo, ...]
    two_card_pieces: tuple[str, ...]  # card names of two-card combos (for drivers)


def is_early(combo: ComboInfo, cfg: Metrics) -> bool:
    return combo.total_cmc <= cfg.early_combo_cmc or combo.bracket_tag in EARLY_TAGS


def combo_score(complete: Sequence[ComboInfo], near: Sequence[ComboInfo], cfg: Metrics) -> float:
    if any(c.n_cards == 2 for c in complete):
        return cfg.combo_score_two_card
    if any(c.n_cards <= cfg.combo_three_piece for c in complete):
        return cfg.combo_score_three_piece
    if complete:
        return cfg.combo_score_any
    return cfg.combo_score_near if near else 0.0


def compute_combos(
    complete: Sequence[ComboInfo],
    near: Sequence[ComboInfo],
    tutor_eff: float,
    cfg: Config,
    piece_prices: Mapping[str, int | None] | None = None,
) -> CombosStats:
    """Counts, combo score and tutor-weighted access (docs/04 §8)."""
    m = cfg.metrics
    two = [c for c in complete if c.n_cards == 2]
    prices = piece_prices or {}
    no_price = 10**9  # unknown prices sort last

    def near_key(c: ComboInfo) -> tuple[int, int, str]:
        cost = sum(prices.get(oid) or no_price for oid in c.missing_ids)
        return (-c.popularity, cost, c.variant_id)

    ranked_near = sorted(near, key=near_key)
    score = combo_score(complete, near, m)
    access = score * (m.combo_access_base + m.combo_access_tutor * sat(tutor_eff, m.combo_tutor_k))
    return CombosStats(
        combos_complete=len(complete),
        combos_near=len(near),
        two_card_combos=len(two),
        early_two_card=sum(1 for c in two if is_early(c, m)),
        combo_score=score,
        combo_access=access,
        top_complete=tuple(complete[: cfg.report.list_len]),
        top_near=tuple(ranked_near[: cfg.report.near_combos_top]),
        two_card_pieces=tuple(sorted({p for c in two for p in c.pieces})),
    )


def apply_combo_finishers(
    entries: Sequence[DeckEntry], complete: Sequence[ComboInfo]
) -> list[DeckEntry]:
    """Pieces of complete winning combos become FINISHER 1.0 (docs/03 §2.4, deck-level)."""
    winners = {
        oid
        for combo in complete
        if any(w in f.lower() for f in combo.produces for w in WIN_FEATURES)
        for oid in combo.piece_ids
    }
    result: list[DeckEntry] = []
    for e in entries:
        if e.card.oracle_id in winners and e.intensity(Role.FINISHER) < COMBO_FINISHER_INTENSITY:
            result.append(
                replace(e, roles={**e.roles, str(Role.FINISHER): COMBO_FINISHER_INTENSITY})
            )
        else:
            result.append(e)
    return result

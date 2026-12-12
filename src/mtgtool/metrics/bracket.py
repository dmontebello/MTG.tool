"""Commander bracket estimate (docs/04 §11): a guess, not a verdict. Pure."""

from __future__ import annotations

from mtgtool.config import Bracket


def estimate_bracket(
    gc_count: int,
    mass_land_denial: int,
    extra_turns: int,
    two_card_combos: int,
    early_two_card: int,
    cfg: Bracket,
) -> int:
    """Bracket 2-4 from Game Changers, mass land denial, extra turns and two-card combos."""
    if mass_land_denial >= cfg.mld_min or gc_count >= cfg.gc_high or early_two_card >= 1:
        return cfg.high
    if (
        gc_count >= cfg.gc_mid
        or two_card_combos >= cfg.two_card_mid
        or extra_turns >= cfg.extra_turn_mid
    ):
        return cfg.mid
    return cfg.low

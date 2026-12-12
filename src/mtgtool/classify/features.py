"""Numeric feature extraction from clean text (docs/03 §3)."""

from __future__ import annotations

import re
from collections.abc import Mapping

from mtgtool.domain.models import Card

_ADD_RE = re.compile(
    r"\badd\s+((?:\{|one\b|two\b|three\b|four\b|five\b|six\b|x\b|an amount of)[^.\n]*)"
)
_MANA_SYMBOL_RE = re.compile(r"\{[wubrgc]\}")
_MANA_WORD_RE = re.compile(r"\b(one|two|three|four|five|six|x)\b(?: additional)? mana")
_ENTERS_TAPPED_RE = re.compile(r"\benters(?: the battlefield)? tapped\b")
_AMOUNT_RE = re.compile(r"(\d+|x|that much)")
_LIFEGAIN_RE = re.compile(r"gains? (\d+|x|that much) life")
_LIFELOSS_RE = re.compile(r"loses (\d+|x|that much) life")
_CARDS_RE = re.compile(r"\b(a|an|one|two|three|four|five|six|seven|x|\d+) cards?\b")
_TRIGGER_WORDS_RE = re.compile(r"\bwhenever\b|\bat the beginning of\b")


def is_instant_speed(card: Card) -> bool:
    """Instant or Flash."""
    return "Instant" in card.type_line or "Flash" in card.keywords


def is_repeatable(text: str) -> bool:
    """Triggered ability, or an activated ability that is not a mana ability."""
    if _TRIGGER_WORDS_RE.search(text):
        return True
    for line in text.split("\n"):
        if ":" in line:
            effect = line.split(":", 1)[1].strip()
            if not effect.startswith("add "):
                return True
    return False


def has_trigger_words(text: str) -> bool:
    return bool(_TRIGGER_WORDS_RE.search(text))


def mana_produced(text: str, mana_words: Mapping[str, int]) -> int:
    """Mana added by the first ``add ...`` effect (alternatives like ``{W} or {U}`` count once)."""
    match = _ADD_RE.search(text)
    if not match:
        return 0
    segment = match.group(1)
    best = max(len(_MANA_SYMBOL_RE.findall(part)) for part in segment.split(" or "))
    if best:
        return best
    word = _MANA_WORD_RE.search(segment)
    return mana_words.get(word.group(1), 0) if word else 0


def enters_tapped(text: str) -> bool:
    return bool(_ENTERS_TAPPED_RE.search(text))


def mana_net_first_turn(card: Card, produced: int, tapped: bool) -> int:
    """``mana_produced - cmc`` if usable immediately (not tapped, not a creature), else ``-cmc``."""
    cmc = int(card.cmc)
    if tapped or "Creature" in card.type_line:
        return -cmc
    return produced - cmc


def amount(token: str, x_amount: int) -> int:
    """Numeric value of ``3`` / ``x`` / ``that much``."""
    return int(token) if token.isdigit() else x_amount


def lifegain_amount(text: str, x_amount: int) -> int:
    match = _LIFEGAIN_RE.search(text)
    return amount(match.group(1), x_amount) if match else 0


def drain_amount(text: str, x_amount: int) -> int:
    match = _LIFELOSS_RE.search(text)
    return amount(match.group(1), x_amount) if match else 0


def draw_amount(match_text: str, number_words: Mapping[str, int], x_amount: int) -> int:
    """Largest card count mentioned in a DRAW rule match (a/one=1, ..., x=``x_amount``)."""
    best = 0
    for token in _CARDS_RE.findall(match_text):
        value = (
            int(token)
            if token.isdigit()
            else x_amount
            if token == "x"
            else number_words.get(token, 0)
        )
        best = max(best, value)
    return best


def land_colors(card: Card) -> int:
    """Number of coloured types in ``produced_mana`` (colourless excluded); lands only."""
    if not card.is_land:
        return 0
    return len({c for c in card.produced_mana if c != "C"})

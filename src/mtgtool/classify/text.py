"""Text pre-processing (docs/03 §1)."""

from __future__ import annotations

import re

from mtgtool.domain.models import Card

CARDNAME = "cardname"
_SELF_REF_RE = re.compile(
    r"\bthis (?:creature|artifact|enchantment|land|planeswalker|permanent|spell|card|battle"
    r"|vehicle)\b"
)
_REMINDER_RE = re.compile(r"\([^)]*\)")
_HSPACE_RE = re.compile(r"[^\S\n]+")


def _name_variants(card: Card) -> list[str]:
    names = {card.name}
    names.update(part.strip() for part in card.name.split(" // "))
    for name in list(names):
        # Legendary "Liesa, Shroud of Dusk" → "liesa"
        if "," in name and "Legendary" in card.type_line:
            names.add(name.split(",", 1)[0].strip())
    return sorted((n.lower() for n in names if n), key=len, reverse=True)


def clean_text(card: Card) -> str:
    """Lower-case oracle text with the card name replaced and reminder text removed.

    Newlines are kept (one ability per line) so ``^`` anchors work with MULTILINE.
    """
    text = card.oracle_text.lower()
    for name in _name_variants(card):
        text = re.sub(rf"\b{re.escape(name)}\b", CARDNAME, text)
    text = _SELF_REF_RE.sub(CARDNAME, text)
    text = _REMINDER_RE.sub("", text)
    lines = (_HSPACE_RE.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)

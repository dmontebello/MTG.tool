"""Apply ``--add`` / ``--remove`` edits to a card list (docs/07 §6 ``deck edit``). Pure."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from mtgtool.domain.models import Card, DeckCard

ANY_NUMBER_TEXT = "a deck can have any number of cards named"


def apply_edit(
    cards: Sequence[DeckCard], adds: Sequence[Card], removes: Sequence[Card]
) -> tuple[list[DeckCard], list[str]]:
    """New main-board list after removing then adding cards; ``(cards, errors)``.

    Removing takes one copy; adding a basic land (or an "any number" card) raises its quantity,
    any other card must not already be in the deck (singleton).
    """
    rows = {(c.oracle_id, c.board): c for c in cards}
    errors: list[str] = []
    key: tuple[str, Literal["main"]]
    for card in removes:
        key = (card.oracle_id, "main")
        row = rows.get(key)
        if row is None:
            errors.append(f"{card.name}: not in the main deck")
        elif row.qty > 1:
            rows[key] = replace(row, qty=row.qty - 1)
        else:
            del rows[key]
    for card in adds:
        key = (card.oracle_id, "main")
        row = rows.get(key)
        multiple = card.is_basic or ANY_NUMBER_TEXT in card.oracle_text.lower()
        if row is None:
            rows[key] = DeckCard(card.oracle_id, 1, "main")
        elif multiple:
            rows[key] = replace(row, qty=row.qty + 1)
        else:
            errors.append(f"{card.name}: already in the deck (singleton format)")
    return sorted(rows.values(), key=lambda c: (c.board, c.oracle_id)), errors

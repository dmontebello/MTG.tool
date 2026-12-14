"""The deck list grouped like Moxfield (docs/11 §5, S02): a pure function the GUI only draws."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from mtgtool.decks.data import load_entries
from mtgtool.domain.models import Card, DeckCard, DeckEntry, Role
from mtgtool.services import decks
from mtgtool.services.cards import find_card
from mtgtool.services.session import Session

GROUP_MODES = ("type", "role", "cost", "none")
COMMANDER = "commander"

# First match wins: a card goes in the first group whose word is in its (front face) type line.
TYPE_GROUPS = (
    ("creature", "Creature", "Creature"),
    ("planeswalker", "Planeswalker", "Planeswalker"),
    ("battle", "Battle", "Battaglie"),
    ("instant", "Instant", "Istantanei"),
    ("sorcery", "Sorcery", "Stregonerie"),
    ("artifact", "Artifact", "Artefatti"),
    ("enchantment", "Enchantment", "Incantesimi"),
    ("land", "Land", "Terre"),
)
OTHER = ("other", "Altro")
NO_ROLE = ("none", "Senza ruolo")
COST_LABELS = ("0", "1", "2", "3", "4", "5", "6+")
COST_MAX = 6


@dataclass(frozen=True, slots=True)
class Group:
    """One group of the list: its key, its Italian label and its cards (in a stable order)."""

    key: str
    label: str
    entries: tuple[DeckEntry, ...]

    @property
    def count(self) -> int:
        """Copies in the group ("Creature (24)")."""
        return sum(e.qty for e in self.entries)


def front_type(card: Card) -> str:
    """The type line of the front face."""
    return card.type_line.split(" // ")[0]


def type_group(card: Card) -> tuple[str, str]:
    """``(key, label)`` of the type group: a Land that is not a Creature always goes to Terre."""
    line = front_type(card)
    if "Land" in line and "Creature" not in line:
        return ("land", "Terre")
    for key, word, label in TYPE_GROUPS:
        if word in line:
            return (key, label)
    return OTHER


def main_role(entry: DeckEntry) -> str | None:
    """The role with the highest intensity (ties: the order of the roles)."""
    if not entry.roles:
        return None
    order = {str(r): i for i, r in enumerate(Role)}
    return min(entry.roles, key=lambda r: (-entry.roles[r], order.get(r, len(order)), r))


def cost_group(card: Card) -> tuple[str, str]:
    if "Land" in front_type(card):
        return ("land", "Terre")
    n = min(int(card.cmc), COST_MAX)
    return (str(n), COST_LABELS[n])


def group_cards(
    entries: Sequence[DeckEntry], mode: str, role_labels: dict[str, str] | None = None
) -> list[Group]:
    """The cards of a deck (``maybe`` excluded) in groups. The commander is always the first group.

    ``mode`` is one of ``type`` (Creature, Planeswalker, Battaglie, Istantanei, Stregonerie,
    Artefatti, Incantesimi, Terre, Altro), ``role`` (the card's most intense role, named with
    ``role_labels``), ``cost`` (0 … 6+, Terre) or ``none`` (a single list). Empty groups are left
    out and the cards of a group are sorted by name.
    """
    if mode not in GROUP_MODES:
        raise ValueError(f"unknown grouping {mode!r}: use one of {', '.join(GROUP_MODES)}")
    labels = role_labels or {}
    played = [e for e in entries if e.board != "maybe"]
    result = []
    commanders = sorted((e for e in played if e.board == COMMANDER), key=lambda e: e.card.name)
    if commanders:
        result.append(Group(COMMANDER, "Comandante", tuple(commanders)))
    rest = [e for e in played if e.board != COMMANDER]
    buckets: dict[str, tuple[str, list[DeckEntry]]] = {}
    for e in rest:
        if mode == "type":
            key, label = type_group(e.card)
        elif mode == "role":
            role = main_role(e)
            key, label = NO_ROLE if role is None else (role, labels.get(role, role))
        elif mode == "cost":
            key, label = cost_group(e.card)
        else:
            key, label = ("all", "")
        buckets.setdefault(key, (label, []))[1].append(e)
    if mode == "type":
        order = [k for k, _, _ in TYPE_GROUPS] + [OTHER[0]]
    elif mode == "role":
        order = [str(r) for r in Role] + [NO_ROLE[0]]
    elif mode == "cost":
        order = [str(n) for n in range(COST_MAX + 1)] + ["land"]
    else:
        order = ["all"]
    for key in [*order, *(k for k in buckets if k not in order)]:
        if key in buckets:
            label, items = buckets[key]
            items.sort(key=lambda e: e.card.name.casefold())
            result.append(Group(key, label, tuple(items)))
    return result


def cost_text(card: Card) -> str:
    """ "{2}{W}{B}" → "2WB" (the faces of a double-faced card joined by " // ")."""
    faces = card.mana_cost.split(" // ")
    return " // ".join("".join(re.findall(r"\{([^}]+)\}", face)) for face in faces)


def moves_between(
    session: Session, name: str, from_version: int, to_version: int
) -> list[tuple[str, str]]:
    """The changes that turn ``from_version`` into ``to_version``: ``("+" or "−", name)`` per copy.

    Nothing is saved: the GUI shows them as pending changes ("Riparti da questa").
    """

    def copies(version: int) -> dict[str, int]:
        found: dict[str, int] = {}
        for e in decks.load_deck(session, name, version).entries:
            if e.board == "main":
                found[e.card.name] = found.get(e.card.name, 0) + e.qty
        return found

    now, wanted = copies(from_version), copies(to_version)
    moves: list[tuple[str, str]] = []
    for card in sorted({*now, *wanted}, key=str.casefold):
        change = wanted.get(card, 0) - now.get(card, 0)
        moves += [("+" if change > 0 else "−", card)] * abs(change)
    return moves


def entries_for(session: Session, names: Sequence[str]) -> list[DeckEntry]:
    """The classified card of each name (one copy, main board), to list cards not yet in a deck."""
    cards = [DeckCard(find_card(session, name).oracle_id, 1, "main") for name in names]
    by_id = {e.card.oracle_id: e for e in load_entries(session.conn, cards)}
    return [by_id[c.oracle_id] for c in cards]

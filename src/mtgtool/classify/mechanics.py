"""Produce/consume mechanics for synergy (docs/03 §4)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from mtgtool.classify.rules import FLAGS, MechanicRule, Rules
from mtgtool.config import Classify
from mtgtool.domain.models import Card

TYPAL_PREFIX = "TYPAL:"
_SUBTYPE_SPLIT_RE = re.compile(r"\s*—\s*|\s+-\s+")


def creature_subtypes(type_line: str) -> tuple[str, ...]:
    """Creature subtypes of every face of a type line (``Legendary Creature — Elf Druid``)."""
    found: list[str] = []
    for face in type_line.split(" // "):
        if "Creature" not in face and "Kindred" not in face and "Tribal" not in face:
            continue
        parts = _SUBTYPE_SPLIT_RE.split(face, maxsplit=1)
        if len(parts) == 2:
            found.extend(parts[1].split())
    return tuple(dict.fromkeys(found))


def _variants(subtype: str) -> list[str]:
    low = subtype.lower()
    forms = [low, f"{low}s", f"{low}es"]
    if low.endswith("f"):
        forms.append(f"{low[:-1]}ves")
    if low.endswith("fe"):
        forms.append(f"{low[:-2]}ves")
    return forms


class TypalMatcher:
    """Finds creature subtypes *named* in rules text (consume side of ``TYPAL:<type>``)."""

    def __init__(self, subtypes: Iterable[str]) -> None:
        self._canonical: dict[str, str] = {}
        for sub in sorted(set(subtypes)):
            for form in _variants(sub):
                self._canonical.setdefault(form, sub)
        if not self._canonical:
            self._regexes: tuple[re.Pattern[str], ...] = ()
            return
        alt = "|".join(re.escape(f) for f in sorted(self._canonical, key=len, reverse=True))
        self._regexes = (
            re.compile(
                rf"\b(?:other|another|each|target|all|an?|whenever an?|whenever another)"
                rf"\s+({alt})\b",
                FLAGS,
            ),
            re.compile(
                rf"\b({alt})\b(?:\s+(?:creature|spell|card|token))?s?\s+(?:you control|you cast)",
                FLAGS,
            ),
        )

    def named_in(self, text: str) -> set[str]:
        found: set[str] = set()
        for regex in self._regexes:
            for match in regex.finditer(text):
                found.add(self._canonical[match.group(1).lower()])
        return found


def _power(card: Card) -> int | None:
    try:
        return int(card.power) if card.power is not None else None
    except ValueError:
        return None


def _rule_matches(rule: MechanicRule, card: Card, text: str, roles: Mapping[str, object]) -> bool:
    if rule.pattern is not None:
        return rule.pattern.search(text) is not None
    if rule.type_pattern is not None:
        if rule.type_pattern.search(card.type_line) is None:
            return False
        if rule.min_power is not None:
            power = _power(card)
            return power is not None and power >= rule.min_power
        return True
    return rule.role is not None and rule.role in roles


def assign_mechanics(
    card: Card,
    text: str,
    roles: Mapping[str, object],
    rules: Rules,
    cfg: Classify,
    typal: TypalMatcher | None,
) -> dict[tuple[str, str], float]:
    """``(mechanic, direction) -> weight`` (max over matching rules)."""
    result: dict[tuple[str, str], float] = {}
    for rule in rules.mechanics:
        if _rule_matches(rule, card, text, roles):
            key = (rule.mechanic, rule.direction)
            result[key] = max(result.get(key, 0.0), rule.weight)
    for sub in creature_subtypes(card.type_line):
        result[(f"{TYPAL_PREFIX}{sub}", "produce")] = cfg.typal_produce_weight
    if typal is not None:
        for sub in typal.named_in(text):
            result[(f"{TYPAL_PREFIX}{sub}", "consume")] = cfg.typal_consume_weight
    return result

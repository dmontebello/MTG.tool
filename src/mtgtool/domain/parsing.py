"""Pure parsing helpers: name normalisation and mana cost → pips (docs/00 §5, docs/04 §3)."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

COLORS = ("W", "U", "B", "R", "G")
_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_APOSTROPHES = {"\u2019": "'", "\u2018": "'", "\u02bc": "'", "\u0060": "'", "\u00b4": "'"}
PHYREXIAN_WEIGHT = 0.5  # docs/04 §3: {B/P} counts 0.5


@dataclass(frozen=True, slots=True)
class Pip:
    """One coloured requirement. ``options`` has >1 colour for hybrid symbols."""

    options: tuple[str, ...]
    weight: float = 1.0  # 0.5 for Phyrexian mana
    generic_alt: int = 0  # >0 for {2/W}: may be paid with that much generic mana


@dataclass(frozen=True, slots=True)
class ManaCost:
    generic: int
    x_count: int
    pips: tuple[Pip, ...]
    cmc: float

    @property
    def has_x(self) -> bool:
        return self.x_count > 0


def normalize_name(name: str) -> str:
    """Case-insensitive, NFKD, accent-free, typographic apostrophes → ``'`` (docs/00 §5)."""
    for src, dst in _APOSTROPHES.items():
        name = name.replace(src, dst)
    decomposed = unicodedata.normalize("NFKD", name)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.casefold().split())


def front_face_name(name: str) -> str:
    """Front face of a double-faced card name ``"Front // Back"``."""
    return name.split(" // ", 1)[0]


def parse_mana_cost(cost: str) -> ManaCost:
    """Parse ``"{2}{W/B}{B/P}{X}"`` into generic, X and coloured pips.

    Hybrid ``{W/B}`` → one pip with two options; Phyrexian ``{B/P}`` → pip of weight 0.5
    (``{G/W/P}`` keeps both options); ``{X}``/``{Y}``/``{Z}`` count as X (cost 0);
    ``{2/W}`` → pip ``W`` with ``generic_alt=2``; ``{S}`` (snow) is generic 1; ``{C}`` is a
    colourless pip (option ``"C"``).
    """
    generic = 0
    x_count = 0
    cmc = 0.0
    pips: list[Pip] = []
    for symbol in _SYMBOL_RE.findall(cost):
        sym = symbol.upper()
        if sym.isdigit():
            generic += int(sym)
            cmc += int(sym)
        elif sym in ("X", "Y", "Z"):
            x_count += 1
        elif sym == "S":
            generic += 1
            cmc += 1
        elif sym in COLORS or sym == "C":
            pips.append(Pip((sym,)))
            cmc += 1
        elif "/" in sym:
            parts = sym.split("/")
            phyrexian = "P" in parts
            colors = tuple(p for p in parts if p in COLORS)
            twobrid = next((int(p) for p in parts if p.isdigit()), 0)
            if twobrid and colors:
                pips.append(Pip(colors, generic_alt=twobrid))
                cmc += twobrid
            elif colors:
                pips.append(Pip(colors, PHYREXIAN_WEIGHT if phyrexian else 1.0))
                cmc += 1
        # unknown symbols (half mana, etc.) are ignored
    return ManaCost(generic=generic, x_count=x_count, pips=tuple(pips), cmc=cmc)


def resolve_pips(cost: ManaCost, sources: Mapping[str, float]) -> dict[str, float]:
    """Collapse pips to ``{colour: requirement}``.

    Hybrid pips are assigned to the option with the most sources (ties: WUBRG order);
    Phyrexian pips contribute 0.5; X contributes nothing.
    """
    result: dict[str, float] = {}
    order = (*COLORS, "C")
    for pip in cost.pips:
        best = max(pip.options, key=lambda c: (sources.get(c, 0.0), -order.index(c)))
        result[best] = result.get(best, 0.0) + pip.weight
    return result


def pips_needed(requirements: Mapping[str, float]) -> dict[str, int]:
    """Integer number of sources needed per colour: ``ceil(pips)`` (docs/04 §3)."""
    return {col: math.ceil(v) for col, v in requirements.items() if v > 0}

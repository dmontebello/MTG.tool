"""Domain models (docs/00-overview.md §6, docs/04-metrics.md §12, docs/05-simulation.md §5)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal


class Role(StrEnum):
    """Card roles (docs/03-classification.md §2)."""

    LAND = "LAND"
    RAMP_ROCK = "RAMP_ROCK"
    RAMP_DORK = "RAMP_DORK"
    RAMP_LAND = "RAMP_LAND"
    RAMP_RITUAL = "RAMP_RITUAL"
    FAST_MANA = "FAST_MANA"
    COST_REDUCER = "COST_REDUCER"
    DRAW = "DRAW"
    TUTOR = "TUTOR"
    REMOVAL = "REMOVAL"
    BOARD_WIPE = "BOARD_WIPE"
    COUNTER = "COUNTER"
    PROTECTION = "PROTECTION"
    RECURSION = "RECURSION"
    GRAVEYARD_HATE = "GRAVEYARD_HATE"
    LIFEGAIN = "LIFEGAIN"
    DRAIN = "DRAIN"
    SAC_OUTLET = "SAC_OUTLET"
    TOKEN_MAKER = "TOKEN_MAKER"
    FINISHER = "FINISHER"
    STAX = "STAX"
    MASS_LAND_DENIAL = "MASS_LAND_DENIAL"
    EXTRA_TURN = "EXTRA_TURN"


@dataclass(frozen=True, slots=True)
class Card:
    oracle_id: str
    name: str
    mana_cost: str  # e.g. "{2}{W}{B}"
    cmc: float
    type_line: str
    oracle_text: str  # faces joined with "\n//\n"
    colors: tuple[str, ...]
    color_identity: tuple[str, ...]
    produced_mana: tuple[str, ...]  # subset of W U B R G C
    keywords: tuple[str, ...]
    power: str | None
    toughness: str | None
    is_land: bool
    is_basic: bool
    is_game_changer: bool
    legal_commander: bool
    commander_status: str  # legal | banned | not_legal
    edhrec_rank: int | None
    salt: float | None  # 0..4 from EDHREC (if available)

    @property
    def banned(self) -> bool:
        return self.commander_status == "banned"


@dataclass(frozen=True, slots=True)
class DeckCard:
    oracle_id: str
    qty: int  # 1, or >1 only for basics / "any number" cards
    board: Literal["commander", "main", "maybe"]
    locked: bool = False  # the optimizer cannot remove it


@dataclass(frozen=True, slots=True)
class DeckVersion:
    deck_id: int
    version: int
    cards: tuple[DeckCard, ...]
    note: str
    created_at: str  # ISO 8601 UTC
    parent_version: int | None
    budget_eur: float | None


@dataclass(frozen=True, slots=True)
class Driver:
    code: str
    label_it: str
    kind: Literal["boost", "penalty", "cap", "floor"]
    value: float  # delta for boost/penalty, limit for cap/floor
    applied_delta: float  # effective change on the final score
    severity: Literal["Major", "Notable", "Minor"]
    cards: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Stats:
    algo_version: str
    curve: dict[str, Any]
    lands: dict[str, Any]
    colors: dict[str, Any]
    castability: dict[str, Any]
    tutors: dict[str, Any]
    interaction: dict[str, Any]
    synergy: dict[str, Any]
    drain: dict[str, Any]
    combos: dict[str, Any]
    pillars: dict[str, float]  # Consistency, Efficiency, Interaction, Win
    power_base: float
    power: float
    drivers: tuple[Driver, ...]
    bracket: int
    bracket_spellbook: int | None
    theme: dict[str, Any]  # primary, secondary, scores
    price_total_cents: int
    price_missing: tuple[str, ...]
    salt_total: float | None  # informational only


@dataclass(frozen=True, slots=True)
class SimStats:
    n_games: int
    seed: int
    keep7_rate: float
    avg_mulligans: float
    p_land_drops: dict[int, float]
    p_land_drops_t4: float
    mana_available: dict[int, float]
    mana_spent_ratio: float
    commander_cast_turn: dict[str, Any]
    p_key_by_turn: dict[int, float]
    p_combo_by_turn: dict[int, float]  # a complete combo is assembled by turn t (docs/05 §4)
    onboard: dict[str, dict[int, float]]
    screw_rate: float
    flood_rate: float
    cards_cast_by_t6: float


@dataclass(frozen=True, slots=True)
class ClassifiedCard:
    """Output of the classifier for one card (docs/03-classification.md)."""

    oracle_id: str
    roles: dict[str, tuple[float, str]] = field(default_factory=dict)  # role -> (intensity, source)
    features: dict[str, float] = field(default_factory=dict)
    mechanics: dict[tuple[str, str], float] = field(
        default_factory=dict
    )  # (mechanic, direction) -> weight


@dataclass(frozen=True, slots=True)
class DeckEntry:
    """A deck row joined with its card and classification (input of the metrics)."""

    card: Card
    qty: int
    board: Literal["commander", "main", "maybe"]
    locked: bool
    roles: dict[str, float]  # role -> intensity
    features: dict[str, float]
    mechanics: dict[tuple[str, str], float]  # (mechanic, direction) -> weight

    def intensity(self, role: Role | str) -> float:
        return self.roles.get(str(role), 0.0)

    def feature(self, name: str) -> float:
        return self.features.get(name, 0.0)

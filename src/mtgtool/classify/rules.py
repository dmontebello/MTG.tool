"""Load ``config/roles_rules.toml`` and ``config/overrides.toml`` (docs/03 §2.3, §4, §6)."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mtgtool.domain.parsing import normalize_name

FLAGS = re.IGNORECASE | re.MULTILINE


class RulesError(Exception):
    """Invalid rules or overrides file."""


@dataclass(frozen=True, slots=True)
class RoleRule:
    role: str
    pattern: re.Pattern[str]
    intensity: float
    types_any: tuple[str, ...]
    types_none: tuple[str, ...]
    exclude_match: re.Pattern[str] | None


@dataclass(frozen=True, slots=True)
class MechanicRule:
    mechanic: str
    direction: str  # "produce" | "consume"
    pattern: re.Pattern[str] | None
    type_pattern: re.Pattern[str] | None
    role: str | None
    min_power: int | None
    weight: float


@dataclass(frozen=True, slots=True)
class TriggerRule:
    code: str
    pattern: re.Pattern[str]


@dataclass(frozen=True, slots=True)
class Override:
    roles: dict[str, float] = field(default_factory=dict)
    features: dict[str, float | str] = field(default_factory=dict)
    mechanics: dict[str, tuple[str, ...]] = field(default_factory=dict)  # direction -> mechanics


@dataclass(frozen=True, slots=True)
class TutorGuard:
    """Patterns that detect a search that only fetches lands (docs/03 §2.1b)."""

    search: re.Pattern[str]
    cut: re.Pattern[str]
    land_object: re.Pattern[str]


@dataclass(frozen=True, slots=True)
class ManaGuard:
    """Detects mana that is only added under a condition (docs/03 §2.1c)."""

    add: re.Pattern[str]
    conditional: re.Pattern[str]
    vehicle_type: str
    vehicle_crew: re.Pattern[str]
    tap_ability: re.Pattern[str]


@dataclass(frozen=True, slots=True)
class Rules:
    roles: tuple[RoleRule, ...]
    mechanics: tuple[MechanicRule, ...]
    drain_triggers: tuple[TriggerRule, ...]
    finisher_text: tuple[re.Pattern[str], ...]
    otag_to_role: dict[str, str]
    tutor_guard: TutorGuard | None = None
    mana_guard: ManaGuard | None = None


def _compile(pattern: str, where: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern, FLAGS)
    except re.error as exc:
        raise RulesError(f"{where}: bad regex {pattern!r}: {exc}") from exc


def load_rules(path: Path) -> Rules:
    """Parse and compile ``roles_rules.toml``."""
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    roles = tuple(
        RoleRule(
            role=r["role"],
            pattern=_compile(r["pattern"], f"rule[{i}]"),
            intensity=float(r["intensity"]),
            types_any=tuple(r.get("types_any", ())),
            types_none=tuple(r.get("types_none", ())),
            exclude_match=_compile(r["exclude_match"], f"rule[{i}].exclude_match")
            if r.get("exclude_match")
            else None,
        )
        for i, r in enumerate(raw.get("rule", []))
    )
    mechanics = []
    for i, m in enumerate(raw.get("mechanic", [])):
        kinds = [k for k in ("pattern", "type_pattern", "role") if k in m]
        if len(kinds) != 1:
            raise RulesError(f"mechanic[{i}]: exactly one of pattern/type_pattern/role is required")
        if m["direction"] not in ("produce", "consume"):
            raise RulesError(f"mechanic[{i}]: bad direction {m['direction']!r}")
        mechanics.append(
            MechanicRule(
                mechanic=m["mechanic"],
                direction=m["direction"],
                pattern=_compile(m["pattern"], f"mechanic[{i}]") if "pattern" in m else None,
                type_pattern=re.compile(m["type_pattern"]) if "type_pattern" in m else None,
                role=m.get("role"),
                min_power=m.get("min_power"),
                weight=float(m.get("weight", 1.0)),
            )
        )
    triggers = tuple(
        TriggerRule(t["code"], _compile(t["pattern"], f"drain_trigger[{i}]"))
        for i, t in enumerate(raw.get("drain_trigger", []))
    )
    finisher = tuple(
        _compile(f["pattern"], f"finisher_text[{i}]")
        for i, f in enumerate(raw.get("finisher_text", []))
    )
    otag_to_role = {str(k): str(v) for k, v in raw.get("otag_to_role", {}).items()}
    guard_raw = raw.get("tutor_guard")
    guard = (
        TutorGuard(
            _compile(guard_raw["search"], "tutor_guard.search"),
            _compile(guard_raw["cut"], "tutor_guard.cut"),
            _compile(guard_raw["land_object"], "tutor_guard.land_object"),
        )
        if guard_raw
        else None
    )
    mana_raw = raw.get("mana_guard")
    mana_guard = (
        ManaGuard(
            _compile(mana_raw["add"], "mana_guard.add"),
            _compile(mana_raw["conditional"], "mana_guard.conditional"),
            str(mana_raw["vehicle_type"]),
            _compile(mana_raw["vehicle_crew"], "mana_guard.vehicle_crew"),
            _compile(mana_raw["tap_ability"], "mana_guard.tap_ability"),
        )
        if mana_raw
        else None
    )
    return Rules(roles, tuple(mechanics), triggers, finisher, otag_to_role, guard, mana_guard)


def load_overrides(path: Path) -> dict[str, Override]:
    """Overrides keyed by normalised card name (full name and front face both resolve)."""
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    result: dict[str, Override] = {}
    for name, entry in raw.items():
        table: Any = entry[0] if isinstance(entry, list) and entry else entry
        if not isinstance(table, dict):
            raise RulesError(f"override {name!r}: expected a table")
        mechanics = {
            direction: tuple(str(x) for x in values)
            for direction, values in dict(table.get("mechanics", {})).items()
        }
        bad = set(mechanics) - {"produce", "consume"}
        if bad:
            raise RulesError(f"override {name!r}: unknown mechanics direction(s) {sorted(bad)}")
        result[normalize_name(name)] = Override(
            roles={str(k): float(v) for k, v in dict(table.get("roles", {})).items()},
            features=dict(table.get("features", {})),
            mechanics=mechanics,
        )
    return result

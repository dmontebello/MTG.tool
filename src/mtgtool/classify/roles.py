"""Role assignment: regex rules + modifiers + overrides (docs/03 §2-3, §6).

Scryfall otags (task E6) raise a role to at least ``classify.otag_base``; the combo-based
FINISHER is applied at deck level (docs/OPEN_QUESTIONS.md).
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field

from mtgtool.classify import features as feat
from mtgtool.classify.rules import ManaGuard, Override, RoleRule, Rules, TutorGuard
from mtgtool.config import Classify
from mtgtool.domain.models import Card, Role

_SENTENCE_BREAK = ".\n"
_TUTOR_TYPES = ("creature", "artifact", "enchantment", "instant", "sorcery")
_ONE_SIDED_RE = re.compile(r"you don't control|opponents control")


@dataclass(slots=True)
class RoleResult:
    """Mutable accumulator used while classifying one card."""

    roles: dict[str, tuple[float, str]] = field(default_factory=dict)  # role -> (intensity, source)
    features: dict[str, float] = field(default_factory=dict)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(ch, 0, start) for ch in _SENTENCE_BREAK) + 1
    rights = [i for ch in _SENTENCE_BREAK if (i := text.find(ch, end)) != -1]
    return text[left : min(rights) if rights else len(text)]


def _rule_applies(rule: RoleRule, type_line: str) -> bool:
    if rule.types_any and not any(t in type_line for t in rule.types_any):
        return False
    return not any(t in type_line for t in rule.types_none)


def _matches(
    rules: Rules, text: str, type_line: str
) -> dict[str, list[tuple[RoleRule, re.Match[str]]]]:
    found: dict[str, list[tuple[RoleRule, re.Match[str]]]] = {}
    for rule in rules.roles:
        if not _rule_applies(rule, type_line):
            continue
        for match in rule.pattern.finditer(text):
            if rule.exclude_match and rule.exclude_match.search(match.group(0)):
                continue
            found.setdefault(rule.role, []).append((rule, match))
    return found


def tutor_scope_key(match_text: str) -> str:
    """Which ``classify.tutor_scope`` entry applies to a tutor match."""
    for word in _TUTOR_TYPES:
        if re.search(rf"\b{word}\b", match_text):
            return word
    if re.search(r"\b(planeswalker|permanent)\b", match_text):
        return "other"
    return "card"


def tutor_dest_key(sentence: str) -> str:
    if "onto the battlefield" in sentence:
        return "battlefield"
    if "top of your library" in sentence or "on top" in sentence:
        return "top"
    return "hand"


def removal_scope_key(match_text: str) -> str:
    if "damage" in match_text:
        return "damage"
    if "permanent" in match_text:
        return "permanent"
    for word in ("creature", "planeswalker", "artifact", "enchantment"):
        if word in match_text:
            return word
    return "permanent"


GENERIC_RAMP_TAG = "ramp"  # refined by card type (docs/03 §2.2, §3.1)
SPECIFIC_RAMP_TAGS = frozenset({"mana rock", "mana dork", "land ramp", "ritual"})


def roles_from_otags(card: Card, text: str, otags: Collection[str], rules: Rules) -> set[str]:
    """Roles implied by the Scryfall otags of a card (docs/03 §2.2). Lands only get ``LAND``.

    Refinements (docs/03 §2.1b, docs/OPEN_QUESTIONS.md): generic ``ramp`` is refined by type only
    when no specific ramp tag is present; a board wipe is not also spot removal. The land-only
    TUTOR guard and the regex-exclusion check run in :func:`assign_roles`.
    """
    if card.is_land:
        return set()
    mapping = rules.otag_to_role
    roles: set[str] = set()
    for tag in otags:
        role = mapping.get(tag)
        if role is None:
            continue
        if tag == GENERIC_RAMP_TAG:
            if SPECIFIC_RAMP_TAGS & set(otags):
                continue
            if "Artifact" in card.type_line:
                role = str(Role.RAMP_ROCK)
            elif "Creature" in card.type_line:
                role = str(Role.RAMP_DORK)
            elif "Instant" in card.type_line or "Sorcery" in card.type_line:
                role = str(Role.RAMP_RITUAL)
            else:
                role = str(Role.RAMP_LAND)
        roles.add(role)
    if str(Role.BOARD_WIPE) in roles:
        roles.discard(str(Role.REMOVAL))
    return roles


def searches_only_lands(text: str, guard: TutorGuard | None) -> bool:
    """True if the card searches its library and every searched object is made of lands only."""
    if guard is None:
        return False
    objects = [
        guard.cut.split(m.group(1), maxsplit=1)[0].strip() for m in guard.search.finditer(text)
    ]
    return bool(objects) and all(guard.land_object.fullmatch(o) for o in objects)


def only_conditional_mana(card: Card, text: str, guard: ManaGuard | None) -> bool:
    """True if EVERY mana-adding effect needs an attack/block/damage/tap (docs/03 §2.1c).

    ``{T}: Add``, ETB mana, upkeep mana and rituals are not conditional, so they never match.
    """
    if guard is None:
        return False
    lines = [line for line in text.split("\n") if guard.add.search(line)]
    if not lines:
        return False
    crewed = guard.vehicle_type in card.type_line and bool(guard.vehicle_crew.search(text))
    return all(
        guard.conditional.search(line) or (crewed and not guard.tap_ability.search(line))
        for line in lines
    )


def excluded_by_rules(role: str, text: str, type_line: str, rules: Rules) -> bool:
    """A regex rule of ``role`` matches only in the form its own ``exclude_match`` rules out."""
    for rule in rules.roles:
        if rule.role != role or rule.exclude_match is None or not _rule_applies(rule, type_line):
            continue
        for match in rule.pattern.finditer(text):
            if rule.exclude_match.search(match.group(0)):
                return True
    return False


def assign_roles(
    card: Card,
    text: str,
    cfg: Classify,
    rules: Rules,
    trigger_codes: tuple[str, ...],
    otag_roles: Collection[str] = (),
) -> RoleResult:
    """Roles (with intensity) and numeric features for one card, before overrides.

    ``otag_roles`` come from Scryfall tags: their base intensity is ``classify.otag_base``; when a
    regex also matches, the larger of the two is used and the source is ``otag`` (docs/03 §2.1).
    """
    result = RoleResult()
    found = _matches(rules, text, card.type_line)
    # docs/03 §2.1b: a tag-derived role stays only if it does not contradict an explicit exclusion
    # of the regex rules (e.g. a TUTOR whose search is the excluded "land card" one)
    otag_roles = {
        role
        for role in otag_roles
        if role in found or not excluded_by_rules(role, text, card.type_line, rules)
    }
    tapped = feat.enters_tapped(text)
    produced = feat.mana_produced(text, cfg.mana_words)
    instant = feat.is_instant_speed(card)
    repeatable = feat.is_repeatable(text)
    cmc = card.cmc
    x_amt = cfg.x_amount

    def put(role: Role | str, intensity: float, source: str = "regex") -> None:
        value = _clamp(intensity)
        if value > 0:
            result.roles[str(role)] = (value, source)

    if card.is_land:
        put(Role.LAND, cfg.land_intensity)

    for role in sorted(set(found) | set(otag_roles)):
        from_otag = role in otag_roles
        floor = cfg.otag_base if from_otag else 0.0
        pairs: list[tuple[float, re.Match[str] | None]] = [
            (max(rule.intensity, floor), m) for rule, m in found.get(role, [])
        ] or [(floor, None)]
        source = "otag" if from_otag else "regex"
        if role == Role.TUTOR:
            best, best_scope, best_dest = 0.0, 1.0, 1.0
            for base, m in pairs:
                scope = cfg.tutor_scope[tutor_scope_key(m.group(0)) if m else "card"]
                dest = cfg.tutor_dest[
                    tutor_dest_key(_sentence(text, m.start(), m.end())) if m else "hand"
                ]
                if base * scope * dest > best:
                    best, best_scope, best_dest = base * scope * dest, scope, dest
            if cmc <= cfg.tutor_cmc_low:
                best *= cfg.tutor_cheap_mult
            put(role, best, source)
            result.features["tutor_scope"] = best_scope
            result.features["tutor_dest"] = best_dest
        elif role == Role.REMOVAL:
            best, best_scope, best_text = 0.0, 1.0, ""
            for base, m in pairs:
                scope = cfg.removal_scope[removal_scope_key(m.group(0)) if m else "permanent"]
                if base * scope > best:
                    best, best_scope, best_text = base * scope, scope, m.group(0) if m else ""
            if instant:
                best *= cfg.removal_instant_mult
            if cmc <= cfg.removal_cheap_cmc:
                best *= cfg.removal_cheap_mult
            if "exile" in best_text:
                best *= cfg.removal_exile_mult
            put(role, best, source)
            result.features["removal_scope"] = best_scope
        elif role == Role.BOARD_WIPE:
            best = max(base for base, _ in pairs)
            if _ONE_SIDED_RE.search(text):
                best *= cfg.wipe_onesided_mult
            put(role, best, source)
        elif role == Role.DRAW:
            amount_cards = max(
                (
                    feat.draw_amount(m.group(0), cfg.number_words, cfg.draw_x_amount)
                    for _, m in pairs
                    if m
                ),
                default=1,
            )
            base = max(b for b, _ in pairs)
            if repeatable:
                value = max(base, cfg.draw_repeatable_min)
            else:
                value = min(1.0, cfg.draw_per_card * amount_cards + cfg.draw_base)
            put(role, value, source)
            result.features["draw_amount"] = float(amount_cards)
        elif role in (Role.RAMP_ROCK, Role.RAMP_DORK):
            base = max(b for b, _ in pairs)
            put(
                role,
                base * _clamp(produced / cfg.ramp_mana_div, cfg.ramp_mult_min, cfg.ramp_mult_max),
                source,
            )
        else:
            put(role, max(b for b, _ in pairs), source)

    conditional_mana = only_conditional_mana(card, text, rules.mana_guard)
    if conditional_mana:  # docs/03 §2.1c: mana only when attacking is not ramp
        for role in (Role.FAST_MANA, Role.RAMP_ROCK, Role.RAMP_DORK):
            result.roles.pop(str(role), None)

    if str(Role.TUTOR) in result.roles and searches_only_lands(text, rules.tutor_guard):
        del result.roles[str(Role.TUTOR)]  # fetching only lands is ramp, not a tutor
        result.features.pop("tutor_scope", None)
        result.features.pop("tutor_dest", None)

    # ---- plain numeric features (stored only when non-zero)
    numeric: dict[str, float] = {
        "is_instant_speed": float(instant),
        "is_repeatable": float(repeatable),
        "mana_produced": float(produced),
        "enters_tapped": float(tapped),
        "land_colors": float(feat.land_colors(card)),
    }
    if produced:
        numeric["mana_net_first_turn"] = float(feat.mana_net_first_turn(card, produced, tapped))
    if Role.LIFEGAIN in result.roles:
        numeric["lifegain_amount"] = float(feat.lifegain_amount(text, x_amt))
        if repeatable:  # lifegain engines feed LIFEGAIN-triggered drain (docs/04 §7)
            numeric["drain_trigger"] = float(
                drain_trigger_code(text, repeatable, rules, trigger_codes)
            )
    if Role.DRAIN in result.roles:
        numeric["drain_amount"] = float(feat.drain_amount(text, x_amt))
        numeric["drain_trigger"] = float(drain_trigger_code(text, repeatable, rules, trigger_codes))
    result.features.update({k: v for k, v in numeric.items() if v != 0})

    # ---- FAST_MANA (docs/03 §3.1): usable mana on the turn it enters; lands excluded
    net = result.features.get("mana_net_first_turn", 0.0)
    if (
        not card.is_land
        and not conditional_mana
        and produced >= 1
        and (net >= cfg.fast_mana_net_min or cmc == 0)
    ):
        put(Role.FAST_MANA, cfg.fast_mana_intensity)

    _assign_finisher(card, text, cfg, rules, result)
    return result


def drain_trigger_code(
    text: str, repeatable: bool, rules: Rules, trigger_codes: tuple[str, ...]
) -> int:
    """1-based index of the drain trigger in ``[drain.trigger_rate]`` order (0 = none).

    Unmatched triggers fall back to ONESHOT.
    """
    code = "ONESHOT"
    for trig in rules.drain_triggers:
        if trig.pattern.search(text):
            code = trig.code
            break
    return trigger_codes.index(code) + 1 if code in trigger_codes else 0


def _power(card: Card) -> int | None:
    try:
        return int(card.power) if card.power is not None else None
    except ValueError:
        return None


def _assign_finisher(
    card: Card, text: str, cfg: Classify, rules: Rules, result: RoleResult
) -> None:
    fin = cfg.finisher
    value = 0.0
    if any(p.search(text) for p in rules.finisher_text):
        value = max(value, fin.text_intensity)
    if Role.DRAIN in result.roles and result.features.get("is_repeatable"):
        value = max(value, fin.drain_repeatable_intensity)
    power = _power(card)
    if "Creature" in card.type_line and power is not None:
        evasive = (
            any(k.lower() in fin.evasive_keywords for k in card.keywords)
            or fin.unblockable_text in text
        )
        if power >= fin.big_power or (power >= fin.evasive_power and evasive):
            value = max(value, fin.big_intensity)
    if value > 0:
        result.roles[str(Role.FINISHER)] = (_clamp(value), "regex")


def apply_override(result: RoleResult, override: Override, trigger_codes: tuple[str, ...]) -> None:
    """Replace roles/features named by the override (intensity 0 removes the role)."""
    valid = {str(r) for r in Role}
    for role, intensity in override.roles.items():
        if role not in valid:
            raise ValueError(f"override: unknown role {role!r}")
        if intensity <= 0:
            result.roles.pop(role, None)
        else:
            result.roles[role] = (_clamp(intensity), "override")
    for name, value in override.features.items():
        if isinstance(value, str):
            if name != "drain_trigger" or value not in trigger_codes:
                raise ValueError(f"override: bad value {value!r} for feature {name!r}")
            result.features[name] = float(trigger_codes.index(value) + 1)
        else:
            result.features[name] = float(value)

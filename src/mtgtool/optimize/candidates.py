"""Candidate pool and linear card value v_c (docs/06 §2-3)."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from mtgtool.classify.theme import ThemeResult, is_on_theme
from mtgtool.config import Config, Opt
from mtgtool.db import repo_cards, repo_edhrec, repo_prices
from mtgtool.decks.data import load_entries
from mtgtool.domain.models import DeckCard, DeckEntry, Role
from mtgtool.domain.parsing import normalize_name
from mtgtool.metrics.assemble import FullReport
from mtgtool.metrics.castability import card_castability
from mtgtool.metrics.common import commander_identity, main_entries, sat
from mtgtool.metrics.synergy import SynergyTotals, external_syn_raw, synergy_totals

ROLE_POOL = (
    Role.RAMP_ROCK,
    Role.RAMP_LAND,
    Role.DRAW,
    Role.TUTOR,
    Role.REMOVAL,
    Role.BOARD_WIPE,
    Role.PROTECTION,
)
BASIC_NAMES = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
LAND_PRICE_DIVISOR = 20  # docs/06 §2.5: non-basic lands up to B / 20


@dataclass(frozen=True, slots=True)
class Candidate:
    entry: DeckEntry  # main board, qty 1
    price_cents: int
    value: float  # v_c
    in_base: bool  # the card is in V0
    on_theme: bool
    locked: bool = False

    @property
    def oracle_id(self) -> str:
        return self.entry.card.oracle_id


@dataclass(frozen=True, slots=True)
class BasicLand:
    color: str
    entry: DeckEntry
    price_cents: int
    in_base: int  # copies in V0


@dataclass(frozen=True, slots=True)
class Pool:
    candidates: tuple[Candidate, ...]
    basics: tuple[BasicLand, ...]
    commander_price_cents: int
    budget_cents: int
    identity: tuple[str, ...]
    banned: frozenset[str] = field(default_factory=frozenset)


def load_user_exclude(path: Path) -> frozenset[str]:
    """Normalised card names from ``config/user_exclude.txt``."""
    if not path.exists():
        return frozenset()
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return frozenset(normalize_name(n) for n in lines if n and not n.startswith("#"))


def role_part(entry: DeckEntry, castability: float, opt: Opt) -> float:
    """``Σ_r role_weight[r] × int(c,r) × castability^0.5`` (lands count with castability 1)."""
    cast = 1.0 if entry.card.is_land else castability
    default = opt.role_weight["default"]
    return sum(
        opt.role_weight.get(r, default) * i * math.sqrt(cast) for r, i in entry.roles.items()
    )


_CONDITIONAL_TAPPED_RE = re.compile(r"tapped unless|you may pay \d+ life|if you don't")
_FETCH_RE = re.compile(
    r"search your library for (?:an? |up to \w+ )?"
    r"((?:basic )?land|(?:(?:basic )?(?:plains|island|swamp|mountain|forest)(?: or )?)+)"
    r"(?: cards?)?[^.]*?put (?:it|that card|them) onto the battlefield( tapped)?"
)
_FETCH_UNTAP_RE = re.compile(r"\buntap\b|\bunless\b")
_TAP_MANA_RE = re.compile(r"^\{t\}(?:, pay \d+ life)?: add ([^\n]*)", re.MULTILINE)
_RESTRICTED_RE = re.compile(r"activate (?:this ability )?only|spend this mana only|only if")
_COLOR_SYMBOL_RE = re.compile(r"\{([wubrg])\}")
_ANY_COLOR = "one mana of any color"
_OPPONENT_LANDS = "an opponent controls could produce"
_BASIC_TYPE_COLOR = {"plains": "W", "island": "U", "swamp": "B", "mountain": "R", "forest": "G"}


def enters_tapped_always(entry: DeckEntry) -> bool:
    """Enters tapped with no way around it (check/fast/shock/battle lands do not count)."""
    if entry.feature("enters_tapped") <= 0:
        return False
    return not _CONDITIONAL_TAPPED_RE.search(entry.card.oracle_text.lower())


def tap_colors(entry: DeckEntry, identity: Sequence[str]) -> frozenset[str]:
    """Colours a land adds with a plain ``{T}`` ability (``{T}, Pay N life`` too), in ``identity``.

    ``produced_mana`` also lists colours behind costs ("{1}, {T}: any color", sacrifice): they do
    not make a land a reliable fixer. "Any color an opponent's land could produce" counts as none.
    """
    found: set[str] = set()
    for effect in _TAP_MANA_RE.findall(entry.card.oracle_text.lower()):
        if _OPPONENT_LANDS in effect or _RESTRICTED_RE.search(effect):
            continue
        if _ANY_COLOR in effect:
            found.update(identity)
        found.update(c.upper() for c in _COLOR_SYMBOL_RE.findall(effect))
    return frozenset(found) & set(identity)


def basic_fetch(entry: DeckEntry, identity: Sequence[str]) -> tuple[frozenset[str], bool]:
    """Colours a land can fetch onto the battlefield, and whether the fetched land is tapped.

    docs/06 §3 (O6): ``basic land card`` = every colour of ``identity``; named types = theirs.
    The fetched land counts as tapped only if it is put onto the battlefield tapped for sure
    (Evolving Wilds, Terramorphic Expanse: yes; Fabled Passage may untap it, pay-life fetches: no).
    """
    text = entry.card.oracle_text.lower()
    match = _FETCH_RE.search(text) if entry.card.is_land else None
    if match is None:
        return frozenset(), False
    kind = match.group(1)
    if kind.endswith("land"):
        colors = frozenset(identity)
    else:
        colors = frozenset(c for t, c in _BASIC_TYPE_COLOR.items() if t in kind) & set(identity)
    tapped = bool(match.group(2)) and not _FETCH_UNTAP_RE.search(text[match.end() :])
    return colors, tapped


def land_value(
    entry: DeckEntry,
    *,
    identity: Sequence[str],
    edhrec: tuple[float, float] | None,
    opt: Opt,
) -> float:
    """``v_land`` of docs/06 §3 (rev. O6): base, fixing, tapped, strong roles; no theme/synergy.

    RAMP_LAND does not count as a role here: for a land it only says "fetches a land", which the
    fetched colours and the tapped penalty already price.

    EDHREC inclusion counts (``opt.land.w_incl``) only for a land that already has an advantage; a
    non-basic land starts ``opt.land.nonbasic_penalty`` below a basic one.
    """
    land = opt.land
    fetched, fetch_tapped = basic_fetch(entry, identity)
    produced = tap_colors(entry, identity) | fetched
    tapped = enters_tapped_always(entry) or fetch_tapped
    role_bonus = sum(
        opt.role_weight.get(r, opt.role_weight["default"]) * i
        for r, i in entry.roles.items()
        if r not in (str(Role.LAND), str(Role.RAMP_LAND)) and i >= land.role_min
    )
    fixing = land.w_fix * max(0, len(produced) - 1)
    value = (
        land.base
        + fixing
        - land.w_tapped * (1.0 if tapped else 0.0)
        + role_bonus
        - (0.0 if entry.card.is_basic else land.nonbasic_penalty)
    )
    if edhrec and (len(produced) >= 2 or role_bonus > 0):
        value += land.w_incl * edhrec[0]
    return value


def card_value(
    entry: DeckEntry,
    *,
    castability: float,
    edhrec: tuple[float, float] | None,
    on_theme: bool,
    syn_card: float,
    opt: Opt,
    identity: Sequence[str] = (),
) -> float:
    """Linear value ``v_c`` of a card in the context of V0 (docs/06 §3).

    Lands (basic ones too) use :func:`land_value`, not the spell formula.
    """
    if entry.card.is_land:
        return land_value(entry, identity=identity, edhrec=edhrec, opt=opt)
    inclusion, synergy = edhrec if edhrec else (0.0, 0.0)
    return (
        role_part(entry, castability, opt)
        + opt.w_incl * inclusion
        + opt.w_syn * max(0.0, synergy)
        + opt.w_theme * (1.0 if on_theme else 0.0)
        + opt.w_internal * syn_card
        + opt.w_gc * (1.0 if entry.card.is_game_changer else 0.0)
    )


def _in_identity(card_identity: Sequence[str], identity: Sequence[str]) -> bool:
    return set(card_identity) <= set(identity)


def build_pool(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    base_cards: Sequence[DeckCard],
    base_entries: Sequence[DeckEntry],
    report: FullReport,
    budget_cents: int,
    banned: frozenset[str],
    *,
    include_roles: Sequence[str] | None = None,
) -> Pool:
    """Candidate cards (with price and ``v_c``) and basic lands for the optimizer.

    ``include_roles`` (``deck suggest --role``) restricts the pool to cards with one of the roles.
    """
    opt = cfg.opt
    identity = commander_identity(base_entries)
    commander = next(e for e in base_entries if e.board == "commander")
    base_main = {e.card.oracle_id: e for e in main_entries(base_entries)}
    slug = deck["commander_slug"]
    edhrec = repo_edhrec.card_stats(conn, slug)
    profiles = repo_edhrec.theme_profiles(conn, slug)
    theme = report.theme
    wanted: dict[str, None] = {oid: None for oid, e in base_main.items() if not e.card.is_basic}
    for oid, (inclusion, _syn) in edhrec.items():  # 2. EDHREC commander lists
        if inclusion >= opt.min_inclusion:
            wanted.setdefault(oid, None)
    for name in ([theme.primary] if theme.primary else []) + list(theme.secondary):  # 3.
        for oid, (inclusion, _syn) in profiles.get(name, {}).items():
            if inclusion >= opt.theme_min_inclusion:
                wanted.setdefault(oid, None)
    for role in ROLE_POOL:  # 4. cheap staples per role
        in_colors = [
            r["oracle_id"]
            for r in conn.execute(
                "SELECT c.oracle_id, c.color_identity FROM card_role r JOIN card c "
                "USING (oracle_id) WHERE r.role = ? AND c.legal_commander = 1 "
                "ORDER BY r.intensity DESC, c.oracle_id",
                (str(role),),
            )
            if _in_identity(json.loads(r["color_identity"]), identity)
        ]
        role_prices = repo_prices.reference_prices(conn, cfg, in_colors)
        cheap = [o for o in in_colors if (role_prices[o] or opt.cheap_cents + 1) <= opt.cheap_cents]
        for oid in cheap[: opt.per_role_extra]:
            wanted.setdefault(oid, None)
    land_cap = budget_cents // LAND_PRICE_DIVISOR  # 5. non-basic lands
    for r in conn.execute(
        "SELECT oracle_id, color_identity FROM card WHERE is_land = 1 AND is_basic = 0 "
        "AND legal_commander = 1"
    ):
        if _in_identity(json.loads(r["color_identity"]), identity):
            wanted.setdefault(r["oracle_id"], None)
    wanted.pop(commander.card.oracle_id, None)

    prices = {
        oid: cents
        for oid, cents in repo_prices.reference_prices(conn, cfg, list(wanted)).items()
        if cents is not None
    }
    ids = [o for o in wanted if o in prices]
    entries = load_entries(conn, [DeckCard(o, 1, "main") for o in ids])
    sources = report.base.lands.sources
    mana_sources = report.base.castability.land_slots
    totals: SynergyTotals = synergy_totals(base_entries, cfg.metrics)
    locked = {c.oracle_id for c in base_cards if c.locked}
    allowed = set(identity)
    primary_profile = profiles.get(theme.primary or "", {})
    chosen = theme.source == "chosen"  # several themes: on theme for at least one of them
    other_profiles = [profiles.get(t) for t in theme.secondary] if chosen else []
    candidates: list[Candidate] = []
    for e in entries:
        card = e.card
        if card.is_basic or not card.legal_commander or not set(card.color_identity) <= allowed:
            continue
        if normalize_name(card.name) in banned:
            continue
        if card.is_land and card.oracle_id not in base_main and prices[card.oracle_id] > land_cap:
            continue
        if include_roles and not any(e.intensity(r) > 0 for r in include_roles):
            continue
        in_base = card.oracle_id in base_main
        cast = (
            report.base.castability.by_card.get(card.oracle_id)
            if in_base
            else card_castability(card, sources, mana_sources, cfg.metrics)
        )
        raw = (
            report.synergy.syn_raw.get(card.oracle_id, 0.0)
            if in_base
            else external_syn_raw(e, totals)
        )
        on_theme = is_on_theme(
            e,
            theme.primary,
            primary_profile,
            theme.mechanic,
            cfg.theme.on_theme_min_inclusion,
            other_profiles,
            theme.mechanics if chosen else (),
        )
        value = card_value(
            e,
            castability=1.0 if cast is None else cast,
            edhrec=edhrec.get(card.oracle_id),
            on_theme=on_theme,
            syn_card=sat(raw, cfg.metrics.syn_k),
            opt=opt,
            identity=identity,
        )
        candidates.append(
            Candidate(
                e, int(prices[card.oracle_id]), value, in_base, on_theme, card.oracle_id in locked
            )
        )
    base_part = [c for c in candidates if c.in_base]
    extra = sorted((c for c in candidates if not c.in_base), key=lambda c: (-c.value, c.oracle_id))
    kept = base_part + extra[: max(0, opt.max_pool - len(base_part))]
    return Pool(
        candidates=tuple(sorted(kept, key=lambda c: c.oracle_id)),
        basics=_basics(conn, cfg, identity, base_main),
        commander_price_cents=repo_prices.reference_prices(conn, cfg, [commander.card.oracle_id])[
            commander.card.oracle_id
        ]
        or 0,
        budget_cents=budget_cents,
        identity=identity,
        banned=banned,
    )


def _basics(
    conn: sqlite3.Connection,
    cfg: Config,
    identity: Sequence[str],
    base_main: Mapping[str, DeckEntry],
) -> tuple[BasicLand, ...]:
    result: list[BasicLand] = []
    for color in identity:
        card = repo_cards.find_card(conn, BASIC_NAMES[color])
        if card is None:
            continue
        entry = load_entries(conn, [DeckCard(card.oracle_id, 1, "main")])[0]
        base = base_main.get(card.oracle_id)
        result.append(BasicLand(color, entry, cfg.prices.basic_land_cents, base.qty if base else 0))
    return tuple(result)


__all__ = ["BasicLand", "Candidate", "Pool", "ThemeResult", "build_pool", "card_value"]

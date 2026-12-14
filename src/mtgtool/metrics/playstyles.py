"""Playstyle tags loaded from ``config/playstyles.toml`` and their effect (docs/06 §8). Pure.

A tag is chosen by the user, never by the tool (AGENTS.md rule 9). Active tags multiply the weights
of the four pillars in the local search objective and the weight of roles in the candidates' value.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from mtgtool.config import Config
from mtgtool.domain.models import Role
from mtgtool.metrics.goals import Goal, GoalError, check_goal
from mtgtool.metrics.pillars import PILLAR_NAMES


class PlaystyleError(ValueError):
    """``playstyles.toml`` is malformed."""


@dataclass(frozen=True, slots=True)
class Playstyle:
    key: str
    label: str
    pillar_weights: Mapping[str, float]
    role_boost: Mapping[str, float]
    default_goals: tuple[Goal, ...]


@dataclass(frozen=True, slots=True)
class Playstyles:
    styles: Mapping[str, Playstyle]  # in file order
    theme_map: Mapping[str, tuple[str, ...]]  # EDHREC theme -> tag keys


@dataclass(frozen=True, slots=True)
class GoalEffect:
    """What a deck's playstyles and goals change in the optimizer (docs/06 §8)."""

    pillar_weights: Mapping[str, float]  # one per pillar, 1.0 without tags
    role_boost: Mapping[str, float]  # only the roles that some active tag boosts
    goals: tuple[Goal, ...]
    tags: tuple[str, ...] = ()  # the active playstyle keys

    @property
    def active(self) -> bool:
        return bool(self.goals) or any(w != 1.0 for w in self.pillar_weights.values())


NEUTRAL = GoalEffect(dict.fromkeys(PILLAR_NAMES, 1.0), {}, ())


def _goal(raw: Mapping[str, Any], where: str) -> Goal:
    try:
        return check_goal(Goal(raw["metric"], raw.get("min"), raw.get("max")))
    except (KeyError, GoalError) as exc:
        raise PlaystyleError(f"{where}: {exc}") from exc


def load_playstyles(path: Path) -> Playstyles:
    """Parse ``playstyles.toml``; unknown pillars, roles or metrics are errors."""
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    theme_map = {k: tuple(v) for k, v in raw.pop("theme_to_playstyle", {}).items()}
    styles: dict[str, Playstyle] = {}
    roles = {str(r) for r in Role}
    for key, body in raw.items():
        weights = dict(body.get("pillar_weights", {}))
        boosts = dict(body.get("role_boost", {}))
        if set(weights) - set(PILLAR_NAMES):
            raise PlaystyleError(f"{key}: unknown pillar in pillar_weights")
        if set(boosts) - roles:
            raise PlaystyleError(f"{key}: unknown role in role_boost")
        styles[key] = Playstyle(
            key,
            str(body["label_it"]),
            weights,
            boosts,
            tuple(_goal(g, f"{key}.default_goals") for g in body.get("default_goals", [])),
        )
    for theme, tags in theme_map.items():
        if set(tags) - styles.keys():
            raise PlaystyleError(f"theme_to_playstyle[{theme!r}]: unknown tag")
    return Playstyles(styles, theme_map)


def combine(
    styles: Playstyles, tags: Sequence[str], goals: Sequence[Goal], cfg: Config
) -> GoalEffect:
    """Product of the active tags' weights (limited by ``[goals]``), plus the deck's goals."""
    low, high = cfg.goals.pillar_weight_min, cfg.goals.pillar_weight_max
    pillars = dict.fromkeys(PILLAR_NAMES, 1.0)
    boosts: dict[str, float] = {}
    for tag in tags:
        style = styles.styles[tag]
        for pillar, weight in style.pillar_weights.items():
            pillars[pillar] *= weight
        for role, boost in style.role_boost.items():
            boosts[role] = boosts.get(role, 1.0) * boost
    top = cfg.goals.role_boost_max
    return GoalEffect(
        {p: min(high, max(low, w)) for p, w in pillars.items()},
        {r: min(top, max(1 / top, b)) for r, b in boosts.items()},
        tuple(goals),
        tuple(tags),
    )


def boosted(cfg: Config, effect: GoalEffect | None) -> Config:
    """``cfg`` with ``opt.role_weight[r]`` multiplied by the active tags' boost (docs/06 §8.2)."""
    if effect is None or not effect.role_boost:
        return cfg
    weights = dict(cfg.opt.role_weight)
    default = weights["default"]
    for role, boost in effect.role_boost.items():
        weights[role] = weights.get(role, default) * boost
    return replace(cfg, opt=replace(cfg.opt, role_weight=weights))

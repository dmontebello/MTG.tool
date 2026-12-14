"""Deck goals and playstyles chosen by the user (docs/04 §16, docs/06 §8).

Goals belong to the deck, not to a version. Nothing here creates or saves a deck version: the
tool shows the user's goals against the numbers of a version (AGENTS.md rule 9).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mtgtool.config import resolve_path
from mtgtool.decks.pipeline import ensure_stats, load_saved
from mtgtool.metrics.goals import (
    REGISTRY,
    UNKNOWN,
    Goal,
    GoalError,
    GoalResult,
    check_goal,
    evaluate_goal,
    values_from_payload,
)
from mtgtool.metrics.playstyles import GoalEffect, Playstyle, PlaystyleError, Playstyles, combine
from mtgtool.metrics.playstyles import load_playstyles as _load_playstyles
from mtgtool.services.decks import load_deck, require_deck
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


@dataclass(frozen=True, slots=True)
class DeckGoals:
    playstyles: tuple[str, ...] = ()
    goals: tuple[Goal, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.playstyles and not self.goals


@dataclass(frozen=True, slots=True)
class GoalStatus:
    """A goal against one version: value, band, score and state (``ok``/``off``/``unknown``)."""

    metric: str
    label: str  # Italian name, the commander's name filled in
    unit: str
    value: float | None
    lo: float | None
    hi: float | None
    score: float | None
    state: str


def playstyles(session: Session) -> Playstyles:
    """The playstyle tags of ``config/playstyles.toml``."""
    try:
        return _load_playstyles(Path(resolve_path(session.cfg.paths.playstyles)))
    except (PlaystyleError, OSError, KeyError) as exc:
        raise ServiceError(f"playstyles: {exc}") from exc


def get(session: Session, name: str) -> DeckGoals:
    """The goals saved for a deck (none until the user saves some)."""
    deck = require_deck(session, name)
    row = session.conn.execute(
        "SELECT playstyles, goals FROM deck_goal WHERE deck_id = ?", (deck["deck_id"],)
    ).fetchone()
    if row is None:
        return DeckGoals()
    goals: list[Goal] = []
    for g in json.loads(row["goals"]):
        try:
            goals.append(check_goal(Goal(g["metric"], g.get("min"), g.get("max"))))
        except (GoalError, KeyError):
            continue  # a goal of an older format is dropped, the deck still opens
    known = playstyles(session).styles
    tags = tuple(t for t in json.loads(row["playstyles"]) if t in known)
    return DeckGoals(tags, tuple(goals))


def set_goals(session: Session, name: str, tags: Sequence[str], goals: Sequence[Goal]) -> DeckGoals:
    """Save the user's playstyles and goals for the deck (replaces what was there)."""
    deck = require_deck(session, name)
    known = playstyles(session).styles
    unknown = [t for t in tags if t not in known]
    if unknown:
        raise ServiceError(f"unknown playstyle: {', '.join(unknown)} (known: {', '.join(known)})")
    if len({g.metric for g in goals}) != len(goals):
        raise ServiceError("a metric can have only one goal")
    try:
        checked = tuple(check_goal(g) for g in goals)
    except GoalError as exc:
        raise ServiceError(str(exc)) from exc
    unique_tags = tuple(dict.fromkeys(tags))
    payload = [{"metric": g.metric, "min": g.lo, "max": g.hi} for g in checked]
    with session.conn:
        session.conn.execute(
            "INSERT INTO deck_goal(deck_id, playstyles, goals, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(deck_id) DO UPDATE SET playstyles = excluded.playstyles, "
            "goals = excluded.goals, updated_at = excluded.updated_at",
            (
                deck["deck_id"],
                json.dumps(list(unique_tags)),
                json.dumps(payload),
                datetime.now(UTC).isoformat(),
            ),
        )
    return DeckGoals(unique_tags, checked)


def evaluate(session: Session, name: str, version: int | None = None) -> list[GoalStatus]:
    """The deck's goals against a version, in the order the user keeps them.

    Uses the stored stats and simulation of the version; metrics that need the simulation are grey
    when there is none (the simulation is never started from here).
    """
    saved = get(session, name)
    deck = load_deck(session, name, version)
    payload = load_saved(session.conn, deck.deck["deck_id"], deck.version, simulated=True)
    if payload is None:
        payload = ensure_stats(session.conn, session.cfg, deck.deck, deck.version, simulated=False)
    values = values_from_payload(payload, deck.entries, session.cfg)
    commander = next((e.card.name for e in deck.entries if e.board == "commander"), "Comandante")
    result: list[GoalStatus] = []
    for goal in saved.goals:
        r: GoalResult = evaluate_goal(goal, values, session.cfg)
        metric = REGISTRY[goal.metric]
        result.append(
            GoalStatus(
                goal.metric,
                metric.label.replace("{commander}", commander.split(",")[0]),
                metric.unit,
                r.value,
                goal.lo,
                goal.hi,
                r.score,
                r.state if r.value is not None else UNKNOWN,
            )
        )
    return result


def proposed_playstyles(session: Session, name: str) -> list[str]:
    """Tags that fit the deck's EDHREC themes. They are only SHOWN: the user activates them."""
    deck = load_deck(session, name)
    payload = ensure_stats(session.conn, session.cfg, deck.deck, deck.version, simulated=False)
    theme: dict[str, Any] = dict(payload.get("theme") or {})  # type: ignore[call-overload]
    names = [t for t in [theme.get("primary"), *theme.get("secondary", [])] if t]
    table = playstyles(session).theme_map
    proposed: dict[str, None] = {}
    for theme_name in names:
        for tag in table.get(str(theme_name), ()):
            proposed.setdefault(tag, None)
    return list(proposed)


def effect(session: Session, name: str) -> GoalEffect:
    """What the deck's saved playstyles and goals change in the optimizer."""
    saved = get(session, name)
    return combine(playstyles(session), saved.playstyles, saved.goals, session.cfg)


def style(session: Session, key: str) -> Playstyle:
    return playstyles(session).styles[key]


set = set_goals

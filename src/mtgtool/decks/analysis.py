"""Glue between the database and the pure analysis functions."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from mtgtool.classify.theme import ThemeResult, compute_theme
from mtgtool.config import Config
from mtgtool.db import repo_decks, repo_edhrec
from mtgtool.domain.models import DeckEntry


def theme_for_deck(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    entries: Sequence[DeckEntry],
    chosen: Sequence[str] | None = None,
) -> ThemeResult:
    """Theme of a deck: EDHREC profiles when synced, mechanic fallback otherwise."""
    slug = deck["commander_slug"]
    commander = repo_edhrec.get_commander(conn, slug)
    profiles = repo_edhrec.theme_profiles(conn, slug) if commander else {}
    if chosen is None:  # ``()`` asks for the automatic theme
        chosen = repo_decks.chosen_themes(conn, deck["deck_id"])
    return compute_theme(
        entries, commander.tag_counts if commander else None, profiles, cfg, chosen
    )

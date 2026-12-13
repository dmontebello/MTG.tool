"""Derived data is regenerated when the rules or the app version change (docs/03)."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from sqlite3 import Connection

import pytest

import mtgtool.classify.pipeline as pipeline
from mtgtool.classify.pipeline import classification_is_stale, classify_all
from mtgtool.config import Config
from mtgtool.db.repo_cards import card_roles
from mtgtool.services import cards
from mtgtool.services.session import Session


def test_fresh_after_classify_then_stale_when_rules_change(
    db: Connection, cfg: Config, tmp_path: Path
) -> None:
    classify_all(db, cfg)
    assert not classification_is_stale(db, cfg)
    rules = tmp_path / "roles_rules.toml"
    rules.write_bytes(Path(cfg.paths.roles_rules).read_bytes() + b"\n# changed\n")
    changed = replace(cfg, paths=replace(cfg.paths, roles_rules=str(rules)))
    assert classification_is_stale(db, changed)


def test_stale_when_app_version_changes(
    db: Connection, cfg: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify_all(db, cfg)
    monkeypatch.setattr(pipeline, "__version__", "9.9.9")
    assert classification_is_stale(db, cfg)


def test_legacy_db_without_fingerprint_is_reclassified(
    db: Connection, cfg: Config, session: Session, card_id: Callable[[str], str]
) -> None:
    """A database classified by an older version (no fingerprint, outdated roles) heals itself."""
    classify_all(db, cfg)
    sol = card_id("Sol Ring")
    with db:
        db.execute("DELETE FROM meta")  # as left by 0.1.0
        db.execute("DELETE FROM card_role WHERE oracle_id = ?", (sol,))
    assert not card_roles(db, sol)
    messages: list[str] = []
    ran = cards.refresh_classification(session, lambda s, d, t, m: messages.append(m))
    assert ran
    assert any("Regole cambiate" in m for m in messages)
    assert card_roles(db, sol)
    assert not cards.refresh_classification(session)  # second time: nothing to do


def test_empty_database_is_not_stale(cfg: Config) -> None:
    from mtgtool.db.connection import open_db

    conn = open_db(":memory:")
    assert not classification_is_stale(conn, cfg)


def test_reclassify_drops_cached_deck_stats(liesa: Session) -> None:
    """Stats cached with the old roles must not survive a reclassification."""
    from mtgtool.db import repo_decks
    from mtgtool.decks.pipeline import ensure_stats, load_saved

    conn = liesa.conn
    deck = repo_decks.get_deck(conn, "liesa")
    assert deck is not None
    ensure_stats(conn, liesa.cfg, deck, 1, simulated=False)
    assert load_saved(conn, deck["deck_id"], 1, simulated=False) is not None
    with conn:
        conn.execute("DELETE FROM meta")  # as left by 0.1.0
    assert cards.refresh_classification(liesa)
    assert conn.execute("SELECT COUNT(*) FROM deck_version_stats").fetchone()[0] == 0
    assert load_saved(conn, deck["deck_id"], 1, simulated=False) is None
    assert ensure_stats(conn, liesa.cfg, deck, 1, simulated=False)
    assert load_saved(conn, deck["deck_id"], 1, simulated=False) is not None

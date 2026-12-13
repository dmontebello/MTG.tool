"""Classification pipeline: Card → roles/features/mechanics → DB tables (docs/03 intro)."""

from __future__ import annotations

import hashlib
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import asdict, dataclass

from mtgtool import __version__
from mtgtool.classify.mechanics import TypalMatcher, assign_mechanics, creature_subtypes
from mtgtool.classify.roles import RoleResult, apply_override, assign_roles, roles_from_otags
from mtgtool.classify.rules import Override, Rules, load_overrides, load_rules
from mtgtool.classify.text import clean_text
from mtgtool.config import Config, resolve_path
from mtgtool.db.repo_cards import iter_cards
from mtgtool.domain.models import Card, ClassifiedCard
from mtgtool.domain.parsing import front_face_name, normalize_name


@dataclass(frozen=True, slots=True)
class Classifier:
    """Everything needed to classify cards: config, compiled rules, overrides, typal matcher."""

    cfg: Config
    rules: Rules
    overrides: dict[str, Override]
    typal: TypalMatcher | None

    @property
    def trigger_codes(self) -> tuple[str, ...]:
        """``[drain.trigger_rate]`` order defines the numeric ``drain_trigger`` code (1-based)."""
        return tuple(self.cfg.drain.trigger_rate)

    def classify(self, card: Card, otags: Collection[str] = ()) -> ClassifiedCard:
        text = clean_text(card)
        otag_roles = roles_from_otags(card, text, otags, self.rules)
        result: RoleResult = assign_roles(
            card, text, self.cfg.classify, self.rules, self.trigger_codes, otag_roles
        )
        override = self.overrides.get(normalize_name(card.name)) or self.overrides.get(
            normalize_name(front_face_name(card.name))
        )
        if override:
            apply_override(result, override, self.trigger_codes)
        mechanics = assign_mechanics(
            card, text, result.roles, self.rules, self.cfg.classify, self.typal
        )
        if override:
            for direction, names in override.mechanics.items():
                for key in [k for k in mechanics if k[1] == direction]:
                    del mechanics[key]
                for name in names:
                    mechanics[(name, direction)] = 1.0
        return ClassifiedCard(card.oracle_id, dict(result.roles), dict(result.features), mechanics)


def build_classifier(cfg: Config, subtypes: Iterable[str]) -> Classifier:
    """Load rules/overrides from the paths in ``cfg.paths`` and build a classifier."""
    rules = load_rules(resolve_path(cfg.paths.roles_rules))
    overrides = load_overrides(resolve_path(cfg.paths.overrides))
    return Classifier(cfg, rules, overrides, TypalMatcher(subtypes))


def load_otags(conn: sqlite3.Connection) -> dict[str, set[str]]:
    """``oracle_id -> {otag}`` from ``card_otag`` (empty until ``sync --tags`` has run)."""
    tags: dict[str, set[str]] = defaultdict(set)
    for oracle_id, tag in conn.execute("SELECT oracle_id, tag FROM card_otag"):
        tags[oracle_id].add(tag)
    return tags


def all_subtypes(conn: sqlite3.Connection) -> set[str]:
    """Creature subtypes present in the card table (used to detect typal consumers)."""
    found: set[str] = set()
    for (type_line,) in conn.execute(
        "SELECT type_line FROM card WHERE type_line LIKE '%Creature%' "
        "OR type_line LIKE '%Kindred%' OR type_line LIKE '%Tribal%'"
    ):
        found.update(creature_subtypes(type_line))
    return found


def store(conn: sqlite3.Connection, items: Sequence[ClassifiedCard], *, replace_all: bool) -> None:
    """Write classification rows. Idempotent: DELETE + INSERT per oracle_id (or whole tables)."""
    with conn:
        if replace_all:
            for table in ("card_role", "card_feature", "card_mechanic"):
                conn.execute(f"DELETE FROM {table}")
        else:
            ids = [(c.oracle_id,) for c in items]
            for table in ("card_role", "card_feature", "card_mechanic"):
                conn.executemany(f"DELETE FROM {table} WHERE oracle_id = ?", ids)
        conn.executemany(
            "INSERT INTO card_role(oracle_id, role, intensity, source) VALUES (?, ?, ?, ?)",
            [(c.oracle_id, r, i, s) for c in items for r, (i, s) in c.roles.items()],
        )
        conn.executemany(
            "INSERT INTO card_feature(oracle_id, feature, value) VALUES (?, ?, ?)",
            [(c.oracle_id, f, v) for c in items for f, v in c.features.items()],
        )
        conn.executemany(
            "INSERT INTO card_mechanic(oracle_id, mechanic, direction, weight) VALUES (?, ?, ?, ?)",
            [(c.oracle_id, m, d, w) for c in items for (m, d), w in c.mechanics.items()],
        )


def classify_all(conn: sqlite3.Connection, cfg: Config,
                 checkpoint: Callable[[int],None] | None = None) -> int:
    """Re-classify every card in the DB. Returns the number of cards processed."""
    classifier = build_classifier(cfg, all_subtypes(conn))
    otags = load_otags(conn)
    items = []
    for i, card in enumerate(iter_cards(conn)):
        if checkpoint and i % cfg.sync.db_batch_size == 0:
            checkpoint(i)
        items.append(classifier.classify(card, otags.get(card.oracle_id, ())))
    store(conn, items, replace_all=True)
    with conn:  # cached deck stats were computed with the old roles: drop them (lazy recompute)
        conn.execute("DELETE FROM deck_version_stats")
    save_fingerprint(conn, classify_fingerprint(cfg))
    return len(items)


def classify_one(conn: sqlite3.Connection, cfg: Config, card: Card) -> ClassifiedCard:
    """Re-classify and persist a single card."""
    classifier = build_classifier(cfg, all_subtypes(conn))
    item = classifier.classify(card, load_otags(conn).get(card.oracle_id, ()))
    store(conn, [item], replace_all=False)
    return item


FINGERPRINT_KEY = "classify_fingerprint"


def classify_fingerprint(cfg: Config) -> str:
    """Hash of everything that decides the derived data: rules, overrides, [classify], [drain], app.

    The app version is included so that a new release (which may change the algorithm without
    touching a rules file) re-derives roles once after the update.
    """
    digest = hashlib.sha256()
    for path in (cfg.paths.roles_rules, cfg.paths.overrides):
        digest.update(resolve_path(path).read_bytes())
    digest.update(repr(asdict(cfg.classify)).encode())
    digest.update(repr(asdict(cfg.drain)).encode())
    digest.update(__version__.encode())
    return digest.hexdigest()


def save_fingerprint(conn: sqlite3.Connection, value: str) -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (FINGERPRINT_KEY, value)
        )


def classification_is_stale(conn: sqlite3.Connection, cfg: Config) -> bool:
    """True when cards exist but were classified with other rules (or by a pre-meta version)."""
    if conn.execute("SELECT 1 FROM card LIMIT 1").fetchone() is None:
        return False
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (FINGERPRINT_KEY,)).fetchone()
    return row is None or row[0] != classify_fingerprint(cfg)

from collections.abc import Callable
from sqlite3 import Connection

import pytest

from mtgtool.classify.pipeline import classify_all
from mtgtool.config import Config
from mtgtool.db.repo_cards import card_features, card_mechanics, card_roles


@pytest.mark.parametrize(
    ("name", "role", "minimum"),
    [
        ("Sol Ring", "RAMP_ROCK", 0.01),
        ("Sol Ring", "FAST_MANA", 0.01),
        ("Arcane Signet", "RAMP_ROCK", 0.01),
        ("Swords to Plowshares", "REMOVAL", 0.7),
        ("Wrath of God", "BOARD_WIPE", 0.01),
        ("Demonic Tutor", "TUTOR", 0.9),
        ("Diabolic Intent", "TUTOR", 0.01),
        ("Exquisite Blood", "DRAIN", 1.0),
        ("Sanguine Bond", "DRAIN", 0.01),
        ("Liesa, Shroud of Dusk", "DRAIN", 0.01),
        ("Kambal, Consul of Allocation", "DRAIN", 0.01),
        ("Time Warp", "EXTRA_TURN", 0.01),
        ("Blood Artist", "DRAIN", 0.01),
        ("Zulaport Cutthroat", "DRAIN", 0.01),
        ("Viscera Seer", "SAC_OUTLET", 0.01),
        ("Scoured Barrens", "LAND", 0.01),
        ("Armageddon", "MASS_LAND_DENIAL", 0.01),
    ],
)
def test_roles(
    db: Connection, card_id: Callable[[str], str], name: str, role: str, minimum: float
) -> None:
    roles = {r["role"]: r["intensity"] for r in card_roles(db, card_id(name))}
    assert roles.get(role, 0) >= minimum


def test_signets_and_land_tutor(db: Connection, cfg: Config, card_id: Callable[[str], str]) -> None:
    assert "FAST_MANA" not in {r[0] for r in card_roles(db, card_id("Arcane Signet"))}
    for name in ("Land Tax", "Gift of Estates"):
        oid = card_id(name)
        with db:
            db.execute("INSERT INTO card_otag VALUES (?, 'tutor')", (oid,))
        classify_all(db, cfg)
        assert "TUTOR" not in {r[0] for r in card_roles(db, oid)}


@pytest.mark.parametrize(
    ("name", "feature", "expected"),
    [
        ("Sol Ring", "mana_produced", 2),
        ("Sol Ring", "mana_net_first_turn", 1),
        ("Enlightened Tutor", "tutor_dest", 0.8),
        ("Scoured Barrens", "enters_tapped", 1),
        ("Scoured Barrens", "land_colors", 2),
    ],
)
def test_features(
    db: Connection, card_id: Callable[[str], str], name: str, feature: str, expected: float
) -> None:
    assert dict(card_features(db, card_id(name)))[feature] == pytest.approx(expected)


@pytest.mark.parametrize(
    ("name", "trigger"),
    [
        ("Liesa, Shroud of Dusk", "SPELLCAST"),
        ("Blood Artist", "CREATURE_DIES"),
        ("Zulaport Cutthroat", "OWN_CREATURE_DIES"),
    ],
)
def test_trigger(
    db: Connection, cfg: Config, card_id: Callable[[str], str], name: str, trigger: str
) -> None:
    features = dict(card_features(db, card_id(name)))
    assert tuple(cfg.drain.trigger_rate)[int(features["drain_trigger"]) - 1] == trigger


@pytest.mark.parametrize(
    ("name", "consume", "produce"),
    [
        ("Exquisite Blood", "LIFELOSS_OPP", "LIFEGAIN"),
        ("Sanguine Bond", "LIFEGAIN", "LIFELOSS_OPP"),
        ("Blood Artist", "CREATURE_DIES", "LIFELOSS_OPP"),
        ("Zulaport Cutthroat", "CREATURE_DIES", "LIFELOSS_OPP"),
    ],
)
def test_mechanics(
    db: Connection, card_id: Callable[[str], str], name: str, consume: str, produce: str
) -> None:
    actual = {(r[0], r[1]) for r in card_mechanics(db, card_id(name))}
    assert (consume, "consume") in actual
    assert (produce, "produce") in actual


def test_idempotent(db: Connection, cfg: Config) -> None:
    tables = ("card_role", "card_feature", "card_mechanic")
    before = {t: set(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in tables}
    assert classify_all(db, cfg) > 100
    assert {t: set(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in tables} == before

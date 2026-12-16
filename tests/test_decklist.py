"""S02: the deck list grouped by type, role, cost (a pure function of the deck entries)."""

import pytest

from mtgtool.domain.models import Card, DeckEntry
from mtgtool.gui.labels import ROLE_LABELS
from mtgtool.services import decklist, decks, settings
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def fake(
    name: str,
    type_line: str,
    cost: str = "",
    cmc: float = 0.0,
    roles: dict[str, float] | None = None,
) -> DeckEntry:
    card = Card(name, name, cost, cmc, type_line, "", (), (), (), (), None, None,
                "Land" in type_line, False, False, True, "legal", None, None)  # fmt: skip
    return DeckEntry(card, 1, "main", False, roles or {}, {}, {})


def names(group: decklist.Group) -> list[str]:
    return [e.card.name for e in group.entries]


def test_type_groups_of_liesa(liesa: Session) -> None:
    entries = decks.load_deck(liesa, "liesa", 1).entries
    groups = decklist.group_cards(entries, "type")
    assert groups[0].key == "commander" and groups[0].label == "Comandante"
    assert names(groups[0]) == ["Liesa, Shroud of Dusk"]
    assert sum(g.count for g in groups) == 100  # nothing lost, nothing counted twice
    by_label = {g.label: g for g in groups}
    assert "Arcane Signet" in names(by_label["Artefatti"])
    assert "Sol Ring" in names(by_label["Artefatti"])
    assert all("Land" in e.card.type_line for e in by_label["Terre"].entries)
    order = [g.label for g in groups]
    wanted = ["Comandante", "Creature", "Planeswalker", "Battaglie", "Istantanei", "Stregonerie"]
    wanted += ["Artefatti", "Incantesimi", "Terre", "Altro"]
    assert order == [label for label in wanted if label in order]  # the fixed order, empty omitted


def test_artifact_land_goes_to_lands_and_creature_land_to_creatures() -> None:
    entries = [
        fake("Darksteel Citadel", "Land — Artifact"),
        fake("Seat of the Synod", "Artifact Land"),
        fake("Dryad Arbor", "Land Creature — Forest Dryad"),
        fake("Arcane Signet", "Artifact", "{2}", 2),
        fake("Vehicle Bot", "Artifact — Vehicle"),
        fake("Mystery", "Dungeon"),
        fake("Siege", "Battle — Siege"),
        fake("Nissa", "Legendary Planeswalker — Nissa"),
        fake("Opt Out", "Instant"),
        fake("Wrath", "Sorcery"),
        fake("Aura", "Enchantment — Aura"),
    ]
    by_label = {g.label: names(g) for g in decklist.group_cards(entries, "type")}
    assert by_label["Terre"] == ["Darksteel Citadel", "Seat of the Synod"]
    assert by_label["Creature"] == ["Dryad Arbor"]
    assert by_label["Artefatti"] == ["Arcane Signet", "Vehicle Bot"]
    assert by_label["Altro"] == ["Mystery"]
    assert by_label["Battaglie"] == ["Siege"] and by_label["Planeswalker"] == ["Nissa"]
    assert by_label["Istantanei"] == ["Opt Out"] and by_label["Stregonerie"] == ["Wrath"]
    assert by_label["Incantesimi"] == ["Aura"]


def test_double_faced_card_uses_the_front_face() -> None:
    mdfc = fake("Shatterskull Smashing", "Sorcery // Land", "{X}{R}{R} // ")
    assert decklist.group_cards([mdfc], "type")[0].label == "Stregonerie"
    assert decklist.cost_text(mdfc.card) == "XRR // "


def test_commander_first_in_every_mode_and_maybe_left_out() -> None:
    boss = DeckEntry(fake("Boss", "Legendary Creature").card, 1, "commander", False, {}, {}, {})
    maybe = DeckEntry(fake("Later", "Instant").card, 1, "maybe", False, {}, {}, {})
    entries = [fake("A", "Instant"), boss, maybe]
    for mode in decklist.GROUP_MODES:
        groups = decklist.group_cards(entries, mode)
        assert groups[0].label == "Comandante" and names(groups[0]) == ["Boss"]
        assert sum(g.count for g in groups) == 2  # "maybe" is not in the deck


def test_role_groups_use_the_strongest_role(liesa: Session) -> None:
    entries = [
        fake("Both", "Artifact", roles={"RAMP_ROCK": 0.6, "DRAW": 0.9}),
        fake("Rock", "Artifact", roles={"RAMP_ROCK": 1.0}),
        fake("Plain", "Creature"),
    ]
    groups = decklist.group_cards(entries, "role", dict(ROLE_LABELS))
    assert [(g.label, names(g)) for g in groups] == [
        ("Mana rock", ["Rock"]),
        ("Draw", ["Both"]),
        ("Senza ruolo", ["Plain"]),
    ]
    full = decklist.group_cards(decks.load_deck(liesa, "liesa", 1).entries, "role", ROLE_LABELS)
    assert sum(g.count for g in full) == 100 and full[0].key == "commander"


def test_cost_groups() -> None:
    entries = [
        fake("Zero", "Artifact", "{0}", 0),
        fake("Two", "Creature", "{1}{W}", 2),
        fake("Nine", "Creature", "{7}{B}{B}", 9),
        fake("Plains", "Basic Land — Plains"),
        fake("X", "Sorcery", "{X}", 0),
    ]
    groups = decklist.group_cards(entries, "cost")
    assert [(g.label, names(g)) for g in groups] == [
        ("0", ["X", "Zero"]),
        ("2", ["Two"]),
        ("6+", ["Nine"]),
        ("Terre", ["Plains"]),
    ]


def test_none_mode_is_one_list_and_unknown_mode_fails() -> None:
    groups = decklist.group_cards([fake("B", "Instant"), fake("A", "Land")], "none")
    assert [(g.label, names(g)) for g in groups] == [("", ["A", "B"])]
    with pytest.raises(ValueError):
        decklist.group_cards([], "color")


def test_cost_text() -> None:
    assert decklist.cost_text(fake("X", "Creature", "{2}{W/B}{B}").card) == "2W/BB"
    assert decklist.cost_text(fake("X", "Land").card) == ""


def test_entries_for_names(liesa: Session) -> None:
    (entry,) = decklist.entries_for(liesa, ["Armageddon"])
    assert entry.card.name == "Armageddon" and entry.qty == 1 and entry.board == "main"


def test_group_by_is_remembered_in_settings(liesa: Session) -> None:
    assert settings.user_settings(liesa.cfg).ui.group_by == "type"
    settings.set_group_by(liesa.cfg, "role")
    assert settings.user_settings(liesa.cfg).ui.group_by == "role"
    with pytest.raises(ServiceError):
        settings.set_group_by(liesa.cfg, "color")

from dataclasses import replace

from mtgtool.decks.pipeline import simulation_deck
from mtgtool.services import decks
from mtgtool.services.session import Session
from mtgtool.sim.deck import build_sim_deck
from mtgtool.sim.goldfish import simulate, simulate_iter


def test_deterministic_batches(liesa: Session) -> None:
    version = decks.load_deck(liesa, "liesa")
    deck = simulation_deck(version.entries, version.loaded.slots, [], liesa.cfg)
    cfg = replace(liesa.cfg.sim, n_games=119)
    expected = simulate(deck, cfg)
    batches = list(simulate_iter(deck, cfg, 30))
    assert [b.n_games for b in batches] == [30, 60, 90, 119]
    assert batches[-1] == expected == simulate(deck, cfg)


def test_lands_and_turn_three(liesa: Session) -> None:
    version = decks.load_deck(liesa, "liesa")
    cfg = liesa.cfg
    basic = next(e for e in version.entries if e.card.name == "Plains")
    commander = next(e for e in version.entries if e.board == "commander")
    commander = replace(
        commander,
        card=replace(commander.card, cmc=3, mana_cost="{3}"),
        roles={},
        features={},
        mechanics={},
    )
    land = replace(basic, qty=99)
    slots = {(land.card.oracle_id, "main"): 0}
    all_lands = build_sim_deck([land], slots, {"W": 99}, ("W",), [], cfg)
    sample = simulate(all_lands, cfg.sim)
    assert sample.keep7_rate == 0
    assert sample.cards_cast_by_t6 == 0
    assert sample.commander_cast_turn["never"] == 1
    spell = next(e for e in version.entries if e.card.name == "Despark")
    spell = replace(
        spell,
        card=replace(spell.card, cmc=2, mana_cost="{2}"),
        roles={},
        features={},
        mechanics={},
        qty=59,
    )
    slots[spell.card.oracle_id, "main"] = 40
    mixed = build_sim_deck(
        [replace(land, qty=40), spell, commander], slots, {"W": 40}, ("W",), [], cfg
    )
    assert simulate(mixed, cfg.sim).commander_cast_turn["median"] <= 3


def test_identical_unplayed_swap(liesa: Session) -> None:
    version = decks.load_deck(liesa, "liesa")
    entries = version.entries[:]
    index = next(i for i, e in enumerate(entries) if e.card.name == "Despark")
    entry = entries[index]
    entries[index] = replace(
        entry,
        card=replace(entry.card, cmc=15, mana_cost="{15}"),
        roles={},
        mechanics={},
        features={},
    )
    cfg = liesa.cfg
    slots = dict(version.loaded.slots)
    before = simulate(simulation_deck(entries, slots, [], cfg), cfg.sim)
    oid = entry.card.oracle_id
    entries[index] = replace(
        entries[index], card=replace(entries[index].card, oracle_id="unplayed")
    )
    slots["unplayed", "main"] = slots.pop((oid, "main"))
    after = simulate(simulation_deck(entries, slots, [], cfg), cfg.sim)
    assert after.onboard["unplayed"] == before.onboard[oid]
    assert (
        replace(after, onboard={oid if k == "unplayed" else k: v for k, v in after.onboard.items()})
        == before
    )

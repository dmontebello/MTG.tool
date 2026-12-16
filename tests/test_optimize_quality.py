"""Phase O: optimizer quality (docs/06 §3, §4 (5)(6), §6, §7; docs/03 §2.1c)."""

from dataclasses import replace

from mtgtool.classify.pipeline import build_classifier
from mtgtool.config import Config
from mtgtool.decks.data import load_entries
from mtgtool.domain.models import Card, DeckEntry
from mtgtool.optimize.candidates import basic_fetch, land_value
from mtgtool.optimize.model import _coefficient, _quota_roles, land_window, quota_bounds
from mtgtool.optimize.proposal import ReasonContext, pair_changes
from mtgtool.services import optimize
from mtgtool.services.session import Session
from mtgtool.services.stats import deck_report

IDENTITY = ("W", "B")


def make_card(name: str, type_line: str, text: str, **extra: object) -> Card:
    fields: dict[str, object] = {
        "oracle_id": name.lower().replace(" ", "-"),
        "name": name,
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": type_line,
        "oracle_text": text,
        "colors": (),
        "color_identity": (),
        "produced_mana": (),
        "keywords": (),
        "power": None,
        "toughness": None,
        "is_land": "Land" in type_line,
        "is_basic": "Basic" in type_line,
        "is_game_changer": False,
        "legal_commander": True,
        "commander_status": "legal",
        "edhrec_rank": None,
        "salt": None,
    }
    fields.update(extra)
    return Card(**fields)  # type: ignore[arg-type]


def make_entry(
    card: Card, roles: dict[str, float] | None = None, features: dict[str, float] | None = None
) -> DeckEntry:
    return DeckEntry(card, 1, "main", False, roles or {}, features or {}, {})


def test_conditional_mana_guard(cfg: Config) -> None:
    """O3: mana added only when attacking is not ramp (docs/03 §2.1c)."""
    classifier = build_classifier(cfg, ())
    plow = make_card(
        "Colossal Plow",
        "Artifact — Vehicle",
        "Whenever this Vehicle attacks, add {W}{W}{W}.\nCrew 6",
        cmc=4.0,
    )
    caravan = make_card(
        "Caravan",
        "Artifact — Vehicle",
        "{T}: Add one mana of any color.\nCrew 3",
        cmc=3.0,
    )
    plow_roles = classifier.classify(plow, {"ramp", "mana-rock"}).roles
    assert not {"FAST_MANA", "RAMP_ROCK", "RAMP_DORK"} & plow_roles.keys()
    assert "RAMP_ROCK" in classifier.classify(caravan).roles  # a tap ability stays valid
    ring = make_card("Sol Ring", "Artifact", "{T}: Add {C}{C}.", cmc=1.0)
    assert {"FAST_MANA", "RAMP_ROCK"} <= classifier.classify(ring).roles.keys()


def test_quota_bounds_keep_v0_feasible(liesa: Session) -> None:
    """O1: V0 is always inside its own quota window, above the maximum as well as below the min."""
    entries = deck_report(liesa, "liesa", 1, simulate=False).deck.entries
    bounds = quota_bounds(liesa.cfg, entries)
    for key, (low, high) in bounds.items():
        base = sum(
            e.qty * _coefficient(e, _quota_roles(key))
            for e in entries
            if e.board == "main" and not e.card.is_basic
        )
        assert low <= base <= high, key
    finisher_max = round(10 * liesa.cfg.opt.quota["FINISHER"][1])
    assert bounds["FINISHER"][1] >= finisher_max


def test_land_window_never_forces_extra_lands(liesa: Session) -> None:
    """O1: a V0 with 32 lands may stay at 32 even if L_rec says 38.5; --lands N forces N."""
    entries = deck_report(liesa, "liesa", 1, simulate=False).deck.entries
    lands = sum(e.qty for e in entries if e.board == "main" and e.card.is_land)
    low, high = land_window(38.5, entries)
    assert low <= lands <= high
    assert (low, high) == (min(lands, 37), max(lands, 40))
    assert land_window(38.5, entries, forced=35) == (35, 35)


def test_huge_budget_keeps_roles_and_lands_in_window(liesa: Session) -> None:
    """O1: with an unlimited budget every quota stays inside its window and so do the lands."""
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))
    base = deck_report(liesa, "liesa", 1, simulate=False)
    entries = base.deck.entries
    result = optimize.optimize(liesa, "liesa", 10000, max_changes=20).result
    assert not result.relaxed
    final = load_entries(liesa.conn, result.cards)
    lands = sum(e.qty for e in final if e.board == "main" and e.card.is_land)
    low, high = land_window(base.analysis.report.base.lands.l_rec, entries)
    assert low <= lands <= high
    for key, (floor, ceiling) in quota_bounds(liesa.cfg, entries).items():
        total = sum(
            e.qty * _coefficient(e, _quota_roles(key))
            for e in final
            if e.board == "main" and not e.card.is_basic
        )
        assert floor <= total <= ceiling, key


def test_basic_beats_tapped_monocolor_land(cfg: Config) -> None:
    """O2: at equal price a basic beats a tapped mono-colour non-basic land (no strong roles)."""
    basic = make_card("Swamp", "Basic Land — Swamp", "{T}: Add {B}.", produced_mana=("B",))
    tapped = make_card(
        "Tapped Swamp",
        "Land",
        "Tapped Swamp enters tapped.\n{T}: Add {B}.",
        produced_mana=("B",),
    )
    check = make_card(
        "Check Land",
        "Land",
        "Check Land enters tapped unless you control a Swamp.\n{T}: Add {B}.",
        produced_mana=("B",),
    )
    dual = make_card(
        "Tapped Dual",
        "Land",
        "Tapped Dual enters tapped.\n{T}: Add {W} or {B}.",
        produced_mana=("W", "B"),
    )
    entries = {
        "basic": make_entry(basic, {"LAND": 1.0}),
        "tapped": make_entry(tapped, {"LAND": 1.0}, {"enters_tapped": 1.0}),
        "check": make_entry(check, {"LAND": 1.0}, {"enters_tapped": 1.0}),
        "dual": make_entry(dual, {"LAND": 1.0}, {"enters_tapped": 1.0}),
    }
    v = {k: land_value(e, identity=IDENTITY, edhrec=None, opt=cfg.opt) for k, e in entries.items()}
    assert v["basic"] == cfg.opt.land.base
    assert v["tapped"] < v["basic"]
    assert v["check"] == v["basic"] - cfg.opt.land.nonbasic_penalty  # conditional: no tapped cost
    assert v["dual"] > v["tapped"]  # fixing offsets the tapped penalty


def test_pairs_need_a_shared_role(cfg: Config) -> None:
    """O4 + S05: the first pass needs a shared role >= 0.5; the others are marked as indicative."""
    leaving = make_entry(make_card("Draw Card", "Sorcery", ""), {"DRAW": 0.9})
    weak = make_entry(make_card("Weak Draw", "Sorcery", ""), {"DRAW": 0.3})
    other = make_entry(make_card("Wipe", "Sorcery", ""), {"BOARD_WIPE": 0.9})
    good = make_entry(make_card("Good Draw", "Sorcery", ""), {"DRAW": 0.6})
    prices = {e.card.oracle_id: 100 for e in (leaving, weak, other, good)}

    rows = pair_changes([(leaving, 1)], [(weak, 1), (other, 1)], prices, None, set())
    paired = [r for r in rows if r.out_name and r.in_name]
    assert [(r.out_name, r.in_name) for r in paired] == [("Draw Card", "Weak Draw")]
    assert paired[0].reason.startswith("abbinamento indicativo: draw")  # role 0.3 >= 0.2
    assert {r.in_name for r in rows if not r.out_name} == {"Wipe"}  # one more entry than exits
    assert all(r.reason for r in rows)

    rows = pair_changes([(leaving, 1)], [(weak, 1), (good, 1)], prices, None, set())
    paired = [r for r in rows if r.out_name and r.in_name]
    assert [(r.out_name, r.in_name) for r in paired] == [("Draw Card", "Good Draw")]
    assert not paired[0].reason.startswith("abbinamento indicativo")  # first pass: role >= 0.5


def test_leftover_cards_are_paired_by_type_then_value(cfg: Config) -> None:
    """S05: no shared role at all -> same type group, then lowest exit with highest entry."""
    creature = make_entry(make_card("Bear", "Creature — Bear", ""), {"RAMP": 0.1})
    spell = make_entry(make_card("Bolt", "Instant", ""), {"REMOVAL": 0.1})
    new_creature = make_entry(make_card("Giant", "Creature — Giant", ""), {"DRAW": 0.1})
    new_artifact = make_entry(make_card("Rock", "Artifact", ""), {"PROTECTION": 0.1})
    prices = {e.card.oracle_id: 100 for e in (creature, spell, new_creature, new_artifact)}
    ctx = ReasonContext(values={e.card.oracle_id: 1.0 for e in (creature, spell)})
    rows = pair_changes(
        [(creature, 1), (spell, 1)],
        [(new_creature, 1), (new_artifact, 1)],
        prices,
        None,
        set(),
        ctx,
    )
    pairs = {(r.out_name, r.in_name): r.reason for r in rows}
    assert set(pairs) == {("Bear", "Giant"), ("Bolt", "Rock")}
    assert "stesso tipo (Creature)" in pairs[("Bear", "Giant")]
    assert pairs[("Bolt", "Rock")].startswith("abbinamento indicativo: valore")


def test_only_a_different_count_leaves_single_cards(cfg: Config) -> None:
    cards = [make_entry(make_card(f"C{i}", "Sorcery", ""), {}) for i in range(5)]
    prices = {e.card.oracle_id: 100 for e in cards}
    rows = pair_changes(
        [(c, 1) for c in cards[:3]], [(c, 1) for c in cards[3:]], prices, None, set()
    )
    assert [bool(r.out_name and r.in_name) for r in rows] == [True, True, False]


def test_liesa_budget_150_cuts_are_explained(liesa: Session) -> None:
    """O5: no cheap card (< 1 EUR) leaves only because of a quota or the land window."""
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))
    result = optimize.optimize(liesa, "liesa", 150, max_changes=20).result
    for change in result.changes:
        if change.out_name and not change.in_name and change.out_cents < 100:
            assert not change.reason.startswith("quota"), change
            assert change.reason != "terre" or change.out_name in {"Plains", "Swamp"}, change


# ----------------------------------------------------------------------------- hotfix O6


def land(name: str, text: str, **extra: object) -> DeckEntry:
    return make_entry(
        make_card(name, "Land", text, **extra),
        {"LAND": 1.0},
        {"enters_tapped": 1.0} if "enters tapped" in text.lower() else {},
    )


def test_fetch_lands_are_not_better_than_basics(cfg: Config) -> None:
    """O6: tapped fetches, Exotic Orchard and tapped duals do not clearly beat a basic."""
    opt = cfg.opt
    margin = opt.change_penalty / 1000  # what swapping out a basic costs in the objective
    wilds = land(
        "Evolving Wilds",
        "{T}, Sacrifice this land: Search your library for a basic land card, put it onto the "
        "battlefield tapped, then shuffle.",
    )
    passage = land(
        "Fabled Passage",
        "{T}, Sacrifice this land: Search your library for a basic land card, put it onto the "
        "battlefield tapped, then shuffle. Then if you control four or more lands, untap it.",
    )
    flats = land(
        "Marsh Flats",
        "{T}, Pay 1 life, Sacrifice this land: Search your library for a Plains or Swamp card, "
        "put it onto the battlefield, then shuffle.",
    )
    orchard = land(
        "Exotic Orchard",
        "{T}: Add one mana of any color that a land an opponent controls could produce.",
        produced_mana=("W", "B"),
    )
    tapped_dual = land("Tapped Dual", "This land enters tapped.\n{T}: Add {W} or {B}.")
    shock = land(
        "Shock Dual",
        "As this land enters, you may pay 2 life. If you don't, it enters tapped.\n"
        "{T}: Add {W} or {B}.",
    )
    check = land(
        "Check Dual",
        "This land enters tapped unless you control a Plains or a Swamp.\n{T}: Add {W} or {B}.",
    )

    def v(entry: DeckEntry) -> float:
        return land_value(entry, identity=IDENTITY, edhrec=(0.3, 0.0), opt=opt)

    base = opt.land.base
    for fetch_tapped in (wilds, orchard, tapped_dual):
        assert v(fetch_tapped) <= base + margin, fetch_tapped.card.name
    assert basic_fetch(wilds, IDENTITY) == (frozenset("WB"), True)
    assert basic_fetch(passage, IDENTITY) == (frozenset("WB"), False)
    assert basic_fetch(flats, IDENTITY) == (frozenset("WB"), False)
    for untapped in (passage, flats, shock, check):
        assert v(untapped) >= base + 0.5, untapped.card.name


def test_liesa_150_replaces_basics_only_with_real_improvements(liesa: Session) -> None:
    """O6: basics out <= non-basic lands in with v_land >= base + 0.5; Consistency stays near V0."""
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))
    base = deck_report(liesa, "liesa", 1, simulate=False)
    result = optimize.optimize(liesa, "liesa", 150, max_changes=20).result
    assert all(
        not name.endswith(("Plains", "Swamp"))
        for c in result.changes
        for name in (c.out_name or "", c.in_name or "")
    )
    in_ids = {c.oracle_id for c in result.cards} - {e.card.oracle_id for e in base.deck.entries}
    entering = [e for e in load_entries(liesa.conn, result.cards) if e.card.oracle_id in in_ids]
    strong = [
        e
        for e in entering
        if e.card.is_land
        and land_value(e, identity=IDENTITY, edhrec=None, opt=liesa.cfg.opt)
        >= liesa.cfg.opt.land.base + 0.5
    ]
    assert sum(q for _name, q in result.basics_out) <= len(strong) + sum(
        q for _name, q in result.basics_in
    )
    old = base.payload["pillars"]["Consistency"]
    assert result.new_stats["pillars"]["Consistency"] >= old - 1  # type: ignore[index]

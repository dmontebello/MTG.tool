from dataclasses import replace
from math import comb, exp
from pathlib import Path

import pytest

from mtgtool.db.repo_combos import find_combos
from mtgtool.metrics.castability import card_castability, p_atleast
from mtgtool.metrics.common import sat
from mtgtool.metrics.drivers import evaluate, load_drivers
from mtgtool.metrics.lands import compute_lands
from mtgtool.metrics.report import compute_base_stats, metric_deltas
from mtgtool.metrics.synergy import compute_synergy
from mtgtool.services import decks, stats
from mtgtool.services.session import Session


def test_hypergeometric() -> None:
    pmf = [comb(37, i) * comb(62, 10 - i) / comb(99, 10) for i in range(11)]
    assert sum(pmf) == pytest.approx(1, abs=1e-12)
    assert p_atleast(3, 37, 99, 10) == pytest.approx(sum(pmf[3:]), abs=1e-6)
    assert [
        p_atleast(i, 37, 99, 10) - p_atleast(i + 1, 37, 99, 10) for i in range(11)
    ] == pytest.approx(pmf)
    assert sat(6, 6) == pytest.approx(1 - exp(-1), abs=1e-12)


@pytest.mark.parametrize(
    "recommendation",
    [
        38.0,
        pytest.param(
            38.01,
            marks=pytest.mark.xfail(
                strict=True, reason="OPEN_QUESTIONS.md (08 §2, F2): §04 requires one decimal"
            ),
        ),
    ],
)
def test_lands_and_castability(liesa: Session, recommendation: float) -> None:
    entries = decks.load_deck(liesa, "liesa").entries
    ring = next(e for e in entries if e.card.name == "Sol Ring")
    cfg = liesa.cfg.metrics
    assert compute_lands([replace(ring, qty=10)], 3, cfg).l_rec == pytest.approx(recommendation)
    assert card_castability(replace(ring.card, cmc=2, mana_cost="{W}{W}"), {}, 37, cfg) == 0
    assert card_castability(replace(ring.card, cmc=0, mana_cost="{0}"), {}, 37, cfg) == 1
    tower = next(e for e in entries if e.card.name == "Command Tower")
    assert set(tower.card.produced_mana) == set("WUBRG")


def test_liesa_synergy_combo_and_theme(liesa: Session) -> None:
    result = stats.deck_report(liesa, "liesa", 1, simulate=False)
    report = result.analysis.report
    pair = [
        e for e in result.analysis.entries if e.card.name in ("Exquisite Blood", "Sanguine Bond")
    ]
    synergy = compute_synergy(pair, {}, liesa.cfg.metrics)
    assert len(synergy.syn_raw) == 2 and all(v > 0 for v in synergy.syn_raw.values())
    assert report.theme.primary == "Lifegain"
    assert report.combos.two_card_combos == 1
    assert all(0 <= value <= 100 for value in report.pillars.values())
    assert 1 <= report.power <= 10
    complete, near = find_combos(
        liesa.conn, [e.card.oracle_id for e in result.analysis.entries], "WB"
    )
    assert {v.variant_id for v in complete} == {"life-loop"}
    assert "off-color" not in {v.variant_id for v in near}
    optional = [decks.find_card(liesa, n).oracle_id for n in ("Heliod, Sun-Crowned", "Soul Warden")]
    _, with_near = find_combos(liesa.conn, optional, ("W", "B"))
    assert [v.missing_names for v in with_near] == [("Walking Ballista",)]


def test_marginal_efficiency(liesa: Session) -> None:
    result = stats.marginal_report(liesa, "liesa", 1)
    assert not result.violations
    assert result.checked > 0


def test_removing_basic_from_37_lands(liesa: Session) -> None:
    plan = decks.prepare_edit(
        liesa,
        "liesa",
        ["Plains"] * 5,
        ["Despark", "Utter End", "Read the Bones", "Reanimate", "Night's Whisper"],
        1,
        preview=True,
        allow_invalid=False,
        simulate=False,
    )
    assert not plan.errors
    version = decks.save_edit(liesa, plan, "37 lands")
    report = stats.deck_report(liesa, "liesa", version, simulate=False)
    assert report.analysis.report.base.lands.land_count == 37
    marginal = stats.marginal_report(liesa, "liesa", version)
    assert next(m.delta_power for m in marginal.values if m.name == "Plains") >= 0


def test_report_delta_directions(liesa: Session) -> None:
    cfg = liesa.cfg
    entries = decks.load_deck(liesa, "liesa").entries
    before = compute_base_stats(entries, {}, cfg)
    after = replace(
        before,
        curve=replace(before.curve, avg_mv=before.curve.avg_mv + 1),
        lands=replace(before.lands, land_count=before.lands.land_count - 5),
    )
    delta = {m.name: m for m in metric_deltas(before, after, cfg)}
    assert delta["avg_mv"].arrow == "↑"
    assert delta["land_count"].arrow == "↓"
    assert delta["castability_mean"].arrow == "="


@pytest.mark.parametrize(
    ("code", "above", "below"),
    [
        ("GC_DENSITY", {"gc_count": 1}, {"gc_count": 0}),
        ("FAST_MANA_PKG", {"fast_mana_count": 3}, {"fast_mana_count": 2}),
        ("TUTORED_COMBO", {"two_card_combos": 1, "tutor_count": 3}, {"tutor_count": 2}),
        ("LEAN_CURVE", {"avg_mv": 2.6, "ramp_eff": 10}, {"avg_mv": 2.61}),
        ("COHESIVE", {"synergy_score": 70}, {"synergy_score": 69}),
        ("LAND_MISMATCH", {"land_delta": -4}, {"land_delta": -3}),
        ("CASTABILITY_LOW", {"castability_mean": 0.74}, {"castability_mean": 0.75}),
        ("LOW_INTERACTION", {"removal_eff": 2, "wipe_eff": 2}, {"wipe_eff": 3}),
        (
            "NO_CLOSER",
            {"combo_score": 0, "finisher_eff": 1, "drain_score": 0.2},
            {"combo_score": 1},
        ),
        (
            "CAP_SLOW_FAIR",
            {"combo_score": 0, "fast_mana_count": 0, "tutor_count": 1},
            {"tutor_count": 2},
        ),
        ("CAP_PRECON", {"gc_count": 0, "fast_mana_count": 0, "avg_mv": 3.4}, {"avg_mv": 3.3}),
        ("CAP_SYNERGY_NO_WIN", {"synergy_score": 70, "win": 29}, {"win": 30}),
        ("FLOOR_EARLY_COMBO", {"early_two_card": 1}, {"early_two_card": 0}),
    ],
)
def test_driver_conditions(code: str, above: dict[str, float], below: dict[str, float]) -> None:
    rule = next(r for r in load_drivers(Path("config/drivers.toml")) if r.code == code)
    assert evaluate(rule.condition, above)
    assert not evaluate(rule.condition, above | below)

"""S04: deck goals and playstyles (registry, score, storage, CLI, effect on the optimizer)."""

from dataclasses import replace
from pathlib import Path

import pytest
from tools.fixture_data import import_liesa, populate
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config
from mtgtool.db.connection import open_db
from mtgtool.decks.pipeline import ensure_stats
from mtgtool.metrics.goals import (
    BAND,
    LESS,
    MORE,
    REGISTRY,
    Goal,
    GoalError,
    check_goal,
    goal_score,
    values_from_payload,
)
from mtgtool.metrics.playstyles import boosted, combine, load_playstyles
from mtgtool.optimize.candidates import role_part
from mtgtool.services import decks, desktop, goals, optimize
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def versions(session: Session) -> int:
    return len(decks.history(session, "liesa"))


def test_registry_values_on_liesa(liesa: Session) -> None:
    deck = decks.load_deck(liesa, "liesa")
    payload = ensure_stats(liesa.conn, liesa.cfg, deck.deck, deck.version, simulated=False)
    values = values_from_payload(payload, deck.entries, liesa.cfg)
    assert set(values) == set(REGISTRY)
    assert values["lands"] == 32 and values["removal_count"] == 11 and values["bracket"] == 4
    assert values["avg_mv"] == pytest.approx(3.25, abs=0.01)
    assert values["price_total"] == pytest.approx(140.50)
    assert values["drain_per_turn"] is not None and 2.0 < values["drain_per_turn"] < 3.0
    assert values["draw_count"] is not None and values["ramp_count"] is not None
    for key in ("commander_by_t4", "commander_turn_mean", "combo_by_t8"):
        assert values[key] is None  # these need the simulation and the stats have none


def test_goal_score_inside_below_above_the_band() -> None:
    assert goal_score(MORE, 7, 6, 9, 3) == 1  # inside
    assert goal_score(MORE, 4.5, 6, 9, 3) == pytest.approx(0.5)  # below the min
    assert goal_score(MORE, 9, 6, 9, 3) == 1
    assert goal_score(MORE, 12, 6, 9, 3) == 1  # above the max: nothing gained, nothing lost
    assert goal_score(MORE, 0, 6, 9, 3) == 0  # far below: never negative
    assert goal_score(LESS, 175, None, 150, 100) == pytest.approx(0.75)  # a limit: above costs
    assert goal_score(LESS, 90, None, 150, 100) == 1
    assert goal_score(BAND, 32, 34, 37, 4) == pytest.approx(0.5)
    assert goal_score(BAND, 39, 34, 37, 4) == pytest.approx(0.5)
    assert goal_score(BAND, 35, 34, 37, 4) == 1


def test_goal_must_have_a_known_metric_and_a_sane_band() -> None:
    for bad in (Goal("nope", 1, 2), Goal("lands"), Goal("lands", 40, 30)):
        with pytest.raises(GoalError):
            check_goal(bad)


def test_save_and_read_goals_without_creating_versions(liesa: Session) -> None:
    assert goals.get(liesa, "liesa") == goals.DeckGoals()  # no tag is active by itself
    saved = goals.set_goals(
        liesa,
        "liesa",
        ["drain", "control"],
        [Goal("drain_per_turn", 6, 9), Goal("lands", None, 36)],
    )
    assert goals.get(liesa, "liesa") == saved
    assert saved.playstyles == ("drain", "control")
    assert versions(liesa) == 1  # goals are of the deck, never a new version (rule 9)
    goals.set_goals(liesa, "liesa", [], [])
    assert goals.get(liesa, "liesa").empty
    for tags, wanted in ((["nope"], []), ([], [Goal("lands", 1, 2), Goal("lands", 3, 4)])):
        with pytest.raises(ServiceError):
            goals.set_goals(liesa, "liesa", tags, wanted)


def test_goals_follow_a_renamed_deck_and_go_with_a_deleted_one(liesa: Session) -> None:
    goals.set_goals(liesa, "liesa", ["ramp"], [Goal("ramp_count", 10, 16)])
    desktop.rename_deck(liesa, "liesa", "liesa2")
    assert goals.get(liesa, "liesa2").playstyles == ("ramp",)
    desktop.delete_deck(liesa, "liesa2", "liesa2")
    assert liesa.conn.execute("SELECT COUNT(*) FROM deck_goal").fetchone()[0] == 0


def test_evaluate_gives_state_and_grey_without_the_simulation(liesa: Session) -> None:
    goals.set_goals(
        liesa,
        "liesa",
        [],
        [Goal("removal_count", 10, None), Goal("lands", 34, 37), Goal("combo_by_t8", 0.5, None)],
    )
    for version in (None, 1):
        by_metric = {s.metric: s for s in goals.evaluate(liesa, "liesa", version)}
        assert by_metric["removal_count"].state == "ok" and by_metric["removal_count"].score == 1
        assert by_metric["lands"].state == "off" and by_metric["lands"].score == pytest.approx(0.5)
        if by_metric["combo_by_t8"].value is None:
            assert by_metric["combo_by_t8"].state == "unknown"
            assert by_metric["combo_by_t8"].score is None
    assert goals.band_text("removal_count", 10, None) == "≥ 10"
    assert goals.band_text("commander_by_t4", 0.6, None) == "≥ 60%"
    assert goals.value_text("price_total", 140.5) == "140,50 €"


def test_the_theme_only_proposes_tags(liesa: Session) -> None:
    proposed = goals.proposed_playstyles(liesa, "liesa")
    assert set(proposed) <= set(goals.playstyles(liesa).styles)
    assert goals.get(liesa, "liesa").playstyles == ()  # proposed, never switched on


def test_the_ten_playstyles_load_with_weights_boosts_and_goals(liesa: Session) -> None:
    styles = goals.playstyles(liesa).styles
    assert len(styles) == 10
    assert {s.label for s in styles.values()} >= {"Drain", "Aristocratici", "Comandante presto"}
    assert all(s.default_goals for s in styles.values())


def test_tags_multiply_weights_within_the_limits(liesa: Session) -> None:
    cfg = liesa.cfg
    styles = load_playstyles(Path("config/playstyles.toml"))
    none = combine(styles, [], [], cfg)
    assert none.pillar_weights == dict.fromkeys(none.pillar_weights, 1.0) and not none.active
    drain = combine(styles, ["drain"], [], cfg)
    assert drain.pillar_weights["Win"] == 1.5 and drain.role_boost["DRAIN"] == 2.0
    many = combine(styles, ["drain", "combo", "voltron"], [], cfg)  # 1.5 × 1.5 × 1.3 > 2.0
    assert many.pillar_weights["Win"] == cfg.goals.pillar_weight_max
    wipe = combine(styles, ["tokens", "voltron"], [], cfg)  # 0.5 × 0.5 = 0.25 → limited
    assert wipe.role_boost["BOARD_WIPE"] == pytest.approx(1 / cfg.goals.role_boost_max)


def test_role_boost_raises_the_value_of_the_boosted_roles(liesa: Session) -> None:
    styles = goals.playstyles(liesa)
    entry = next(e for e in decks.load_deck(liesa, "liesa").entries if e.intensity("DRAIN") > 0)
    effect = combine(styles, ["drain"], [], liesa.cfg)
    plain = role_part(entry, 1.0, liesa.cfg.opt)
    assert role_part(entry, 1.0, boosted(liesa.cfg, effect).opt) > plain
    assert boosted(liesa.cfg, None) is liesa.cfg  # no tag: the config is untouched


def test_cli_goals_set_show_and_remove(cfg: Config, tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite"
    conn = open_db(path)
    populate(conn, cfg)
    session = Session(cfg, conn)
    import_liesa(session)
    db = ["--db", str(path)]
    run = CliRunner()
    shown = run.invoke(app, ["deck", "goals", "liesa", *db])
    assert shown.exit_code == 0 and "nessun traguardo" in shown.output, shown.output
    changed = run.invoke(
        app,
        ["deck", "goals", "liesa", "--set-playstyle", "Drain,Aristocratici",
         "--goal", "drain_per_turn:6:9", "--goal", "commander_by_t4:70:", *db],
    )  # fmt: skip
    assert changed.exit_code == 0, changed.output
    saved = goals.get(session, "liesa")
    assert saved.playstyles == ("drain", "aristocrats")
    assert saved.goals == (Goal("drain_per_turn", 6, 9), Goal("commander_by_t4", 0.7, None))
    removed = run.invoke(app, ["deck", "goals", "liesa", "--remove-goal", "drain_per_turn", *db])
    assert removed.exit_code == 0, removed.output
    assert [g.metric for g in goals.get(session, "liesa").goals] == ["commander_by_t4"]
    assert run.invoke(app, ["deck", "goals", "liesa", "--goal", "lands:40:30", *db]).exit_code
    assert run.invoke(app, ["deck", "goals", "liesa", "--set-playstyle", "Nope", *db]).exit_code
    cleared = run.invoke(app, ["deck", "goals", "liesa", "--set-playstyle", "", *db])
    assert cleared.exit_code == 0 and goals.get(session, "liesa").playstyles == ()
    assert versions(session) == 1
    conn.close()


def test_a_goal_above_its_max_changes_nothing_in_the_suggestions(liesa: Session) -> None:
    """Liesa has more drain than the band's max: no suggestion exists only to gain drain."""
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))

    def outs(**options: object) -> list[str]:
        result = optimize.optimize(liesa, "liesa", 150, max_changes=20, **options).result  # type: ignore[arg-type]
        return sorted(f"{c.out_name}>{c.in_name}" for c in result.changes)

    plain = outs()
    goals.set_goals(liesa, "liesa", [], [Goal("drain_per_turn", 1, 2)])  # 2.2 is above the max
    assert outs() == plain
    goals.set_goals(liesa, "liesa", ["drain"], [Goal("drain_per_turn", 6, 9)])
    assert outs(respect_goals=False) == plain  # "Rispetta gli obiettivi" off: today's objective
    with_goals = optimize.optimize(liesa, "liesa", 150, max_changes=20).result
    report = with_goals.goals
    assert report["used"] and report["playstyles"] == ["drain"]
    assert report["goals"][0]["before"]["state"] == "off"
    assert versions(liesa) == 1  # nothing is saved as a version (rule 9)

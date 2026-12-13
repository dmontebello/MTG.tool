"""Phase S: the tool suggests, the user builds (AGENTS.md rule 9; docs/06 §6bis, docs/07 rev. S)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tools.fixture_data import import_liesa, populate
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config
from mtgtool.db.connection import open_db
from mtgtool.gui.main_window import MainWindow
from mtgtool.gui.market import Optimize
from mtgtool.optimize.proposal import load_proposal, proposal_cards
from mtgtool.optimize.suggestions import picked_edit
from mtgtool.services import decks, optimize
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session
from mtgtool.settings import save_settings


def version_rows(session: Session) -> tuple[int, int]:
    conn = session.conn
    return (
        conn.execute("SELECT COUNT(*) FROM deck_version").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM deck_version_card").fetchone()[0],
    )


@pytest.fixture
def suggested(liesa: Session) -> optimize.OptimizeOutcome:
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))
    return optimize.optimize(liesa, "liesa", 150, max_changes=20)


def test_optimize_never_writes_a_version(liesa: Session) -> None:
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))
    before = version_rows(liesa)
    optimize.optimize(liesa, "liesa", 150, max_changes=20)
    assert version_rows(liesa) == before
    assert not hasattr(optimize, "accept_proposal")


def test_every_suggestion_has_a_delta_and_all_together_give_the_end_state(
    liesa: Session, suggested: optimize.OptimizeOutcome
) -> None:
    result = suggested.result
    assert result.suggestions
    assert [s.number for s in result.suggestions] == list(range(1, len(result.suggestions) + 1))
    for s in result.suggestions:
        assert set(s.delta_pillars) == {"Consistency", "Efficiency", "Interaction", "Win"}
        assert s.reason
    # applying every suggestion to V0 gives exactly the optimizer's end state S*
    adds, removes = picked_edit(result.suggestions, [s.number for s in result.suggestions])
    plan = decks.prepare_edit(
        liesa, "liesa", adds, removes, result.base_version, preview=True, allow_invalid=True
    )
    stored = proposal_cards(load_proposal(liesa.conn, result.proposal_id))  # type: ignore[arg-type]
    final = {(c.oracle_id, c.board): c.qty for c in stored}
    assert {(c.oracle_id, c.board): c.qty for c in plan.new_cards} == final


def test_picking_is_explicit_and_numbers_are_checked(
    liesa: Session, suggested: optimize.OptimizeOutcome
) -> None:
    proposal_id = suggested.result.proposal_id
    with pytest.raises(ServiceError, match="nothing is pre-selected"):
        optimize.edit_from_suggestions(liesa, "liesa", proposal_id, [])
    with pytest.raises(ServiceError, match="not found"):
        optimize.edit_from_suggestions(liesa, "liesa", proposal_id, [1, 9999])
    before = version_rows(liesa)
    plan = optimize.edit_from_suggestions(liesa, "liesa", proposal_id, [1], simulate=False)
    assert plan.comparison is not None
    assert version_rows(liesa) == before  # a plan is only in memory
    saved = optimize.suggestion_sets(liesa, "liesa")
    assert [s.proposal_id for s in saved] == [proposal_id]
    optimize.drop_suggestion_set(liesa, "liesa", proposal_id)
    assert optimize.suggestion_sets(liesa, "liesa") == []


def test_only_the_newest_sets_are_kept(liesa: Session) -> None:
    liesa.cfg = replace(
        liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=1, keep_suggestion_sets=2)
    )
    ids = [optimize.optimize(liesa, "liesa", 150, max_changes=5).result.proposal_id for _ in "abc"]
    assert [s.proposal_id for s in optimize.suggestion_sets(liesa, "liesa")] == ids[:0:-1]


def test_cli_has_no_apply_or_accept_and_saves_only_on_explicit_save(
    tmp_path: Path, cfg: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "s.sqlite"
    conn = open_db(path)
    populate(conn, cfg)
    session = Session(replace(cfg, opt=replace(cfg.opt, ls_max_iter=1)), conn)
    import_liesa(session)
    conn.close()
    runner = CliRunner()
    db = ["--db", str(path)]
    assert runner.invoke(app, ["deck", "accept", "liesa", "1", *db]).exit_code != 0
    run = runner.invoke(app, ["optimize", "liesa", "--budget", "150", "--apply", *db])
    assert run.exit_code != 0
    run = runner.invoke(app, ["optimize", "liesa", "--budget", "150", "--max-changes", "5", *db])
    assert run.exit_code == 0, run.output
    listing = json.loads(runner.invoke(app, ["optimize", "list", "liesa", "--json", *db]).stdout)
    set_id = str(listing[0]["id"])

    def versions() -> int:
        c = open_db(path)
        try:
            return int(c.execute("SELECT COUNT(*) FROM deck_version").fetchone()[0])
        finally:
            c.close()

    assert versions() == 1
    edit = ["deck", "edit", "liesa", "--suggestions", set_id, *db]
    assert runner.invoke(app, edit).exit_code != 0  # no --pick: nothing is chosen for you
    assert runner.invoke(app, [*edit, "--pick", "1"]).exit_code in (0, 1)
    assert versions() == 1  # still a preview
    assert runner.invoke(app, [*edit, "--pick", "1", "--save"]).exit_code != 0  # needs --note
    assert versions() == 1
    assert runner.invoke(app, ["optimize", "drop", "liesa", set_id, *db]).exit_code == 0


def test_gui_page_has_nothing_pre_selected(qtbot: QtBot, tmp_path: Path, cfg: Config) -> None:
    path = tmp_path / "mtgtool.sqlite"
    conn = open_db(path)
    try:
        populate(conn, cfg)
        import_liesa(Session(cfg, conn))
    finally:
        conn.close()
    save_settings(replace(cfg.defaults, ui=replace(cfg.defaults.ui, first_run_complete=True)))
    window = MainWindow()
    qtbot.addWidget(window)
    errors: list[str] = []
    window.jobs.error.connect(errors.append)
    window.show()
    qtbot.waitUntil(lambda: window.name == "liesa" and not window.jobs.active, timeout=20000)
    page = next(p for p in window.pages if isinstance(p, Optimize))
    window.tabs.setCurrentWidget(page)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    texts = [b.text() for b in page.findChildren(type(page.edit_button))]
    assert not any(word in t.lower() for t in texts for word in ("applica", "accetta", "tutti"))
    assert not page.edit_button.isEnabled()
    page.budget.setValue(150)
    page.start()
    qtbot.waitUntil(lambda: page.table.rowCount() > 0 and not window.jobs.active, timeout=60000)
    assert not errors
    assert page.table.numbers() == []  # nothing is ticked
    assert not page.edit_button.isEnabled()  # "Porta in Modifica" needs at least one choice
    page.table.item(0, 0).setCheckState(page.table.item(0, 0).checkState().Checked)
    assert page.table.numbers() and page.edit_button.isEnabled()
    window.close()

from pathlib import Path

from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck as desktop_deck
from tests.test_gui import open_window

from mtgtool.services import stats
from mtgtool.services.session import Session


def test_spend_by_role_sums_priced_cards(liesa: Session) -> None:
    report = stats.deck_report(liesa, "liesa", 1, simulate=False)
    rows = stats.spend_by_role(report)
    expected = sum(
        cents * entry.qty
        for entry in report.analysis.entries
        if entry.board != "maybe"
        and (cents := report.analysis.price_info[entry.card.oracle_id].cents) is not None
    )
    values = [cents for _, cents in rows]
    assert sum(values) == expected
    assert values == sorted(values, reverse=True)
    assert len({code for code, _ in rows}) == len(rows)


def test_analysis_has_the_spend_tile(qtbot: QtBot, desktop_deck: Path) -> None:
    window, errors = open_window(qtbot)
    window.set_area(1)
    qtbot.waitUntil(
        lambda: window.analysis.report is not None and not window.jobs.active, timeout=20000
    )
    assert window.analysis.spend_tile in window.analysis.tiles
    assert window.analysis.spend_chart.toolTip()
    assert not errors
    window.close()

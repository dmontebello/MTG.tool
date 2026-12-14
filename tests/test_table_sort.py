from pytestqt.qtbot import QtBot

from mtgtool.gui.widgets import Table, sort_key


def test_sort_key_numbers_text_empty() -> None:
    values = ["Zulaport", None, "1,234.50 €", 3, "56%", "abc", "—", "+0.8"]
    ordered = sorted(values, key=sort_key)
    assert ordered[:4] == ["+0.8", 3, "56%", "1,234.50 €"]
    assert ordered[4:6] == ["abc", "Zulaport"]


def test_click_sorts_and_clear_restores(qtbot: QtBot) -> None:
    table = Table("Carta", "Prezzo")
    qtbot.addWidget(table)
    table.fill([("b", 3.0), ("a", 1.0), ("c", 2.0)])
    table.sort_by(1)
    assert [r[0] for r in table.records.rows] == ["a", "c", "b"]
    table.sort_by(1)
    assert [r[0] for r in table.records.rows] == ["b", "c", "a"]
    table.fill([("x", 5.0), ("y", 4.0)])
    assert [r[0] for r in table.records.rows] == ["x", "y"]
    table.clear_sort()
    assert [r[0] for r in table.records.rows] == ["x", "y"]
    table.sort_by(0)
    table.clear_sort()
    assert table.sorted_column == -1


def test_descending_keeps_numbers_first_and_empty_last(qtbot: QtBot) -> None:
    table = Table("Valore")
    qtbot.addWidget(table)
    table.fill([(1,), ("abc",), ("—",), (2,), ("Zeta",)])
    table.sort_by(0)
    assert [r[0] for r in table.records.rows] == [1, 2, "abc", "Zeta", "—"]
    table.sort_by(0)
    assert [r[0] for r in table.records.rows] == [2, 1, "Zeta", "abc", "—"]

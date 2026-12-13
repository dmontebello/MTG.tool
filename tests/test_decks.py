from pathlib import Path

import pytest

from mtgtool.db.repo_cards import find_card
from mtgtool.decks import io_text, versioning
from mtgtool.services import decks
from mtgtool.services.session import Session

DECK = Path(__file__).parent / "fixtures/decks/liesa_v1.txt"


@pytest.mark.parametrize(
    "line", ["1 Sol Ring", "1x Sol Ring", "1 Sol Ring (C21) 263", "1 Sol Ring (C21) 263 *F*"]
)
def test_parse_printing(line: str) -> None:
    result = io_text.parse_text("Commander\n1 Liesa, Shroud of Dusk\n\nDeck\n" + line)
    assert not result.errors
    assert [(r.name, r.qty, r.board) for r in result.lines] == [
        ("Liesa, Shroud of Dusk", 1, "commander"),
        ("Sol Ring", 1, "main"),
    ]


def test_parse_marked_commander_and_apostrophe(session: Session) -> None:
    result = io_text.parse_text("1 Liesa, Shroud of Dusk *CMDR*\n1 Night’s Whisper")
    assert result.lines[0].board == "commander"
    card = find_card(session.conn, result.lines[1].name)
    assert card and card.name == "Night's Whisper"


@pytest.mark.parametrize(
    ("replacement", "error"),
    [
        ("1 Sol Rnig", "Sol Ring"),
        ("2 Arcane Signet", "singleton"),
        ("1 Counterspell", "color identity"),
        ("", "expected 100"),
    ],
)
def test_import_validation(session: Session, replacement: str, error: str) -> None:
    text = DECK.read_text(encoding="utf-8").replace("1 Sol Ring", replacement)
    result = io_text.import_text(session.conn, text, session.cfg)
    assert not result.ok
    assert error in " ".join((*result.errors, *result.unresolved))


def test_roundtrip_and_slots(liesa: Session) -> None:
    before = decks.load_deck(liesa, "liesa")
    text = decks.export_text(liesa, "liesa", 1, sections=True, include_maybe=True)
    parsed = io_text.import_text(liesa.conn, text, liesa.cfg)
    assert parsed.ok
    assert versioning.list_hash(parsed.cards) == versioning.list_hash(before.loaded.meta.cards)
    plan = decks.prepare_edit(
        liesa,
        "liesa",
        ["Mortify"],
        ["Despark"],
        1,
        preview=True,
        allow_invalid=False,
        simulate=False,
    )
    assert not plan.errors and plan.comparison
    assert decks.save_edit(liesa, plan, "Swap") == 2
    after = decks.load_deck(liesa, "liesa", 2)
    old = next(e.card.oracle_id for e in before.entries if e.card.name == "Despark")
    new = next(e.card.oracle_id for e in after.entries if e.card.name == "Mortify")
    assert before.loaded.slots[old, "main"] == after.loaded.slots[new, "main"]
    assert decks.compare_versions(liesa, "liesa", 1, 2).diff.added == ((new, 1),)

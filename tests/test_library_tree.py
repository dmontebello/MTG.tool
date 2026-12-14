"""S03: the library tree, rename a deck, change the note of a version (services and CLI)."""

from dataclasses import replace
from pathlib import Path

import pytest
from tools.fixture_data import import_liesa, populate
from typer.testing import CliRunner

from mtgtool.cli import app
from mtgtool.config import Config
from mtgtool.db.connection import open_db
from mtgtool.services import decklist, decks, desktop
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def second_version(session: Session) -> int:
    plan = decks.prepare_edit(
        session, "liesa", ["Armageddon"], ["Sol Ring"], 1, preview=False, allow_invalid=False,
        simulate=False,
    )  # fmt: skip
    return decks.save_edit(session, plan, "meno mana veloce")


def test_library_tree_lists_decks_versions_newest_first_and_archived(liesa: Session) -> None:
    assert second_version(liesa) == 2
    (node,) = desktop.library_tree(liesa)
    assert node.name == "liesa" and node.commander == "Liesa, Shroud of Dusk"
    assert node.colors == "WB" and not node.archived
    assert [v.version for v in node.versions] == [2, 1]
    assert node.versions[0].note == "meno mana veloce"
    assert node.versions[0].created_at >= node.versions[1].created_at
    desktop.archive(liesa, "liesa")
    (node,) = desktop.library_tree(liesa)  # archived decks stay in the tree, marked
    assert node.archived and len(node.versions) == 2
    assert desktop.library_tree(liesa)[0].name == "liesa"


def test_library_tree_is_part_of_the_library_and_empty_without_decks(session: Session) -> None:
    assert desktop.library_tree(session) == []


def test_rename_deck_keeps_versions_and_refuses_bad_names(liesa: Session) -> None:
    second_version(liesa)
    desktop.rename_deck(liesa, "liesa", "  Liesa mia  ")
    assert [v.version for v in decks.history(liesa, "Liesa mia")] == [1, 2]
    with pytest.raises(ServiceError):
        decks.require_deck(liesa, "liesa")
    with pytest.raises(ServiceError, match="empty"):
        desktop.rename_deck(liesa, "Liesa mia", "   ")
    desktop.rename_deck(liesa, "Liesa mia", "Liesa mia")  # the same name: nothing to do
    with liesa.conn:
        liesa.conn.execute("INSERT INTO deck(name, created_at) VALUES ('altro', 'now')")
    with pytest.raises(ServiceError, match="already exists"):
        desktop.rename_deck(liesa, "Liesa mia", "altro")
    with pytest.raises(ServiceError):
        desktop.rename_deck(liesa, "non esiste", "x")
    assert decks.require_deck(liesa, "Liesa mia")


def test_set_version_note(liesa: Session) -> None:
    second_version(liesa)
    cards_before = decks.load_deck(liesa, "liesa", 2).loaded.meta.cards
    desktop.set_version_note(liesa, "liesa", 2, "  nota nuova ")
    assert {v.version: v.note for v in decks.history(liesa, "liesa")}[2] == "nota nuova"
    assert decks.load_deck(liesa, "liesa", 2).loaded.meta.cards == cards_before
    with pytest.raises(ServiceError, match="empty"):
        desktop.set_version_note(liesa, "liesa", 2, " ")
    with pytest.raises(ServiceError, match="no version 9"):
        desktop.set_version_note(liesa, "liesa", 9, "x")
    with pytest.raises(ServiceError):
        desktop.set_version_note(liesa, "nessuno", 1, "x")


def test_moves_between_versions(liesa: Session) -> None:
    second_version(liesa)
    assert decklist.moves_between(liesa, "liesa", 1, 2) == [("+", "Armageddon"), ("−", "Sol Ring")]
    assert decklist.moves_between(liesa, "liesa", 2, 1) == [("−", "Armageddon"), ("+", "Sol Ring")]
    assert decklist.moves_between(liesa, "liesa", 2, 2) == []


def test_cli_rename_and_note(tmp_path: Path, cfg: Config) -> None:
    path = tmp_path / "c.sqlite"
    conn = open_db(path)
    populate(conn, cfg)
    session = Session(replace(cfg), conn)
    import_liesa(session)
    conn.close()
    runner = CliRunner()
    db = ["--db", str(path)]
    note = runner.invoke(app, ["deck", "note", "liesa", "1", "versione di prova", *db])
    assert note.exit_code == 0, note.output
    assert runner.invoke(app, ["deck", "note", "liesa", "1", " ", *db]).exit_code != 0
    assert runner.invoke(app, ["deck", "note", "liesa", "7", "x", *db]).exit_code != 0
    renamed = runner.invoke(app, ["deck", "rename", "liesa", "Liesa 2", *db])
    assert renamed.exit_code == 0, renamed.output
    assert runner.invoke(app, ["deck", "rename", "liesa", "x", *db]).exit_code != 0  # gone
    listing = runner.invoke(app, ["deck", "history", "Liesa 2", *db])
    assert listing.exit_code == 0 and "versione di prova" in listing.output

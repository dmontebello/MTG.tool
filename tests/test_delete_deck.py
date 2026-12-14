import pytest
from typer.testing import CliRunner

from mtgtool.services import decks, desktop
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def test_delete_needs_the_exact_name(liesa: Session) -> None:
    with pytest.raises(ServiceError, match="type its name"):
        desktop.delete_deck(liesa, "liesa", "Liesa")
    decks.require_deck(liesa, "liesa")


def test_delete_removes_deck_and_versions(liesa: Session) -> None:
    removed = desktop.delete_deck(liesa, "liesa", "liesa")
    assert removed >= 1
    for table in ("deck", "deck_version", "deck_version_card", "deck_version_stats"):
        assert liesa.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    with pytest.raises(ServiceError):
        decks.require_deck(liesa, "liesa")


def test_archive_and_unarchive(liesa: Session) -> None:
    desktop.archive(liesa, "liesa")
    assert liesa.conn.execute("SELECT archived FROM deck").fetchone()[0] == 1
    desktop.unarchive(liesa, "liesa")
    assert liesa.conn.execute("SELECT archived FROM deck").fetchone()[0] == 0


def test_cli_has_delete_command() -> None:
    from mtgtool.cli import app

    result = CliRunner().invoke(app, ["deck", "delete", "--help"])
    assert result.exit_code == 0
    assert "--confirm" in result.output

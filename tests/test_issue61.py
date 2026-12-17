from mtgtool.gui.workers import format_duration, progress_text
from mtgtool.services import desktop, stats
from mtgtool.services.progress import CancelToken
from mtgtool.services.session import Session


def test_progress_text_formats() -> None:
    assert format_duration(5) == "5 s"
    assert format_duration(125) == "2 min 5 s"
    assert format_duration(3720) == "1 h 2 min"
    assert progress_text("Mazzo x", 1, 4, 10) == "Mazzo x · 1/4 (25%) · circa 30 s alla fine"
    assert progress_text("Mazzo x", 0, 4, 3) == "Mazzo x · 0/4 (0%)"
    assert progress_text("Sync", 0, 0, 65) == "Sync · 1 min 5 s"
    assert progress_text("Sync", 0, 0, 0.5) == "Sync"


def test_library_reports_deck_count(liesa: Session) -> None:
    calls: list[tuple[str, int, int, str]] = []

    def progress(stage: str, done: int, total: int, message: str) -> None:
        calls.append((stage, done, total, message))

    desktop.library(liesa, progress, CancelToken())
    assert ("library", 1, 1, "Mazzo liesa") in calls


def test_marginal_report_counts_cards(liesa: Session) -> None:
    counts: list[tuple[int, int]] = []

    def progress(stage: str, done: int, total: int, message: str) -> None:
        if stage == "marginal":
            counts.append((done, total))

    stats.marginal_report(liesa, "liesa", 1, progress=progress)
    done, total = counts[-1]
    assert done == total > 0

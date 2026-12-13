"""G2: calibration tool (docs/04 §15) with synthetic Commandersalt values from known weights."""

import csv
from pathlib import Path

import numpy as np
import pytest
from tools.calibrate import (
    WEIGHT_KEYS,
    fit_power_weights,
    pearson,
    power_from,
    read_csv,
    render_toml,
    run,
)
from tools.fixture_data import FIXTURES, populate

from mtgtool.config import Config
from mtgtool.db.connection import open_db

KNOWN = (0.40, 0.10, 0.20, 0.30)  # consistency, efficiency, interaction, win (sum 1)

GROUPS = {
    "ramp": [
        "Sol Ring", "Arcane Signet", "Orzhov Signet", "Talisman of Hierarchy", "Mind Stone",
        "Fellwar Stone", "Commander's Sphere", "Thought Vessel",
    ],
    "removal": [
        "Swords to Plowshares", "Path to Exile", "Vindicate", "Anguished Unmaking", "Despark",
        "Utter End", "Sheoldred's Edict",
    ],
    "wipes": ["Wrath of God", "Damnation", "Toxic Deluge", "Farewell", "Austere Command"],
    "drain": [
        "Blood Artist", "Zulaport Cutthroat", "Vito, Thorn of the Dusk Rose", "Sanguine Bond",
        "Exquisite Blood", "Bastion of Remembrance", "Falkenrath Noble",
        "Gray Merchant of Asphodel", "Dictate of Erebos", "Martyr's Bond", "Butcher of Malakir",
        "Cruel Celebrant",
    ],
    "tutors": ["Demonic Tutor", "Vampiric Tutor", "Enlightened Tutor", "Imperial Seal"],
    "draw": [
        "Phyrexian Arena", "Read the Bones", "Night's Whisper", "Sign in Blood", "Skullclamp"
    ],
}  # fmt: skip
VARIANTS = {
    "base": (),
    "no-ramp-removal": ("ramp", "removal"),
    "no-wipes-drain": ("wipes", "drain"),
    "no-tutors-draw": ("tutors", "draw"),
    "no-ramp-drain-draw": ("ramp", "drain", "draw"),
    "no-removal-wipes-tutors": ("removal", "wipes", "tutors"),
}


def variant(text: str, dropped: tuple[str, ...]) -> str:
    """The Liesa list with every card of the given groups replaced by a basic land."""
    names = {n for g in dropped for n in GROUPS[g]}
    lines, swap = [], 0
    for line in text.splitlines():
        name = line.partition(" ")[2]
        if name in names:
            line = f"1 {('Plains', 'Swamp')[swap % 2]}"
            swap += 1
        lines.append(line)
    return "\n".join(lines) + "\n"


def test_fit_recovers_known_weights() -> None:
    rng = np.random.default_rng(7)
    pillars = rng.uniform(20, 80, size=(12, 4))
    cs = power_from(pillars, KNOWN)
    weights = fit_power_weights(pillars, cs)
    assert weights == pytest.approx(KNOWN, abs=0.02)


def test_fit_clips_negative_weights_and_normalises() -> None:
    rng = np.random.default_rng(3)
    pillars = rng.uniform(20, 80, size=(10, 4))
    cs = power_from(pillars, (0.6, 0.0, 0.0, 0.4)) + 0.3 * (pillars[:, 1] / 10)
    weights = fit_power_weights(pillars, cs)
    assert (weights >= 0).all()
    assert weights.sum() == pytest.approx(1.0)


def test_pearson_is_undefined_for_constant_series() -> None:
    assert pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None
    assert pearson([1.0, 2.0, 3.0], [2.0, 4.0, 6.0]) == pytest.approx(1.0)


def test_example_csv_has_liesa_with_empty_values() -> None:
    rows = read_csv(Path(__file__).resolve().parents[1] / "calibration/calibration.csv")
    assert [r.deck_name for r in rows] == ["liesa"]
    assert all(v is None for v in rows[0].cs.values())


def test_calibration_recovers_known_weights_on_fixture_decks(
    cfg: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "fixture.sqlite"
    conn = open_db(database)
    populate(conn, cfg)
    conn.close()
    text = (FIXTURES / "decks/liesa_v1.txt").read_text(encoding="utf-8")
    (tmp_path / "decks").mkdir()
    for name, dropped in VARIANTS.items():
        (tmp_path / "decks" / f"{name}.txt").write_text(variant(text, dropped), encoding="utf-8")
    columns = ["deck_name", "list_file", "cs_power", "cs_consistency", "cs_efficiency"]
    columns += ["cs_interaction", "cs_win", "cs_bracket", "note"]

    def write_csv(cs_power: dict[str, float]) -> Path:
        path = tmp_path / "calibration.csv"
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            for name in VARIANTS:
                power = cs_power.get(name)
                writer.writerow(
                    [name, f"decks/{name}.txt", "" if power is None else power] + [""] * 6
                )
        return path

    # the temporary copy keeps the user's DB untouched: the source file must not change
    before = database.read_bytes()
    report_path, toml_path = tmp_path / "report.md", tmp_path / "calibrated.toml"
    quiet = lambda _: None  # noqa: E731
    first = run(
        write_csv({}),
        300,
        database,
        report_path,
        toml_path,
        with_optimize=False,
        say=quiet,
    )
    assert first.fit.weights is None and not toml_path.exists()  # no Commandersalt data yet
    matrix = np.array([r.pillars for r in first.rows])
    assert len(first.rows) == len(VARIANTS)
    assert np.linalg.matrix_rank(matrix) == len(WEIGHT_KEYS)  # the synthetic decks vary enough
    synthetic = power_from(matrix, KNOWN)
    second = run(
        write_csv(
            {
                r.row.deck_name: round(float(p), 6)
                for r, p in zip(first.rows, synthetic, strict=True)
            }
        ),
        300,
        database,
        report_path,
        toml_path,
        with_optimize=False,
        say=quiet,
    )
    assert second.fit.weights == pytest.approx(KNOWN, abs=0.02)
    assert database.read_bytes() == before
    assert "[power.weights]" in toml_path.read_text(encoding="utf-8")
    assert "Report di taratura" in report_path.read_text(encoding="utf-8")


def test_render_toml_lists_the_four_weights() -> None:
    text = render_toml(KNOWN)
    assert all(f"{key} = " in text for key in WEIGHT_KEYS)

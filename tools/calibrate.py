"""Calibration of the tool against Commandersalt (docs/04 §15, rev. 2026-12-13).

``uv run python tools/calibrate.py [--csv calibration/calibration.csv] [--sims 2000]``

Works on a TEMPORARY COPY of the database (never on the user's one): imports every list of the
CSV, computes the full stats with a seeded simulation, compares them with the values copied by hand
from Commandersalt, proposes new power weights (``config/calibrated.toml``, never loaded
automatically) and writes ``calibration/report.md``. For every deck it also runs the optimizer with
a budget of 50 % of its price and reports constraints, lands, basics, combos, pillar deltas and
timings.
"""

from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from mtgtool.config import Config, db_path, load_config
from mtgtool.db.connection import open_db
from mtgtool.decks import io_text
from mtgtool.decks.data import load_entries
from mtgtool.domain.models import DeckEntry
from mtgtool.metrics.common import commander_identity
from mtgtool.metrics.power import power_base
from mtgtool.services import decks as decks_service
from mtgtool.services import optimize as optimize_service
from mtgtool.services.session import Session
from mtgtool.services.stats import deck_report

ROOT = Path(__file__).resolve().parents[1]
PILLARS = ("Consistency", "Efficiency", "Interaction", "Win")
WEIGHT_KEYS = ("consistency", "efficiency", "interaction", "win")
CS_COLUMNS = ("cs_power", "cs_consistency", "cs_efficiency", "cs_interaction", "cs_win")
MAX_UNRESOLVED = 2  # docs/04 §15: more unrecognized cards than this and the row is excluded
ANOMALY_POINTS = 5.0  # a pillar this far below V0 in the optimizer test is reported
BUDGET_FRACTION = 0.5
MIN_FIT_ROWS = len(PILLARS)
UNRESOLVED_LINE = re.compile(r"line (\d+):")


# --------------------------------------------------------------------------- input


@dataclass(frozen=True, slots=True)
class CsRow:
    """One line of ``calibration.csv``; ``None`` = value not filled in."""

    deck_name: str
    list_file: str
    cs: Mapping[str, float | None]
    cs_bracket: int | None = None
    note: str = ""

    @property
    def internal_name(self) -> str:
        """Name inside the temporary DB: never collides with a deck the user already has."""
        return f"calibration-{self.deck_name}"

    @property
    def excluded_from_fit(self) -> bool:
        """Commandersalt sits on a floor: reported, not fitted (docs/04 §15)."""
        return "floor" in self.note.lower()


def _number(text: str | None) -> float | None:
    if text is None or not text.strip():
        return None
    return float(text.strip().replace(",", "."))


def read_csv(path: Path) -> list[CsRow]:
    """Rows of the CSV; lines starting with ``#`` and empty ones are ignored."""
    with path.open(encoding="utf-8-sig", newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    rows: list[CsRow] = []
    for record in csv.DictReader(lines):
        name = (record.get("deck_name") or "").strip()
        if not name:
            continue
        bracket = _number(record.get("cs_bracket"))
        rows.append(
            CsRow(
                deck_name=name,
                list_file=(record.get("list_file") or f"decks/{name}.txt").strip(),
                cs={column: _number(record.get(column)) for column in CS_COLUMNS},
                cs_bracket=None if bracket is None else int(bracket),
                note=(record.get("note") or "").strip(),
            )
        )
    return rows


# --------------------------------------------------------------------------- statistics


def fit_power_weights(
    pillars: NDArray[np.float64], cs_power: NDArray[np.float64]
) -> NDArray[np.float64]:
    """Least squares ``cs_power ≈ 10 × Σ w_p × pillar_p / 100``; negatives → 0, then Σ w = 1."""
    solution, *_ = np.linalg.lstsq(pillars / 10.0, cs_power, rcond=None)
    clipped = np.clip(solution, 0.0, None)
    total = float(clipped.sum())
    if total <= 0.0:
        raise ValueError("the fit gave no positive weight")
    return np.asarray(clipped / total, dtype=np.float64)


def power_from(pillars: NDArray[np.float64], weights: Sequence[float]) -> NDArray[np.float64]:
    return np.asarray(10.0 * pillars @ np.asarray(weights) / 100.0, dtype=np.float64)


def mae(a: Sequence[float], b: Sequence[float]) -> float:
    return float(np.mean(np.abs(np.asarray(a) - np.asarray(b))))


def pearson(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Pearson correlation; ``None`` if undefined (fewer than 2 points or a constant series)."""
    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if len(x) < 2 or float(x.std()) == 0.0 or float(y.std()) == 0.0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def line_fit(tool: Sequence[float], cs: Sequence[float]) -> tuple[float, float] | None:
    """Diagnostic ``cs ≈ a + b × tool``; ``None`` if the tool values do not vary."""
    x = np.asarray(tool, dtype=float)
    if len(x) < 2 or float(x.std()) == 0.0:
        return None
    slope, intercept = np.polyfit(x, np.asarray(cs, dtype=float), 1)
    return float(intercept), float(slope)


# --------------------------------------------------------------------------- computation


@dataclass(frozen=True, slots=True)
class ToolRow:
    """The tool's numbers for one deck of the CSV."""

    row: CsRow
    pillars: tuple[float, float, float, float]
    power_base: float  # unrounded, with the weights of the configuration
    power: float
    bracket: int
    price_cents: int
    ignored_cards: tuple[str, ...] = ()


@dataclass(slots=True)
class Skipped:
    deck_name: str
    reason: str


def _strip_lines(text: str, numbers: set[int]) -> str:
    return "\n".join(
        "" if index + 1 in numbers else line for index, line in enumerate(text.splitlines())
    )


def import_row(
    session: Session, row: CsRow, base_dir: Path, say: Callable[[str], None]
) -> tuple[str | None, tuple[str, ...]]:
    """Import one list; returns ``(error, ignored cards)``. Up to 2 unknown cards are dropped."""
    path = base_dir / row.list_file
    if not path.is_file():
        return f"list file not found: {path}", ()
    text = path.read_text(encoding="utf-8")
    probe = io_text.import_text(session.conn, text, session.cfg, allow_invalid=True)
    ignored: tuple[str, ...] = ()
    if probe.unresolved or probe.errors:
        if probe.errors or len(probe.unresolved) > MAX_UNRESOLVED:
            for message in (*probe.errors, *probe.unresolved):
                say(f"  {row.deck_name}: {message}")
            return (
                f"{len(probe.unresolved)} unrecognised card(s) / {len(probe.errors)} error(s)",
                (),
            )
        numbers = {int(m.group(1)) for u in probe.unresolved if (m := UNRESOLVED_LINE.match(u))}
        for message in probe.unresolved:
            say(f"  {row.deck_name}: ignored — {message}")
        text = _strip_lines(text, numbers)
        ignored = tuple(probe.unresolved)
    outcome = decks_service.import_deck(
        session,
        row.internal_name,
        text,
        "calibration",
        allow_invalid=True,
        on_note=lambda _: None,
        check_size=False,  # temporary DB copy; up to 2 unknown cards may have been dropped
    )
    if not outcome.ok or outcome.failure:
        return "; ".join((*outcome.errors, outcome.failure or "")) or "import failed", ()
    return None, ignored


def measure(session: Session, row: CsRow, ignored: tuple[str, ...]) -> ToolRow:
    report = deck_report(session, row.internal_name, None)
    payload = report.payload
    pillars = tuple(float(payload["pillars"][p]) for p in PILLARS)
    return ToolRow(
        row=row,
        pillars=pillars,  # type: ignore[arg-type]
        power_base=power_base(payload["pillars"], session.cfg),
        power=float(payload["power"]),
        bracket=int(payload["bracket"]),
        price_cents=int(payload["price_total_cents"]),
        ignored_cards=ignored,
    )


@dataclass(frozen=True, slots=True)
class OptimizeCheck:
    """Optimizer run at a fraction of the deck price (docs/04 §15 rev. G2)."""

    deck_name: str
    budget_cents: int
    spent_cents: int
    violations: tuple[str, ...]
    relaxed: tuple[str, ...]
    lands_before: float
    lands_after: float
    basics_out: tuple[tuple[str, int], ...]
    basics_in: tuple[tuple[str, int], ...]
    combos_kept: int
    combos_lost: int
    pillar_deltas: tuple[float, ...]
    anomalies: tuple[str, ...]
    solver_seconds: float
    search_seconds: float
    wall_seconds: float
    error: str | None = None


def constraint_violations(
    session: Session, result: Any, entries_before: Sequence[DeckEntry]
) -> tuple[str, ...]:
    """Hard constraints of docs/06 §4 (1)(2)(3) checked on the proposal's final list."""
    final = load_entries(session.conn, result.cards)
    main = [e for e in final if e.board == "main"]
    problems: list[str] = []
    if sum(e.qty for e in main) != session.cfg.metrics.n_cards:
        problems.append(f"{sum(e.qty for e in main)} main cards")
    if any(e.qty > 1 and not e.card.is_basic for e in main):
        problems.append("non-singleton")
    identity = set(commander_identity(entries_before))
    if any(not set(e.card.color_identity) <= identity for e in final):
        problems.append("outside the colour identity")
    if result.spent_cents > result.budget_cents:
        problems.append(f"over budget ({result.spent_cents} > {result.budget_cents})")
    locked = {e.card.oracle_id for e in entries_before if e.locked}
    if locked - {e.card.oracle_id for e in final}:
        problems.append("a locked card left")
    return tuple(problems)


def optimize_check(session: Session, tool: ToolRow) -> OptimizeCheck:
    name = tool.row.deck_name
    budget_cents = round(tool.price_cents * BUDGET_FRACTION)
    started = time.perf_counter()
    try:
        outcome = optimize_service.optimize(session, tool.row.internal_name, budget_cents / 100)
    except Exception as exc:  # the report must list a failed deck, not stop the run
        return OptimizeCheck(
            name, budget_cents, 0, (), (), 0, 0, (), (), 0, 0, (), (), 0, 0,
            time.perf_counter() - started, error=f"{type(exc).__name__}: {exc}",
        )  # fmt: skip
    wall = time.perf_counter() - started
    result = outcome.result
    entries_before = outcome.deck.entries
    old = result.old_stats["pillars"]
    new = result.new_stats["pillars"]
    deltas = tuple(float(new[p]) - float(old[p]) for p in PILLARS)  # type: ignore[index]
    anomalies = tuple(
        f"{p} {d:+.1f}" for p, d in zip(PILLARS, deltas, strict=True) if d < -ANOMALY_POINTS
    )
    return OptimizeCheck(
        deck_name=name,
        budget_cents=budget_cents,
        spent_cents=result.spent_cents,
        violations=constraint_violations(session, result, entries_before),
        relaxed=result.relaxed,
        lands_before=float(result.old_stats["lands"]["land_count"]),  # type: ignore[index]
        lands_after=float(result.new_stats["lands"]["land_count"]),  # type: ignore[index]
        basics_out=result.basics_out,
        basics_in=result.basics_in,
        combos_kept=len(result.combos_kept),
        combos_lost=len(result.combos_lost),
        pillar_deltas=deltas,
        anomalies=anomalies,
        solver_seconds=result.solver_seconds,
        search_seconds=result.search_seconds,
        wall_seconds=wall,
    )


# --------------------------------------------------------------------------- calibration


@dataclass(frozen=True, slots=True)
class Fit:
    """Result of the calibration over the rows that have Commandersalt numbers."""

    used: tuple[str, ...]
    weights: tuple[float, ...] | None
    current: tuple[float, ...]
    mae_before: float | None
    mae_after: float | None
    pearson_power: float | None
    pillar_stats: Mapping[str, tuple[int, float | None, float | None, tuple[float, float] | None]]
    note: str = ""


def calibrate(rows: Sequence[ToolRow], cfg: Config) -> Fit:
    """Compare tool and Commandersalt, fit the power weights (docs/04 §15 steps 2-3)."""
    current = tuple(float(getattr(cfg.power.weights, k)) for k in WEIGHT_KEYS)
    usable = [r for r in rows if r.row.cs["cs_power"] is not None and not r.row.excluded_from_fit]
    stats: dict[str, tuple[int, float | None, float | None, tuple[float, float] | None]] = {}
    for index, pillar in enumerate(PILLARS):
        pairs = [
            (r.pillars[index], float(v))
            for r in rows
            if (v := r.row.cs[f"cs_{pillar.lower()}"]) is not None
        ]
        tool, cs = [p[0] for p in pairs], [p[1] for p in pairs]
        stats[pillar] = (
            len(pairs),
            mae(tool, cs) if pairs else None,
            pearson(tool, cs),
            line_fit(tool, cs) if pairs else None,
        )
    pairs_power = [(r.power_base, float(r.row.cs["cs_power"] or 0.0)) for r in usable]
    corr = pearson([p[0] for p in pairs_power], [p[1] for p in pairs_power])
    if len(usable) < MIN_FIT_ROWS:
        note = (
            f"dati insufficienti: servono almeno {MIN_FIT_ROWS} mazzi con cs_power "
            f"(trovati {len(usable)}); minimo consigliato 15"
        )
        return Fit(
            tuple(r.row.deck_name for r in usable), None, current, None, None, corr, stats, note
        )
    matrix = np.array([r.pillars for r in usable], dtype=float)
    cs = np.array([float(r.row.cs["cs_power"] or 0.0) for r in usable])
    weights = fit_power_weights(matrix, cs)
    return Fit(
        used=tuple(r.row.deck_name for r in usable),
        weights=tuple(float(w) for w in weights),
        current=current,
        mae_before=mae(power_from(matrix, current), cs),
        mae_after=mae(power_from(matrix, weights), cs),
        pearson_power=corr,
        pillar_stats=stats,
    )


# --------------------------------------------------------------------------- output


def _fmt(value: float | None, digits: int = 2) -> str:
    return "n/d" if value is None else f"{value:.{digits}f}"


def render_toml(weights: Sequence[float]) -> str:
    lines = [
        "# Pesi del power proposti da tools/calibrate.py (docs/04 §15).",
        "# NON caricato automaticamente: per applicarli copiare queste chiavi in",
        "# %APPDATA%\\MTGtool\\config.override.toml (docs/11 §3).",
        "[power.weights]",
        *(f"{key} = {w:.4f}" for key, w in zip(WEIGHT_KEYS, weights, strict=True)),
    ]
    return "\n".join(lines) + "\n"


def render_tool_table(rows: Sequence[ToolRow]) -> list[str]:
    lines = [
        "| Mazzo | Prezzo | Power tool (base / finale) | CS power | Δ | Consistency | Efficiency "
        "| Interaction | Win | Bracket tool / CS | Note |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        cs_power = r.row.cs["cs_power"]
        delta = None if cs_power is None else r.power_base - cs_power
        cells = []
        for index, pillar in enumerate(PILLARS):
            cs_value = r.row.cs[f"cs_{pillar.lower()}"]
            cells.append(
                f"{r.pillars[index]:.1f}" + ("" if cs_value is None else f" / {cs_value:g}")
            )
        bracket_cs = "–" if r.row.cs_bracket is None else str(r.row.cs_bracket)
        note = r.row.note + (" (esclusa dal fit)" if r.row.excluded_from_fit else "")
        lines.append(
            f"| {r.row.deck_name} | {r.price_cents / 100:.2f} € | {r.power_base:.2f} / "
            f"{r.power:.1f} | {_fmt(cs_power, 1)} | {_fmt(delta, 2)} | {' | '.join(cells)} | "
            f"{r.bracket} / {bracket_cs} | {note} |"
        )
    return lines


def render_fit(fit: Fit) -> list[str]:
    lines = [f"Mazzi usati nel fit: {', '.join(fit.used) or 'nessuno'}", ""]
    if fit.weights is None:
        lines += [f"**{fit.note}**", ""]
    else:
        lines += [
            "| Pilastro | Peso attuale | Peso proposto |",
            "|---|---|---|",
            *(
                f"| {p} | {c:.3f} | {w:.3f} |"
                for p, c, w in zip(PILLARS, fit.current, fit.weights, strict=True)
            ),
            "",
            f"MAE del power: {_fmt(fit.mae_before)} → {_fmt(fit.mae_after)} "
            "(pesi attuali → proposti).",
            "",
        ]
    lines += [
        f"Pearson power (base) tool vs CS: {_fmt(fit.pearson_power)}",
        "",
        "| Pilastro | N | MAE (riferimenti diversi) | Pearson | cs ≈ a + b × tool |",
        "|---|---|---|---|---|",
    ]
    for pillar, (n, error, corr, line) in fit.pillar_stats.items():
        diag = "n/d" if line is None else f"{line[0]:.2f} + {line[1]:.2f} × tool"
        lines.append(f"| {pillar} | {n} | {_fmt(error)} | {_fmt(corr)} | {diag} |")
    return lines


def render_optimize(checks: Sequence[OptimizeCheck]) -> list[str]:
    lines = [
        f"Budget = {BUDGET_FRACTION:.0%} del prezzo del mazzo. L'ottimizzatore produce "
        "suggerimenti "
        "(nessuna versione è salvata): le colonne descrivono lo stato che si avrebbe applicandoli "
        f"TUTTI, solo a titolo di verifica. Anomalia = un pilastro sotto V0 di oltre "
        f"{ANOMALY_POINTS:g} punti.",
        "",
        "| Mazzo | Budget → spesa (tutti applicati) | Vincoli | Rilassati "
        "| Terre prima → dopo | Base tolte "
        "| Combo (mantenute / perse) | Δ Consistency | Δ Efficiency | Δ Interaction | Δ Win "
        "| Tempi (solver / ricerca / totale) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in checks:
        if c.error:
            lines.append(
                f"| {c.deck_name} | {c.budget_cents / 100:.2f} € | ERRORE: {c.error} |" + " |" * 9
            )
            continue
        basics = ", ".join(f"{q}× {n}" for n, q in c.basics_out) or "nessuna"
        added = ", ".join(f"{q}× {n}" for n, q in c.basics_in)
        basics += f" (aggiunte: {added})" if added else ""
        lines.append(
            f"| {c.deck_name} | {c.budget_cents / 100:.2f} → {c.spent_cents / 100:.2f} € | "
            f"{'rispettati' if not c.violations else 'VIOLATI: ' + '; '.join(c.violations)} | "
            f"{'; '.join(c.relaxed) or 'nessuno'} | {c.lands_before:g} → {c.lands_after:g} | "
            f"{basics} | {c.combos_kept} / {c.combos_lost} | "
            + " | ".join(f"{d:+.1f}" for d in c.pillar_deltas)
            + f" | {c.solver_seconds:.1f} / {c.search_seconds:.1f} / {c.wall_seconds:.1f} s |"
        )
    anomalies = [(c.deck_name, a) for c in checks for a in c.anomalies]
    lines += ["", "### Anomalie", ""]
    lines += [f"- **{name}**: {a}" for name, a in anomalies] or ["Nessuna."]
    return lines


def render_report(
    rows: Sequence[ToolRow],
    fit: Fit,
    checks: Sequence[OptimizeCheck],
    skipped: Sequence[Skipped],
    sims: int,
    toml_written: bool,
) -> str:
    out = [
        "# Report di taratura",
        "",
        f"Generato il {datetime.now(UTC):%Y-%m-%d %H:%M} UTC da `tools/calibrate.py` "
        f"({sims} partite per mazzo, seed della configurazione). "
        "Lavora su una copia temporanea del DB.",
        "",
        "## Tool contro Commandersalt",
        "",
        *render_tool_table(rows),
        "",
        "Nelle colonne dei pilastri: valore del tool / valore Commandersalt (riferimenti diversi: "
        "confrontare la correlazione, non il valore).",
        "",
    ]
    if skipped:
        out += ["### Righe escluse", ""] + [f"- {s.deck_name}: {s.reason}" for s in skipped] + [""]
    ignored = [(r.row.deck_name, c) for r in rows for c in r.ignored_cards]
    if ignored:
        out += ["### Carte non riconosciute (ignorate)", ""]
        out += [f"- {name}: {card}" for name, card in ignored] + [""]
    out += ["## Pesi del power", "", *render_fit(fit), ""]
    out += [
        "`config/calibrated.toml` scritto."
        if toml_written
        else "`config/calibrated.toml` NON scritto (dati insufficienti).",
        "",
        "## Ottimizzatore al 50 % del prezzo",
        "",
        *render_optimize(checks),
        "",
    ]
    return "\n".join(out)


# --------------------------------------------------------------------------- main


@dataclass(frozen=True, slots=True)
class RunResult:
    fit: Fit
    rows: tuple[ToolRow, ...]
    checks: tuple[OptimizeCheck, ...]
    skipped: tuple[Skipped, ...]


def run(
    csv_path: Path,
    sims: int,
    db: Path | None,
    report_path: Path,
    toml_path: Path,
    *,
    with_optimize: bool = True,
    say: Callable[[str], None] = print,
) -> RunResult:
    """Full run on a temporary copy of the database."""
    cfg = load_config()
    cfg = replace(
        cfg,
        sim=replace(cfg.sim, n_games=sims),
        defaults=replace(cfg.defaults, sim=replace(cfg.defaults.sim, n_games_default=sims)),
    )
    source = db if db is not None else db_path(cfg)
    if not source.is_file():
        raise SystemExit(f"database not found: {source}")
    csv_rows = read_csv(csv_path)
    if not csv_rows:
        raise SystemExit(f"no deck in {csv_path}")
    rows: list[ToolRow] = []
    skipped: list[Skipped] = []
    checks: list[OptimizeCheck] = []
    with tempfile.TemporaryDirectory(prefix="mtgtool-calibration-") as directory:
        copy = Path(directory) / "calibration.sqlite"
        src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
        dst = sqlite3.connect(copy)
        try:
            src.backup(dst)  # consistent copy even if the source is in WAL mode
        finally:
            src.close()
            dst.close()
        session = Session(cfg, open_db(copy, create=False))
        try:
            for csv_row in csv_rows:
                say(f"== {csv_row.deck_name}")
                error, ignored = import_row(session, csv_row, csv_path.parent, say)
                if error:
                    skipped.append(Skipped(csv_row.deck_name, error))
                    continue
                tool = measure(session, csv_row, ignored)
                rows.append(tool)
                if with_optimize and tool.price_cents > 0:
                    checks.append(optimize_check(session, tool))
        finally:
            session.close()
    fit = calibrate(rows, cfg)
    toml_written = fit.weights is not None
    if fit.weights is not None:
        toml_path.parent.mkdir(parents=True, exist_ok=True)
        toml_path.write_text(render_toml(fit.weights), encoding="utf-8")
    report = render_report(rows, fit, checks, skipped, sims, toml_written)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    say(report)
    return RunResult(fit, tuple(rows), tuple(checks), tuple(skipped))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate the power level against Commandersalt.")
    parser.add_argument("--csv", type=Path, default=ROOT / "calibration/calibration.csv")
    parser.add_argument("--sims", type=int, default=2000, help="simulated games per deck")
    parser.add_argument(
        "--db", type=Path, default=None, help="source database (default: the user's)"
    )
    parser.add_argument("--report", type=Path, default=ROOT / "calibration/report.md")
    parser.add_argument("--toml", type=Path, default=ROOT / "config/calibrated.toml")
    parser.add_argument("--no-optimize", action="store_true", help="skip the 50 % budget runs")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # Windows consoles
    run(
        args.csv,
        args.sims,
        args.db,
        args.report,
        args.toml,
        with_optimize=not args.no_optimize,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

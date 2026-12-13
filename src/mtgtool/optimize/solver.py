"""Backend-independent MIP interface of the optimizer (docs/11 §8).

The model of docs/06 §4 is linear with binary/integer variables, so it is described once as a
:class:`MipModel` and solved by HiGHS (default, ``highspy``: wheels for Windows ARM64 and x64) or,
if installed, by OR-Tools CP-SAT (``pip install mtgtool[ortools]``; integer coefficients only).
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

INF = math.inf
BACKENDS = ("highs", "ortools")
OPTIMAL = "OPTIMAL"
FEASIBLE = "FEASIBLE"
INFEASIBLE = "INFEASIBLE"
UNKNOWN = "UNKNOWN"
INT_TOL = 1e-6
OR_TOOLS_DET_TIME_FACTOR = 5  # wall-clock cap relative to the deterministic time limit
MAX_SEED = 2**31 - 1


class SolverUnavailableError(Exception):
    """The requested backend is not installed on this platform."""


@dataclass(slots=True)
class MipModel:
    """``maximize obj·x`` subject to ``lo ≤ A x ≤ hi`` and ``lb ≤ x ≤ ub`` (some ``x`` integer)."""

    var_names: list[str] = field(default_factory=list)
    lb: list[float] = field(default_factory=list)
    ub: list[float] = field(default_factory=list)
    integer: list[bool] = field(default_factory=list)
    obj: list[float] = field(default_factory=list)  # to MAXIMIZE
    rows: list[tuple[list[int], list[float], float, float]] = field(default_factory=list)

    def add_var(self, name: str, lb: float, ub: float, *, integer: bool = True) -> int:
        self.var_names.append(name)
        self.lb.append(lb)
        self.ub.append(ub)
        self.integer.append(integer)
        self.obj.append(0.0)
        return len(self.var_names) - 1

    def add_binary(self, name: str) -> int:
        return self.add_var(name, 0.0, 1.0)

    def add_row(self, terms: Mapping[int, float], lo: float = -INF, hi: float = INF) -> None:
        """Constraint ``lo ≤ Σ coef·x[i] ≤ hi`` (zero coefficients are dropped)."""
        items = [(i, c) for i, c in terms.items() if c != 0]
        self.rows.append(([i for i, _ in items], [c for _, c in items], lo, hi))

    def set_objective(self, terms: Mapping[int, float]) -> None:
        """Objective to MAXIMIZE."""
        self.obj = [0.0] * len(self.var_names)
        for i, c in terms.items():
            self.obj[i] = float(c)


@dataclass(frozen=True, slots=True)
class MipSolution:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN
    objective: float
    values: list[float]
    seconds: float

    @property
    def usable(self) -> bool:
        return self.status in (OPTIMAL, FEASIBLE)


def solve(
    model: MipModel, *, time_limit_s: float, seed: int, backend: str = "highs"
) -> MipSolution:
    """Solve with the chosen backend (deterministic for a fixed ``seed``)."""
    if backend == "highs":
        return _solve_highs(model, time_limit_s, seed)
    if backend == "ortools":
        return _solve_ortools(model, time_limit_s, seed)
    raise ValueError(f"unknown solver backend {backend!r} (expected one of {BACKENDS})")


def backend_available(backend: str) -> bool:
    """Whether the backend's Python package can be imported here."""
    module = {"highs": "highspy", "ortools": "ortools"}.get(backend)
    if module is None:
        return False
    try:
        __import__(module)
    except ImportError:
        return False
    return True


# --------------------------------------------------------------------------- HiGHS
def _solve_highs(model: MipModel, time_limit_s: float, seed: int) -> MipSolution:
    try:
        import highspy
    except ImportError as exc:
        raise SolverUnavailableError("highspy is not installed (it is a core dependency)") from exc
    highs = highspy.Highs()  # type: ignore[no-untyped-call]
    highs.setOptionValue("output_flag", False)  # silent
    highs.setOptionValue("threads", 1)  # determinism
    highs.setOptionValue("random_seed", seed % MAX_SEED)
    highs.setOptionValue("mip_rel_gap", 1e-6)
    highs.setOptionValue("time_limit", float(time_limit_s))
    n = len(model.var_names)
    highs.addVars(n, model.lb, model.ub)
    int_cols = [i for i in range(n) if model.integer[i]]
    if int_cols:
        highs.changeColsIntegrality(
            len(int_cols),
            int_cols,
            np.full(len(int_cols), int(highspy.HighsVarType.kInteger), dtype=np.uint8),
        )
    for i, cost in enumerate(model.obj):
        if cost:
            highs.changeColCost(i, cost)
    highs.changeObjectiveSense(highspy.ObjSense.kMaximize)
    inf = highspy.kHighsInf
    for idx, coef, lo, hi in model.rows:
        highs.addRow(-inf if lo == -INF else lo, inf if hi == INF else hi, len(idx), idx, coef)
    started = time.perf_counter()
    highs.run()
    elapsed = time.perf_counter() - started
    status = highs.getModelStatus()
    if status == highspy.HighsModelStatus.kOptimal:
        label = OPTIMAL
    elif status in (
        highspy.HighsModelStatus.kInfeasible,
        highspy.HighsModelStatus.kUnboundedOrInfeasible,
    ):
        return MipSolution(INFEASIBLE, 0.0, [], elapsed)
    elif highs.getInfo().primal_solution_status == highspy.kSolutionStatusFeasible:
        label = FEASIBLE  # stopped (time limit) with a feasible incumbent
    else:
        return MipSolution(UNKNOWN, 0.0, [], elapsed)
    values = list(highs.getSolution().col_value)
    for i in int_cols:
        values[i] = float(round(values[i]))
    return MipSolution(label, highs.getInfo().objective_function_value, values, elapsed)


# --------------------------------------------------------------------------- OR-Tools
def _solve_ortools(model: MipModel, time_limit_s: float, seed: int) -> MipSolution:
    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:
        raise SolverUnavailableError(
            "OR-Tools is not installed: `pip install mtgtool[ortools]` "
            "(no wheel for Windows ARM64; use the default HiGHS backend there)"
        ) from exc
    if not all(model.integer):
        raise ValueError("the OR-Tools backend needs integer variables only")
    cp = cp_model.CpModel()
    xs = [
        cp.new_int_var(round(model.lb[i]), round(model.ub[i]), model.var_names[i])
        for i in range(len(model.var_names))
    ]
    for idx, coef, lo, hi in model.rows:
        if any(c != round(c) for c in coef):
            raise ValueError("the OR-Tools backend needs integer coefficients")
        expr = sum(round(c) * xs[i] for i, c in zip(idx, coef, strict=True))
        if lo != -INF:
            cp.add(expr >= math.ceil(lo))
        if hi != INF:
            cp.add(expr <= math.floor(hi))
    cp.maximize(sum(round(c) * xs[i] for i, c in enumerate(model.obj) if c))
    solver = cp_model.CpSolver()
    solver.parameters.max_deterministic_time = float(time_limit_s)
    solver.parameters.max_time_in_seconds = float(time_limit_s) * OR_TOOLS_DET_TIME_FACTOR
    solver.parameters.num_search_workers = 8
    solver.parameters.interleave_search = True
    solver.parameters.random_seed = seed % MAX_SEED
    started = time.perf_counter()
    status = solver.solve(cp)
    elapsed = time.perf_counter() - started
    if status == cp_model.OPTIMAL:
        label = OPTIMAL
    elif status == cp_model.FEASIBLE:
        label = FEASIBLE
    elif status == cp_model.INFEASIBLE:
        return MipSolution(INFEASIBLE, 0.0, [], elapsed)
    else:
        return MipSolution(UNKNOWN, 0.0, [], elapsed)
    return MipSolution(
        label, solver.objective_value, [float(solver.value(v)) for v in xs], elapsed
    )

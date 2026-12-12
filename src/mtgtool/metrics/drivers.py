"""Power-level drivers loaded from ``config/drivers.toml`` (docs/04 §10).

Conditions and values are small arithmetic/boolean expressions over named metrics,
evaluated by a whitelist AST interpreter (no ``eval``).
"""

from __future__ import annotations

import ast
import operator
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

KINDS = ("boost", "penalty", "cap", "floor")
METRIC_NAMES = (
    "gc_count", "fast_mana_count", "tutor_count", "two_card_combos", "early_two_card",
    "combo_score", "avg_mv", "ramp_eff", "synergy_score", "land_delta", "castability_mean",
    "removal_eff", "wipe_eff", "finisher_eff", "drain_score",
    "consistency", "efficiency", "interaction", "win",
)  # fmt: skip
_BIN_OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_CMP_OPS: dict[type[ast.cmpop], Callable[[Any, Any], bool]] = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}
_FUNCTIONS: dict[str, Callable[..., float]] = {"min": min, "max": max, "abs": abs}


class DriverError(Exception):
    """Invalid driver definition or expression."""


@dataclass(frozen=True, slots=True)
class DriverRule:
    code: str
    kind: str
    condition: ast.Expression
    value: ast.Expression
    label_it: str
    cards: str


def _parse(expression: str, where: str) -> ast.Expression:
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise DriverError(f"{where}: bad expression {expression!r}: {exc}") from exc
    called = {
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    unknown = {
        n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in called
    } - set(METRIC_NAMES)
    if unknown:
        raise DriverError(f"{where}: unknown metric(s) {sorted(unknown)} (allowed: {METRIC_NAMES})")
    evaluate(tree, dict.fromkeys(METRIC_NAMES, 1.0))  # dry run: syntax and operators
    return tree


def evaluate(node: ast.AST, names: Mapping[str, float]) -> Any:
    """Evaluate a whitelisted expression (numbers, names, + - * /, comparisons, and/or/not)."""
    if isinstance(node, ast.Expression):
        return evaluate(node.body, names)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float | bool):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise DriverError(f"unknown metric {node.id!r}")
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.Not):
        value = evaluate(node.operand, names)
        return -value if isinstance(node.op, ast.USub) else not value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = evaluate(node.left, names)
        right = evaluate(node.right, names)
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.BoolOp):
        values = [evaluate(v, names) for v in node.values]
        return all(values) if isinstance(node.op, ast.And) else any(values)
    if isinstance(node, ast.Compare):
        left = evaluate(node.left, names)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            if type(op) not in _CMP_OPS:
                raise DriverError(f"operator {type(op).__name__} not allowed")
            right = evaluate(comparator, names)
            if not _CMP_OPS[type(op)](left, right):
                return False
            left = right
        return True
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        return _FUNCTIONS[node.func.id](*(evaluate(a, names) for a in node.args))
    raise DriverError(f"expression element {type(node).__name__} not allowed")


def load_drivers(path: Path) -> tuple[DriverRule, ...]:
    """Parse ``drivers.toml`` into rules (file order is evaluation order)."""
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    rules: list[DriverRule] = []
    for i, d in enumerate(raw.get("driver", [])):
        where = f"driver[{i}] {d.get('code', '?')}"
        if d.get("kind") not in KINDS:
            raise DriverError(f"{where}: kind must be one of {KINDS}")
        rules.append(
            DriverRule(
                code=d["code"],
                kind=d["kind"],
                condition=_parse(str(d["condition"]), where),
                value=_parse(str(d["value"]), where),
                label_it=d["label_it"],
                cards=d.get("cards", "none"),
            )
        )
    return tuple(rules)

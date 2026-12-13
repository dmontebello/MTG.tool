import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from mtgtool.config import load_config
from mtgtool.services.session import Session
from mtgtool.services.stats import deck_report, stats_json


def assert_golden(actual: Any, expected: Any, path: str = "stats") -> None:
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys(), path
        for key, value in expected.items():
            assert_golden(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        assert len(actual) == len(expected), path
        for index, (item, value) in enumerate(zip(actual, expected, strict=True)):
            assert_golden(item, value, f"{path}[{index}]")
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, abs=1e-6, rel=0), path
    else:
        assert actual == expected, path


def test_liesa_golden(liesa: Session) -> None:
    # Use the production simulation settings for the golden.
    session = replace(liesa, cfg=load_config())
    expected = json.loads((Path(__file__).parent / "golden/liesa_v1_stats.json").read_bytes())
    assert_golden(stats_json(deck_report(session, "liesa", 1)), expected)

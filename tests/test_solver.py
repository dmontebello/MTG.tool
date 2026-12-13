import pytest

from mtgtool.optimize.solver import INFEASIBLE, OPTIMAL, MipModel, backend_available, solve


def fixture_model() -> MipModel:
    model = MipModel()
    cards = [model.add_binary(f"card_{n}") for n in range(3)]
    lands = model.add_var("basic", 0, 3)
    model.add_row({cards[0]: 4, cards[1]: 2, cards[2]: 3, lands: 1}, hi=7)
    model.add_row(dict.fromkeys((*cards, lands), 1), lo=4, hi=4)
    model.set_objective({cards[0]: 9, cards[1]: 3, cards[2]: 5, lands: 1})
    return model


def test_highs_integer_solution() -> None:
    result = solve(fixture_model(), time_limit_s=2, seed=8)
    assert result.status == OPTIMAL and result.objective == 12
    assert result.values == pytest.approx([1, 0, 0, 3])
    impossible = fixture_model()
    impossible.add_row({0: 1}, lo=2)
    assert solve(impossible, time_limit_s=2, seed=8).status == INFEASIBLE


@pytest.mark.skipif(not backend_available("ortools"), reason="requires optional OR-Tools wheel")
def test_highs_and_ortools_agree() -> None:
    model = fixture_model()
    results = [
        solve(model, time_limit_s=2, seed=8, backend=backend) for backend in ("highs", "ortools")
    ]
    assert all(r.status == OPTIMAL for r in results)
    assert results[0].objective == pytest.approx(results[1].objective, abs=1e-6, rel=0)

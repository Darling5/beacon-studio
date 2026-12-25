import pytest
from evaluate import evaluate, match


def test_duplicate_prediction_and_boundary():
    assert match([[0, 0]], [[2, 0], [2, 0]], 2) == [2]
    assert match([[0, 0]], [[2.0001, 0]], 2) == []


def test_cardinality_before_distance():
    # Picking the coincident pair would lose the second in-range match.
    assert sorted(match([[0, 0], [2, 0]], [[0, 0], [-2, 0]], 2)) == [2, 2]
    assert sorted(match([[0, 0], [1, 0]], [[0, 0], [1, 0]], 2)) == [0, 0]


def test_sections_cannot_cancel_or_cross_match():
    cases = [
        dict(group="x", section="a", reference=[[1, 1]], before=[], after=[[1, 1]]),
        dict(group="x", section="b", reference=[], before=[[1, 1]], after=[]),
    ]
    report = evaluate(cases)
    assert report["sources"] == 1
    v = report["totals"]["before"]
    assert v["matched"] == v["count_delta"] == 0 and v["absolute_count_error"] == 2
    assert (
        v["median_m"] is None and report["sections"][0]["before"]["extra_rate"] is None
    )
    assert report["totals"]["after"]["miss_rate"] == 0
    with pytest.raises(ValueError):
        evaluate(cases * 2)
    with pytest.raises(ValueError):
        match([[float("nan"), 1]], [], 2)

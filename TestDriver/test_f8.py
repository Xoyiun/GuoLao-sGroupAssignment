import math

import pytest

import SearchCompare as searchCompare
from Constants import INVALID_FIELD, OK

pytestmark = pytest.mark.f8


def Database():
    return {
        "courses": [
            {
                "course_id": "A", "title": "A", "credits": 3,
                "required": False, "teacher": "T", "classroom_id": "R1",
                "capacity": 30, "enrolled_count": 0,
                "time_slots": [{"day": 1, "period": "1"}],
            },
            {
                "course_id": "B", "title": "B", "credits": 3,
                "required": False, "teacher": "T", "classroom_id": "R1",
                "capacity": 30, "enrolled_count": 0,
                "time_slots": [{"day": 2, "period": "1"}],
            },
        ],
        "students": [{"student_id": "S1", "enrolled_courses": []}],
    }


def test_compares_real_search_metrics_and_returns_documented_shape():
    database = Database()
    ok, code, metrics = searchCompare.CompareAlgorithms(database, "S1", {
        "required_courses": ["A"],
    })

    assert (ok, code) == (True, OK)
    assert set(metrics) == {"brute_force", "backtracking", "winner"}
    for algorithm in ("brute_force", "backtracking"):
        result = metrics[algorithm]
        assert set(result) == {"time_seconds", "nodes_searched"}
        assert math.isfinite(result["time_seconds"]) and result["time_seconds"] > 0
        assert isinstance(result["nodes_searched"], int) and result["nodes_searched"] > 0
    assert metrics["brute_force"]["nodes_searched"] == 2
    assert metrics["backtracking"]["nodes_searched"] == 3
    assert metrics["winner"] == "brute_force"


@pytest.mark.parametrize(
    ("student_id", "preferences"),
    [
        ("UNKNOWN", {}),
        ("S1", None),
        ("S1", {"required_courses": ["MISSING"]}),
        ("S1", {"candidate_courses": "A"}),
    ],
)
def test_invalid_student_or_preferences_return_empty_metrics(student_id, preferences):
    assert searchCompare.CompareAlgorithms(Database(), student_id, preferences) == (
        False, INVALID_FIELD, {},
    )


def test_required_and_candidate_duplicatesAreCountedOnce():
    ok, code, metrics = searchCompare.CompareAlgorithms(
        Database(), "S1", {
            "required_courses": ["A", "A"],
            "candidate_courses": ["A", "B", "B"],
        },
    )

    assert (ok, code) == (True, OK)
    assert metrics["brute_force"]["nodes_searched"] == 4
    assert metrics["backtracking"]["nodes_searched"] == 7


def test_equalNodeCountsChooseBruteForce():
    """兩種演算法搜尋節點數相同時，依契約固定選 brute_force。"""
    ok, code, metrics = searchCompare.CompareAlgorithms(
        Database(), "S1", {"required_courses": [], "candidate_courses": []},
    )

    assert (ok, code) == (True, OK)
    assert metrics["brute_force"]["nodes_searched"] == 1
    assert metrics["backtracking"]["nodes_searched"] == 1
    assert metrics["winner"] == "brute_force"

import math
from typing import Any

import pytest

import ScheduleOptimizer as optimizer
from Constants import INVALID_FIELD, NO_FEASIBLE_SCHEDULE, OK

pytestmark = pytest.mark.f7


def Course(
    courseId: str,
    slots: list[tuple[int, str]],
    credits: int = 3,
    capacity: int = 30,
    enrolled: int = 0,
) -> dict[str, Any]:
    return {
        "course_id": courseId, "title": courseId, "credits": credits,
        "required": False, "teacher": "T", "classroom_id": "R1",
        "capacity": capacity, "enrolled_count": enrolled,
        "time_slots": [{"day": day, "period": period} for day, period in slots],
    }


def Database(enrolledCourses: list[str] | None = None) -> dict[str, Any]:
    return {
        "courses": [
            Course("REQ", [(1, "1")], 3),
            Course("A", [(2, "1")], 3),
            Course("B", [(3, "1")], 2),
            Course("CLASH", [(1, "1")], 3),
            Course("D", [(2, "1")], 3),
            Course("EARLY", [(4, "1")], 3),
            Course("NOT_EARLY", [(4, "2")], 3),
            Course("COMPACT", [(5, "1"), (5, "2")], 3),
            Course("SPREAD", [(5, "1"), (5, "9")], 3),
            Course("FULL", [(4, "1")], 3, capacity=1, enrolled=1),
            Course("BLOCKED", [(6, "4")], 3),
            Course("LATE_SAME_DAY", [(1, "9")], 3),
            Course("LATE_OTHER_DAY", [(2, "9")], 3),
        ],
        "students": [{
            "student_id": "S1", "name": "S", "department": "CS",
            "max_credits": 25, "enrolled_courses": enrolledCourses or [],
        }],
        "classrooms": [{"classroom_id": "R1", "capacity": 50, "equipment": []}],
        "campus_graph": {},
    }


def Search(
    database: dict[str, Any],
    **preferences: Any,
) -> tuple[bool, str, list[dict[str, Any]], list[str]]:
    defaults: dict[str, Any] = {
        "min_credits": 0,
        "max_credits": 25,
        "required_courses": [],
        "candidate_courses": [],
    }
    defaults.update(preferences)
    return optimizer.SearchOptimalSchedules(database, "S1", defaults)


def test_searches_feasible_plans_includes_required_courses_and_explains_scores() -> None:
    ok, code, plans, diagnostics = Search(
        Database(),
        min_credits=5,
        max_credits=8,
        required_courses=["REQ"],
        candidate_courses=["A", "B", "CLASH", "FULL", "BLOCKED"],
        blocked_slots=[{"day": 6, "period": "4"}],
    )

    assert ok and code == OK and diagnostics == []
    assert {tuple(plan["courses"]) for plan in plans} == {
        ("A", "B", "REQ"), ("A", "REQ"), ("B", "REQ"),
    }
    assert sorted(plan["total_credits"] for plan in plans) == [5, 6, 8]
    assert plans == sorted(plans, key=lambda plan: (-plan["score"], plan["courses"]))
    assert all(0 <= plan["score"] <= 100 for plan in plans)
    assert plans[0]["score_details"]["campus_days"]["weight"] == 1
    assert plans[0]["score_details"]["campus_days"]["weighted_score"] == pytest.approx(
        plans[0]["score_details"]["campus_days"]["score"] / 4,
    )
    scoreFields = {"value", "score", "weight", "weighted_score"}
    assert all(set(detail) == scoreFields for detail in plans[0]["score_details"].values())


def test_preference_weights_change_schedule_ranking() -> None:
    database = Database()
    common: dict[str, Any] = {
        "min_credits": 6,
        "max_credits": 6,
        "required_courses": ["REQ"],
        "candidate_courses": ["LATE_SAME_DAY", "LATE_OTHER_DAY"],
    }

    days_ok, _, days_plans, _ = Search(
        database, **common, preference_weights={"campus_days": 1},
    )
    gaps_ok, _, gaps_plans, _ = Search(
        database, **common, preference_weights={"gap_periods": 1},
    )

    assert days_ok and gaps_ok
    assert days_plans[0]["courses"] == ["LATE_SAME_DAY", "REQ"]
    assert gaps_plans[0]["courses"] == ["LATE_OTHER_DAY", "REQ"]
    assert days_plans[0]["score"] != gaps_plans[0]["score"]


@pytest.mark.parametrize(
    ("weight", "candidateIds", "expectedCourse"),
    [
        ("early_classes", ["EARLY", "NOT_EARLY"], "NOT_EARLY"),
        ("compactness", ["COMPACT", "SPREAD"], "COMPACT"),
    ],
)
def test_early_and_compactness_preferences_affect_ranking(
    weight: str,
    candidateIds: list[str],
    expectedCourse: str,
) -> None:
    ok, _, plans, _ = Search(
        Database(), min_credits=3, max_credits=3,
        candidate_courses=candidateIds,
        preference_weights={weight: 1},
    )

    assert ok
    assert plans[0]["courses"] == [expectedCourse]
    assert set(plans[0]["score_details"]) == {
        "campus_days", "gap_periods", "early_classes", "compactness",
    }


def test_large_finite_weights_keep_scores_finite() -> None:
    ok, _, plans, _ = Search(
        Database(), min_credits=3, max_credits=3,
        candidate_courses=["A"],
        preference_weights={"campus_days": 1e308, "gap_periods": 1e308},
    )

    assert ok
    assert math.isfinite(plans[0]["score"])
    assert plans[0]["score"] == pytest.approx(
        sum(item["weighted_score"] for item in plans[0]["score_details"].values()),
    )


def test_exact_credit_boundaries_and_maximum_are_enforced() -> None:
    at_minimum = Search(
        Database(), min_credits=3, max_credits=3,
        required_courses=["REQ"], candidate_courses=["A"],
    )
    at_maximum = Search(
        Database(), min_credits=6, max_credits=6,
        required_courses=["REQ"], candidate_courses=["A"],
    )
    above_maximum = Search(
        Database(), min_credits=7, max_credits=7,
        required_courses=["REQ"], candidate_courses=["A"],
    )

    assert at_minimum[0] and at_minimum[2][0]["total_credits"] == 3
    assert at_maximum[0] and at_maximum[2][0]["total_credits"] == 6
    assert above_maximum[:3] == (False, NO_FEASIBLE_SCHEDULE, [])
    assert any("學分" in reason for reason in above_maximum[3])


def test_required_course_missing_returns_infeasible_diagnostic() -> None:
    ok, code, plans, diagnostics = Search(
        Database(), min_credits=1, required_courses=["MISSING"],
    )

    assert (ok, code, plans) == (False, NO_FEASIBLE_SCHEDULE, [])
    assert any("必修課程 MISSING" in reason and "不存在" in reason for reason in diagnostics)


def test_required_full_course_returns_infeasible_diagnostic() -> None:
    ok, code, plans, diagnostics = Search(
        Database(), min_credits=1, required_courses=["FULL"],
    )

    assert (ok, code, plans) == (False, NO_FEASIBLE_SCHEDULE, [])
    assert any("FULL" in reason and "額滿" in reason for reason in diagnostics)


def test_required_course_in_blocked_slot_returns_infeasible_diagnostic() -> None:
    ok, code, plans, diagnostics = Search(
        Database(), min_credits=1, required_courses=["REQ"],
        blocked_slots=[{"day": 1, "period": "1"}],
    )

    assert (ok, code, plans) == (False, NO_FEASIBLE_SCHEDULE, [])
    assert any("禁止" in reason for reason in diagnostics)


def test_conflicting_candidate_combinations_are_excluded() -> None:
    database = Database()
    database["courses"].append(Course("CLASH_A", [(5, "1")]))
    database["courses"].append(Course("CLASH_B", [(5, "1")]))

    ok, _, plans, _ = Search(
        database, min_credits=6, max_credits=6,
        candidate_courses=["CLASH_A", "CLASH_B"],
    )

    assert not ok
    assert plans == []


def test_conflicts_with_existing_enrollment_are_excluded() -> None:
    ok, code, plans, diagnostics = Search(
        Database(["REQ"]), min_credits=6, max_credits=6,
        candidate_courses=["CLASH"],
    )

    assert (ok, code, plans) == (False, NO_FEASIBLE_SCHEDULE, [])
    assert any("已選課程 REQ" in reason and "衝堂" in reason for reason in diagnostics)


def test_enrolled_course_counts_toward_credit_range_and_output() -> None:
    ok, code, plans, diagnostics = Search(
        Database(["REQ"]), min_credits=6, max_credits=6,
        candidate_courses=["A"],
    )

    assert ok and code == OK and diagnostics == []
    assert plans[0]["courses"] == ["A", "REQ"]
    assert plans[0]["total_credits"] == 6


def test_input_validation_rejects_bad_types_ranges_weights_and_slot_data() -> None:
    invalid_preferences: list[dict[str, Any]] = [
        {"min_credits": True},
        {"min_credits": 8, "max_credits": 3},
        {"required_courses": "REQ"},
        {"candidate_courses": [""]},
        {"preference_weights": {"campus_days": -1}},
        {"preference_weights": {"unknown": 1}},
        {"preference_weights": {"campus_days": 0}},
        {"blocked_slots": [{"day": 8, "period": "1"}]},
    ]

    for preferences in invalid_preferences:
        ok, code, plans, diagnostics = Search(Database(), **preferences)
        assert (ok, code, plans) == (False, INVALID_FIELD, [])
        assert diagnostics


def test_unknown_student_is_rejected() -> None:
    assert optimizer.SearchOptimalSchedules(Database(), "UNKNOWN", {}) == (
        False, INVALID_FIELD, [], ["找不到學生 UNKNOWN"],
    )


def test_unknown_candidate_course_is_rejected() -> None:
    ok, code, plans, diagnostics = Search(
        Database(), candidate_courses=["UNKNOWN"],
    )

    assert (ok, code, plans) == (False, INVALID_FIELD, [])
    assert any("候選課程 UNKNOWN 不存在" in reason for reason in diagnostics)


def test_equal_score_schedules_are_stably_sorted_without_duplicate_combinations() -> None:
    ok, code, plans, diagnostics = Search(
        Database(), min_credits=6, max_credits=6,
        required_courses=["REQ"],
        candidate_courses=["A", "D", "A", "REQ"],
    )
    scheduleIds = [tuple(plan["courses"]) for plan in plans]

    assert ok and code == OK and diagnostics == []
    assert scheduleIds == [("A", "REQ"), ("D", "REQ")]
    assert plans[0]["score"] == plans[1]["score"]
    assert plans == sorted(plans, key=lambda plan: (-plan["score"], plan["courses"]))

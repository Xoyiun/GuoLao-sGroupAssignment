import pytest

import ScheduleOptimizer as optimizer
from Constants import INVALID_FIELD, NO_FEASIBLE_SCHEDULE, OK

pytestmark = pytest.mark.f7


def Course(courseId, slots, credits=3, capacity=30):
    return {
        "course_id": courseId, "title": courseId, "credits": credits,
        "required": False, "teacher": "T", "classroom_id": "R1",
        "capacity": capacity, "enrolled_count": 0,
        "time_slots": [{"day": day, "period": period} for day, period in slots],
    }


def Database():
    return {
        "courses": [
            Course("REQ", [(1, "1")], 3),
            Course("A", [(2, "1")], 3),
            Course("B", [(3, "1")], 2),
            Course("CLASH", [(1, "1")], 3),
        ],
        "students": [{
            "student_id": "S1", "name": "S", "department": "CS",
            "max_credits": 25, "enrolled_courses": [],
        }],
        "classrooms": [{"classroom_id": "R1", "capacity": 50, "equipment": []}],
        "campus_graph": {},
    }


def test_searches_feasible_plans_and_sorts_by_score():
    ok, code, plans = optimizer.SearchOptimalSchedules(Database(), "S1", {
        "min_credits": 5, "max_credits": 8,
        "required_courses": ["REQ"], "candidate_courses": ["A", "B", "CLASH"],
    })
    assert ok and code == OK
    assert plans
    assert plans == sorted(plans, key=lambda plan: (-plan["score"], plan["courses"]))


def test_search_rejects_credit_limit():
    assert optimizer.SearchOptimalSchedules(Database(), "S1", {
        "min_credits": 20, "max_credits": 20,
        "required_courses": ["REQ"], "candidate_courses": ["A", "B"],
    }) == (False, NO_FEASIBLE_SCHEDULE, [])


# ======================================================================
# T06–T08：搜尋結果依偏好分數排序（迭代 4 TDD 第 3 輪，先寫測試再實作）
# ======================================================================
def PreferenceDatabase(enrolled=()):
    """EARLY 星期一第 1–2 節、LATE 星期一第 5–6 節、E 星期三第 5 節，各 3 學分。"""
    database = Database()
    database["courses"] = [
        Course("EARLY", [(1, "1"), (1, "2")]),
        Course("LATE", [(1, "5"), (1, "6")]),
        Course("E", [(3, "5")]),
    ]
    database["students"][0]["enrolled_courses"] = list(enrolled)
    return database


def OneOfTwo(**extra):
    """EARLY、LATE 只能選一門（學分上下限都是 3）。"""
    return {"min_credits": 3, "max_credits": 3, "candidate_courses": ["EARLY", "LATE"], **extra}


def test_SearchRanksByPreferenceScore():
    """T06：預設避開早八 → LATE 第一；早八權重 0 → 同分依代號 EARLY 第一；EARLY 設為偏好課程 → EARLY 第一。"""
    ok, code, plans = optimizer.SearchOptimalSchedules(PreferenceDatabase(), "S1", OneOfTwo())
    assert (ok, code) == (True, OK)
    assert [plan["courses"] for plan in plans] == [["LATE"], ["EARLY"]]
    assert [plan["score"] for plan in plans] == [0.5, -1.0]
    assert plans[0]["metrics"]["early_periods"] == 0 and plans[1]["metrics"]["early_periods"] == 1

    _, _, plans = optimizer.SearchOptimalSchedules(
        PreferenceDatabase(), "S1", OneOfTwo(weights={"early_periods": 0}))
    assert [plan["courses"] for plan in plans] == [["EARLY"], ["LATE"]]

    _, _, plans = optimizer.SearchOptimalSchedules(
        PreferenceDatabase(), "S1", OneOfTwo(preferred_courses=["EARLY"]))
    assert plans[0]["courses"] == ["EARLY"] and plans[0]["metrics"]["preferred_ratio"] == 1.0


def test_SearchCountsEnrolledCoursesInMetrics():
    """T07：學生已選星期三的 E，方案只排星期一的課，到校天數仍是 2 天。"""
    _, _, plans = optimizer.SearchOptimalSchedules(PreferenceDatabase(enrolled=["E"]), "S1", OneOfTwo())
    assert all(plan["metrics"]["campus_days"] == 2 for plan in plans)
    assert all(plan["metrics"]["credits"] == 3 for plan in plans)  # 學分只算方案中新排入的課


@pytest.mark.parametrize("extra", [
    {"weights": {"lunch_break": 1}},
    {"weights": {"early_periods": -2}},
    {"preferred_courses": "EARLY"},
])
def test_SearchRejectsInvalidPreferences(extra):
    """T08：權重或偏好課程格式錯誤 → INVALID_FIELD。"""
    assert optimizer.SearchOptimalSchedules(PreferenceDatabase(), "S1", OneOfTwo(**extra)) == (
        False, INVALID_FIELD, [])


def test_SearchTreatsEnrolledRequiredCourseAsSatisfied():
    """缺陷 D16：必修課學生已經選了，不能再被當成跟自己衝堂而找不到方案；已選的課不重複排入。"""
    ok, code, plans = optimizer.SearchOptimalSchedules(PreferenceDatabase(enrolled=["E"]), "S1", {
        "min_credits": 3, "max_credits": 3, "required_courses": ["E"], "candidate_courses": ["LATE"],
    })
    assert (ok, code) == (True, OK)
    assert [plan["courses"] for plan in plans] == [["LATE"]]


# ======================================================================
# F7-R01～R09 驗收測試（迭代 4 依需求逐條補齊；實作已完成，非 TDD 紀錄）
# ======================================================================
import copy


def ThreeFreeCourses():
    """X、Y、Z 各 3 學分，分別在星期一、二、三第 5 節，彼此不衝堂。"""
    database = Database()
    database["courses"] = [Course("X", [(1, "5")]), Course("Y", [(2, "5")]), Course("Z", [(3, "5")])]
    return database


def test_EveryPlanContainsAllRequiredCourses():
    """F7-R01：每一份方案都包含全部必修課。"""
    _, _, plans = optimizer.SearchOptimalSchedules(ThreeFreeCourses(), "S1", {
        "required_courses": ["X"], "candidate_courses": ["Y", "Z"], "min_credits": 3, "max_credits": 9})
    assert plans and all("X" in plan["courses"] for plan in plans)


def test_BlockedSlotsAndFullCoursesAreExcluded():
    """F7-R02、R04：落在禁止時段或已額滿的候選課不會出現在任何方案。"""
    database = ThreeFreeCourses()
    database["courses"][2]["enrolled_count"] = database["courses"][2]["capacity"]  # Z 額滿
    _, _, plans = optimizer.SearchOptimalSchedules(database, "S1", {
        "candidate_courses": ["X", "Y", "Z"], "min_credits": 3, "max_credits": 9,
        "blocked_slots": [{"day": 2, "period": "5"}]})  # Y 在禁止時段
    assert [plan["courses"] for plan in plans] == [["X"]]


def test_SearchReturnsEveryCombinationOnce():
    """F7-R05：三門互不衝堂、學分 3–6 → 恰好 6 種組合（單門 3 種＋兩門 3 種），沒有重複。"""
    _, _, plans = optimizer.SearchOptimalSchedules(ThreeFreeCourses(), "S1", {
        "candidate_courses": ["X", "Y", "Z"], "min_credits": 3, "max_credits": 6})
    combinations = sorted(tuple(sorted(plan["courses"])) for plan in plans)
    assert combinations == [("X",), ("X", "Y"), ("X", "Z"), ("Y",), ("Y", "Z"), ("Z",)]


def test_ContradictoryCreditLimitsGiveNoPlan():
    """F7-R08：最低學分大於最高學分 → NO_FEASIBLE_SCHEDULE。"""
    assert optimizer.SearchOptimalSchedules(ThreeFreeCourses(), "S1", {
        "candidate_courses": ["X", "Y"], "min_credits": 12, "max_credits": 6}) == (False, NO_FEASIBLE_SCHEDULE, [])


def test_SearchDoesNotModifyData():
    """F7-R09：搜尋前後課程人數、學生已選課程完全不變。"""
    database = PreferenceDatabase(enrolled=["E"])
    before = copy.deepcopy(database)
    optimizer.SearchOptimalSchedules(database, "S1", OneOfTwo(preferred_courses=["EARLY"]))
    assert database == before


def test_DuplicateRequiredCoursesAreDeduplicated():
    """必修清單若重複填寫同一門課，BuildSearchProblem 只保留一次，避免被當成兩門必修課檢查。"""
    ok, code, problem = optimizer.BuildSearchProblem(ThreeFreeCourses(), "S1", {
        "required_courses": ["X", "X"], "candidate_courses": ["Y", "Z"], "min_credits": 3, "max_credits": 9})
    assert (ok, code) == (True, OK)
    assert [course["course_id"] for course in problem["required"]] == ["X"]
    assert [course["course_id"] for course in problem["candidates"]] == ["Y", "Z"]

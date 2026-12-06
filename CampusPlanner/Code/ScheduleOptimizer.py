"""F7 多條件最佳課表搜尋與偏好評分。"""

from math import isfinite
from typing import Any, cast

from Constants import INVALID_FIELD, NO_FEASIBLE_SCHEDULE, OK, VALID_DAYS, VALID_PERIODS
import CourseDataManager as courseDataManager
from TimeSlotUtils import TimeSlotsOverlap

PREFERENCE_KEYS = ("campus_days", "gap_periods", "early_classes", "compactness")
PERIOD_INDEX = {period: index for index, period in enumerate(VALID_PERIODS, start=1)}


def SearchOptimalSchedules(
    database: Any,
    studentId: Any,
    preferences: Any,
) -> tuple[bool, str, list[dict[str, Any]], list[str]]:
    """搜尋可行課表，回傳狀態、錯誤碼、方案及診斷訊息。

    preferences 支援 min_credits、max_credits、required_courses、
    candidate_courses、blocked_slots 與 preference_weights。權重指標為
    campus_days、gap_periods、early_classes、compactness；未指定權重預設為 1。
    """
    if not isinstance(database, dict) or not isinstance(preferences, dict):
        return False, INVALID_FIELD, [], ["資料庫或搜尋條件格式錯誤"]
    if not isinstance(studentId, str) or not studentId.strip():
        return False, INVALID_FIELD, [], ["學生識別資料無效"]

    databaseData = cast(dict[str, Any], database)
    preferencesData = cast(dict[str, Any], preferences)
    student: Any = courseDataManager.FindStudent(databaseData, studentId)
    if not student:
        return False, INVALID_FIELD, [], [f"找不到學生 {studentId}"]

    minCredits: object = preferencesData.get("min_credits", 9)
    maxCredits: object = preferencesData.get("max_credits", student.get("max_credits", 25))
    requiredIds = _NormalizeCourseIds(preferencesData.get("required_courses", []))
    candidateIds = _NormalizeCourseIds(preferencesData.get("candidate_courses", []))
    normalizedBlockedSlots = _NormalizeBlockedSlots(preferencesData.get("blocked_slots", []))
    weights = _NormalizeWeights(preferencesData.get("preference_weights", {}))

    if (
        not isinstance(minCredits, int)
        or isinstance(minCredits, bool)
        or minCredits < 0
        or not isinstance(maxCredits, int)
        or isinstance(maxCredits, bool)
        or maxCredits < minCredits
    ):
        return False, INVALID_FIELD, [], ["最低與最高學分必須是非負整數，且最低學分不得高於最高學分"]
    if requiredIds is None or candidateIds is None:
        return False, INVALID_FIELD, [], ["必修及候選課程必須是有效課程代號清單"]
    if normalizedBlockedSlots is None:
        return False, INVALID_FIELD, [], ["禁止時段格式錯誤"]
    if weights is None:
        return False, INVALID_FIELD, [], [
            "偏好權重只能使用已定義的非負有限數值指標，且至少一項大於零",
        ]
    if sum(weights.values()) <= 0:
        return False, INVALID_FIELD, [], ["偏好權重必須是非負有限數值，且至少一項大於零"]

    enrolledIds = _NormalizeCourseIds(student.get("enrolled_courses", []))
    if enrolledIds is None:
        return False, INVALID_FIELD, [], ["學生已選課程清單格式錯誤"]

    diagnostics: list[str] = []
    enrolledCourses: list[dict[str, Any]] = []
    for courseId in dict.fromkeys(enrolledIds):
        course: Any = courseDataManager.FindCourse(databaseData, courseId)
        if course is None:
            diagnostics.append(f"已選課程 {courseId} 不存在")
        else:
            enrolledCourses.append(course)
    if diagnostics:
        return False, NO_FEASIBLE_SCHEDULE, [], diagnostics

    requiredCourses: list[dict[str, Any]] = []
    for courseId in dict.fromkeys(requiredIds):
        course: Any = courseDataManager.FindCourse(databaseData, courseId)
        if course is None:
            diagnostics.append(f"必修課程 {courseId} 不存在")
        elif courseId not in enrolledIds:
            requiredCourses.append(course)
    if diagnostics:
        return False, NO_FEASIBLE_SCHEDULE, [], diagnostics

    candidateCourses: list[dict[str, Any]] = []
    for courseId in dict.fromkeys(candidateIds):
        if courseId in requiredIds or courseId in enrolledIds:
            continue
        course: Any = courseDataManager.FindCourse(databaseData, courseId)
        if course is None:
            return False, INVALID_FIELD, [], [f"候選課程 {courseId} 不存在"]
        candidateCourses.append(course)

    fixedCourses = enrolledCourses + requiredCourses
    for course in requiredCourses:
        if courseDataManager.RemainingSeats(course) <= 0:
            diagnostics.append(f"必修課程 {course['course_id']} 已額滿")
    if any(TimeSlotsOverlap(course.get("time_slots", []), normalizedBlockedSlots) for course in fixedCourses):
        diagnostics.append("必修或已選課程落在禁止時段")
    if diagnostics:
        return False, NO_FEASIBLE_SCHEDULE, [], diagnostics

    rejectionReasons = list(diagnostics)
    availableCandidates: list[dict[str, Any]] = []
    for course in candidateCourses:
        if courseDataManager.RemainingSeats(course) <= 0:
            rejectionReasons.append(f"候選課程 {course['course_id']} 已額滿")
        else:
            availableCandidates.append(course)

    for index, first in enumerate(fixedCourses):
        for second in fixedCourses[index + 1:]:
            if TimeSlotsOverlap(first.get("time_slots", []), second.get("time_slots", [])):
                if first["course_id"] in enrolledIds:
                    diagnostics.append(f"課程 {second['course_id']} 與已選課程 {first['course_id']} 衝堂")
                elif second["course_id"] in enrolledIds:
                    diagnostics.append(f"課程 {first['course_id']} 與已選課程 {second['course_id']} 衝堂")
                else:
                    diagnostics.append(f"課程 {first['course_id']} 與 {second['course_id']} 衝堂")
    if diagnostics:
        return False, NO_FEASIBLE_SCHEDULE, [], diagnostics

    plans: list[dict[str, Any]] = []
    for mask in range(1 << len(availableCandidates)):
        selectedCourses = fixedCourses + [
            availableCandidates[index]
            for index in range(len(availableCandidates))
            if mask & (1 << index)
        ]
        totalCredits = sum(course["credits"] for course in selectedCourses)
        if totalCredits < minCredits:
            rejectionReasons.append(
                f"組合僅有 {totalCredits} 學分，低於最低需求 {minCredits} 學分"
            )
            continue
        if totalCredits > maxCredits:
            rejectionReasons.append(
                f"組合有 {totalCredits} 學分，超過最高限制 {maxCredits} 學分"
            )
            continue
        if any(
            TimeSlotsOverlap(course.get("time_slots", []), normalizedBlockedSlots)
            for course in selectedCourses
        ):
            rejectionReasons.append("課程組合包含禁止時段")
            continue

        conflict = None
        for index, first in enumerate(selectedCourses):
            for second in selectedCourses[index + 1:]:
                if TimeSlotsOverlap(first.get("time_slots", []), second.get("time_slots", [])):
                    if first["course_id"] in enrolledIds:
                        conflict = f"課程 {second['course_id']} 與已選課程 {first['course_id']} 衝堂"
                    elif second["course_id"] in enrolledIds:
                        conflict = f"課程 {first['course_id']} 與已選課程 {second['course_id']} 衝堂"
                    else:
                        conflict = f"課程 {first['course_id']} 與 {second['course_id']} 衝堂"
                    break
            if conflict:
                break
        if conflict:
            rejectionReasons.append(conflict)
            continue

        courseIds = sorted(course["course_id"] for course in selectedCourses)
        scoreDetails = _ScoreSchedule(selectedCourses, weights)
        plans.append({
            "courses": courseIds,
            "total_credits": totalCredits,
            "score": sum(item["weighted_score"] for item in scoreDetails.values()),
            "score_details": scoreDetails,
        })

    if not plans:
        if not rejectionReasons:
            rejectionReasons.append("沒有任何課表組合符合指定條件")
        return False, NO_FEASIBLE_SCHEDULE, [], list(dict.fromkeys(rejectionReasons))

    plans.sort(key=lambda plan: (-plan["score"], plan["courses"]))
    return True, OK, plans, []


def _ScoreSchedule(
    courses: list[dict[str, Any]],
    weights: dict[str, int | float],
) -> dict[str, dict[str, int | float]]:
    occupied = {
        (slot["day"], PERIOD_INDEX[slot["period"].lower()])
        for course in courses
        for slot in course.get("time_slots", [])
    }
    periodsByDay: dict[int, list[int]] = {}
    for day, periodIndex in occupied:
        periodsByDay.setdefault(day, []).append(periodIndex)

    days = len(periodsByDay)
    gaps = sum(
        max(periods) - min(periods) + 1 - len(set(periods))
        for periods in periodsByDay.values()
    )
    earlyClasses = sum(1 for _, periodIndex in occupied if periodIndex == 1)
    totalSpan = sum(max(periods) - min(periods) + 1 for periods in periodsByDay.values())
    compactness = 100 if totalSpan == 0 else len(occupied) / totalSpan * 100
    metrics: dict[str, tuple[int | float, float]] = {
        "campus_days": (days, max(0, 100 - days * 10)),
        "gap_periods": (gaps, max(0, 100 - gaps * 20)),
        "early_classes": (earlyClasses, max(0, 100 - earlyClasses * 25)),
        "compactness": (totalSpan, compactness),
    }
    maxWeight = max(weights.values())
    normalizedWeights = {key: weight / maxWeight for key, weight in weights.items()}
    totalWeight = sum(normalizedWeights.values())
    return {
        key: {
            "value": value,
            "score": round(score, 2),
            "weight": weights[key],
            "weighted_score": round(score * normalizedWeights[key] / totalWeight, 2),
        }
        for key, (value, score) in metrics.items()
    }


def _NormalizeCourseIds(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    courseIds: list[str] = []
    for courseId in cast(list[Any], value):
        if not isinstance(courseId, str) or not courseId.strip():
            return None
        courseIds.append(courseId)
    return courseIds


def _NormalizeBlockedSlots(value: object) -> list[dict[str, Any]] | None:
    if not isinstance(value, list):
        return None
    slots: list[dict[str, Any]] = []
    for slot in cast(list[Any], value):
        if not isinstance(slot, dict):
            return None
        slotData = cast(dict[str, Any], slot)
        day: object = slotData.get("day")
        period: object = slotData.get("period")
        if (
            not isinstance(day, int)
            or isinstance(day, bool)
            or day not in VALID_DAYS
            or not isinstance(period, str)
            or period.lower() not in VALID_PERIODS
        ):
            return None
        slots.append({"day": day, "period": period.lower()})
    return slots


def _NormalizeWeights(value: object) -> dict[str, int | float] | None:
    if not isinstance(value, dict):
        return None
    rawWeights = cast(dict[str, Any], value)
    knownKeys = [key for key in PREFERENCE_KEYS if key in rawWeights]
    if len(knownKeys) != len(rawWeights):
        return None
    defaultWeight = 1 if not knownKeys else 0
    weights: dict[str, int | float] = {}
    for key in PREFERENCE_KEYS:
        weight: object = rawWeights.get(key, defaultWeight)
        if (
            isinstance(weight, bool)
            or not isinstance(weight, (int, float))
            or (isinstance(weight, float) and not isfinite(weight))
            or weight < 0
        ):
            return None
        weights[key] = weight
    return weights

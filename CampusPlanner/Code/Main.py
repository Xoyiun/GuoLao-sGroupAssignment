"""命令列介面與操作日誌模組。

本模組職責範圍：
1. 輸入 (Input)：詢問使用者操作、接收文字輸入並轉換為副程式所需的基本資料型別。
2. 呼叫副程式：呼叫各功能模組（F1–F10）的公開介面，不介入業務規則與驗證。
3. 輸出與 Log (Output & Logging)：接收副程式回傳的狀態與錯誤碼 (代碼非字串句)，
   將錯誤代碼轉譯為易讀日誌訊息並呈現於介面。
4. 保持介面功能：僅維護選單與互動流程，不直接操作內部資料結構 (如 self.data)。

執行方式：在專案根目錄執行 python CampusPlanner/Code/main.py（在任何資料夾執行都可以）。
"""

import os
import json
import shutil
import sys

from TimeSlotUtils import GetDateLabel, GetWeekday
from Constants import (
    ACTION,
    ALREADY_ENROLLED,
    COURSE_FULL,
    CREDIT_LIMIT_EXCEEDED,
    ROOM_CONFLICT,
    CAPACITY_EXCEEDS_ROOM,
    CLASSROOM_IN_USE,
    CLASSROOM_NOT_FOUND,
    CONFLICTING_CRITERIA,
    COURSE_DATA_DIRECTORY,
    COURSE_HAS_STUDENTS,
    COURSE_NOT_FOUND,
    DAY_NAMES,
    DEFAULT_MAX_CREDITS,
    DUPLICATE_ID,
    DUPLICATE_SLOT,
    ERROR_REASONS,
    ID_LABEL,
    INVALID_CAPACITY,
    INVALID_CREDITS,
    INVALID_DAY,
    INVALID_FIELD,
    INVALID_FIELD_REASONS,
    INVALID_PERIOD,
    INVALID_STUDENT_COURSES,
    INVALID_TIME_SLOTS,
    KIND,
    NO_FEASIBLE_SCHEDULE,
    NOT_FOUND,
    OK,
    SAVE_FAILED,
    STUDENT_DATA_DIRECTORY,
    VALID_DAYS,
    VALID_PERIODS,
)
import CourseDataManager as courseDataManager
import CourseFilter as courseFilter
import ScheduleOptimizer as scheduleOptimizer
import SearchCompare as searchCompare
import Timetable as timetableModule

# 用 __file__ 算路徑，從哪個資料夾執行都找得到 UserData
HERE = os.path.dirname(os.path.abspath(__file__))
# 課程、學生的 ID 分檔與固定資料都放在 CampusPlanner/UserData
DATADIR = os.path.join(os.path.dirname(HERE), "UserData")


# ======================================================================
# 一、輸入處理 (Input Parsers & Helpers)
# ======================================================================
def ParseInt(text):
    """'3' → 3。轉不成整數就原樣回傳字串，讓副程式回報對應的錯誤碼。"""
    text = text.strip()
    try:
        return int(text)
    except ValueError:
        return text


def ParseBool(text):
    """必修 → True、選修 → False；看不懂回傳 None（副程式會回報 INVALID_FIELD）。"""
    text = text.strip().lower()
    if text in ("必", "必修", "y", "yes", "1", "true"):
        return True
    if text in ("選", "選修", "n", "no", "0", "false"):
        return False
    return None


def ParseTimeSlots(text):
    """
    格式不對（少了「-」、有空的項目）就原樣回傳字串，副程式會回報 INVALID_TIME_SLOTS。
    星期、節次的範圍也交給副程式檢查（例如 8-1 會得到 INVALID_DAY）。
    """
    pieces = [piece.strip() for piece in text.split(",")]
    if not text.strip() or any(piece.count("-") != 1 for piece in pieces):
        return text
    slots = []
    for piece in pieces:
        day, period = (part.strip() for part in piece.split("-"))
        if not day or not period:
            return text
        slots.append({"day": ParseInt(day), "period": period.lower()})
    return slots


def ParseList(text):
    """'projector, mic' → ['projector', 'mic']；空白輸入 → []。"""
    return [item.strip() for item in text.split(",") if item.strip()]


def ParseWeights(text):
    """'early_periods=0, campus_days=3' → {'early_periods': 0.0, 'campus_days': 3.0}；空白輸入 → {}。

    數值轉不成數字就原樣保留字串，讓 F7 的 ValidateWeights 回報 INVALID_FIELD。
    """
    weights = {}
    for item in ParseList(text):
        name, _, value = item.partition("=")
        try:
            weights[name.strip()] = float(value)
        except ValueError:
            weights[name.strip()] = value
    return weights


def AskText(ask, prompt):
    """提示使用者並讀取輸入字串（去除前後空白）。"""
    return ask(prompt).strip()


def AskIdentifier(ask, prompt):
    """代號一律轉大寫，輸入 cs101 也能找到 CS101。"""
    return AskText(ask, prompt).upper()


def Confirm(ask, prompt):
    """詢問確認（y/n）。"""
    return AskText(ask, f"{prompt}（y/n）：").lower() in ("y", "yes")


def AskChanges(ask, fields):
    """依序詢問每個欄位，直接按 Enter 代表不修改。fields = [(欄位, 提示, 轉換函式), ...]"""
    changes = {}
    for field, prompt, parser in fields:
        text = AskText(ask, prompt)
        if text:
            changes[field] = parser(text)
    return changes


SLOTPROMPT = "上課時段（星期-節次，用逗號分隔，例如 2-3,2-4,4-a）"


def CourseFieldPrompts(suffix=""):
    """新增和修改課程共用的欄位與提示。suffix 用來在修改時加上「（Enter 不修改）」。"""
    return [
        ("title", f"課程名稱{suffix}：", str.strip),
        ("credits", f"學分{suffix}：", ParseInt),
        ("required", f"必修或選修（必/選）{suffix}：", ParseBool),
        ("teacher", f"授課教師{suffix}：", str.strip),
        ("classroom_id", f"教室代號（例如 TR-310）{suffix}：", lambda userInput: userInput.strip().upper()),
        ("capacity", f"人數上限{suffix}：", ParseInt),
        ("time_slots", f"{SLOTPROMPT}{suffix}：", ParseTimeSlots),
    ]


# ======================================================================
# 二、輸出與 Log 格式化 (Output & Log Formatters)
# ======================================================================
def ErrorReason(code, kind, objId, detail=""):
    """把副程式回傳的錯誤碼轉成中文日誌說明（不含句號）。detail 為補充資訊。"""
    if code == DUPLICATE_ID:
        return f"{ID_LABEL[kind]} {objId} 已重複存在"
    if code == NOT_FOUND:
        return f"找不到{KIND[kind]} {objId}"
    if code == COURSE_HAS_STUDENTS:
        return f"課程 {objId} 目前已有 {detail} 名學生選修，請先辦理退選"
    if code == CLASSROOM_IN_USE:
        return f"教室 {objId} 仍有課程或活動使用中"
    if code == INVALID_FIELD:
        return INVALID_FIELD_REASONS[kind]
    if code == INVALID_CREDITS:
        return "學分上限必須為正整數" if kind == "student" else "學分必須為正整數"
    if code == INVALID_CAPACITY:
        if kind == "classroom":
            return "教室容量必須是大於或等於 1 的整數"
        return "人數上限必須是大於或等於 1 的整數，且不得低於目前選課人數"
    if code == CAPACITY_EXCEEDS_ROOM:
        return "人數上限不得超過教室容量" + (f"（{detail}）" if detail else "")
    return ERROR_REASONS.get(code, f"未知的錯誤（{code}）")


def ResultMessage(ok, code, action, kind, objId, name="", detail=""):
    """依規格書格式組出執行結果 log，例如：
    [成功] 課程 [CS101] 計算機程式設計 新增成功。
    [錯誤] 新增失敗：課程代號 CS101 已重複存在。
    """
    activity = ACTION[action]
    if ok:
        label = f"{KIND[kind]} [{objId}]" + (f" {name}" if name else "")
        return f"[成功] {label} {activity}成功。"
    return f"[錯誤] {activity}失敗：{ErrorReason(code, kind, objId, detail)}。"


def FormatTimeSlots(slots):
    """[{'day': 2, 'period': '3'}, {'day': 2, 'period': '4'}] → '星期二 3,4 節'"""
    byDay = {}
    for slot in slots:
        day = slot["day"]
        dateLabel = GetDateLabel(day)
        key = (dateLabel or "", GetWeekday(day))
        byDay.setdefault(key, []).append(slot["period"])
    parts = []
    for (dateLabel, day), periods in sorted(byDay.items()):
        periods.sort(key=VALID_PERIODS.index)
        dayLabel = f"{dateLabel}（星期{DAY_NAMES[day]}）" if dateLabel else f"星期{DAY_NAMES[day]}"
        parts.append(f"{dayLabel} {','.join(periods)} 節")
    return "；".join(parts)


def FormatCourse(course):
    """CS101 計算機概論 | 3 學分 | 必修 | 王大明 | A101 | 人數 45/50（剩 5）| 星期一 A,B 節"""
    if course.get("course_type") == "event":
        required = "活動"
    else:
        required = "必修" if course["required"] else "選修"
    enrolled = course.get("enrolled_count", 0)
    return (
        f"{course['course_id']} {course['title']} | {course['credits']} 學分 | {required} | "
        f"{course['teacher']} | {course['classroom_id']} | "
        f"人數 {enrolled}/{course['capacity']}（剩 {courseDataManager.RemainingSeats(course)}）| "
        f"{FormatTimeSlots(course['time_slots'])}"
    )


def FormatStudent(student):
    """A1234567 王大明 | 資工系 | 學分上限 25 | 已選 CS101、CS102"""
    courses = "、".join(student["enrolled_courses"]) or "（尚未選課）"
    grade = f" {student['grade']} 年級" if "grade" in student else ""
    return (
        f"{student['student_id']} {student['name']} | {student['department']}{grade} | "
        f"學分上限 {student['max_credits']} | 已選 {courses}"
    )


def FormatClassroom(room):
    """A101 | 綜合教學大樓 | 容量 50 | 設備 投影機、麥克風"""
    equipment = "、".join(room.get("equipment", [])) or "無"
    building = room.get("building_name") or room.get("building_id") or "未填"
    return f"{room['classroom_id']} | {building} | 容量 {room['capacity']} | 設備 {equipment}"


def ShowResults(show, title, items, formatter):
    """印出查詢結果；沒有資料時印提示 log。"""
    if not items:
        show(f"[查詢] 沒有符合條件的{title}。")
        return
    show(f"[查詢] 共 {len(items)} 筆{title}：")
    for item in items:
        show("  " + formatter(item))


def CapacityDetail(manager, classroomId):
    """CAPACITY_EXCEEDS_ROOM 時查詢教室容量（透過 manager 介面或相容 dict）。"""
    if hasattr(manager, "get_classroom_capacity"):
        classroomCapacity = manager.GetClassroomCapacity(classroomId)
    elif hasattr(manager, "data"):
        room = courseDataManager.FindClassroom(manager.data, classroomId)
        classroomCapacity = room["capacity"] if room else None
    elif isinstance(manager, dict):
        room = courseDataManager.FindClassroom(manager, classroomId)
        classroomCapacity = room["capacity"] if room else None
    else:
        classroomCapacity = None
    return (
        f"教室 {classroomId} 容量 {classroomCapacity}"
        if classroomCapacity is not None else ""
    )


def StudentsInCourse(manager, course):
    """刪除失敗時查詢選課人數（透過 manager 介面或相容 dict）。"""
    if hasattr(manager, "get_course_student_count"):
        return manager.GetCourseStudentCount(course["course_id"])
    if hasattr(manager, "data"):
        return max(course.get("enrolled_count", 0), courseDataManager.CountEnrolled(manager.data, course["course_id"]))
    if isinstance(manager, dict):
        return max(course.get("enrolled_count", 0), courseDataManager.CountEnrolled(manager, course["course_id"]))
    return course.get("enrolled_count", 0)


# ======================================================================
# 三、介面操作流程 (Interface Flows)
# ======================================================================
# 課程流程
def AddCourseFlow(manager, ask, show):
    course = {"course_id": AskIdentifier(ask, "課程代號（例如 CS101）：")}
    for field, prompt, parser in CourseFieldPrompts():
        course[field] = parser(AskText(ask, prompt))
    ok, code = manager.AddCourse(course)
    detail = CapacityDetail(manager, course["classroom_id"]) if code == CAPACITY_EXCEEDS_ROOM else ""
    show(ResultMessage(ok, code, "add", "course",
         course["course_id"], course["title"], detail))


def UpdateCourseFlow(manager, ask, show):
    courseId = AskIdentifier(ask, "要修改的課程代號：")
    course = manager.FindCourse(courseId)
    if course is None:
        show(ResultMessage(False, NOT_FOUND, "update", "course", courseId))
        return
    show("目前資料：" + FormatCourse(course))
    changes = AskChanges(ask, CourseFieldPrompts("（Enter 不修改）"))
    if not changes:
        show("[提示] 沒有任何修改。")
        return
    ok, code = manager.UpdateCourse(courseId, changes)
    classroomId = changes.get("classroom_id", course["classroom_id"])
    detail = CapacityDetail(manager, classroomId) if code == CAPACITY_EXCEEDS_ROOM else ""
    show(ResultMessage(ok, code, "update", "course",
         courseId, course["title"], detail))


def DeleteCourseFlow(manager, ask, show):
    courseId = AskIdentifier(ask, "要刪除的課程代號：")
    course = manager.FindCourse(courseId)
    if course is None:
        show(ResultMessage(False, NOT_FOUND, "delete", "course", courseId))
        return
    show("將刪除：" + FormatCourse(course))
    if not Confirm(ask, "確定要刪除嗎"):
        show("[提示] 已取消刪除。")
        return
    title = course["title"]
    count = StudentsInCourse(manager, course)
    ok, code = manager.DeleteCourse(courseId)
    show(ResultMessage(ok, code, "delete", "course", courseId, title, (str)(count)))


def QueryCoursesFlow(manager, ask, show):
    show("輸入查詢條件，直接按 Enter 代表不限（多個條件會同時成立）。")
    conditions = {}

    courseId = AskIdentifier(ask, "課程代號：")
    if courseId:
        conditions["courseId"] = courseId

    teacher = AskText(ask, "授課教師：")
    if teacher:
        conditions["teacher"] = teacher

    dayText = AskText(ask, "星期（1–7）：")
    if dayText:
        day = ParseInt(dayText)
        if day not in VALID_DAYS:
            show(f"[錯誤] 查詢失敗：{ERROR_REASONS[INVALID_DAY]}。")
            return
        conditions["day"] = day

    requiredText = AskText(ask, "必修或選修（必/選）：")
    if requiredText:
        required = ParseBool(requiredText)
        if required is None:
            show("[錯誤] 查詢失敗：必選修請輸入「必」或「選」。")
            return
        conditions["required"] = required

    if AskText(ask, "只看還有剩餘名額的課程？（y/Enter 不限）：").lower() in ("y", "yes"):
        conditions["hasSeats"] = True

    ShowResults(show, "課程", manager.QueryCourses(**conditions), FormatCourse)


# 學生流程
def AddStudentFlow(manager, ask, show):
    student = {
        "student_id": AskIdentifier(ask, "學號（例如 S11200001）："),
        "name": AskText(ask, "姓名："),
        "department": AskText(ask, "系所（例如 資工系）："),
        "grade": ParseInt(AskText(ask, "年級（例如 1）：")),
    }
    maxText = AskText(ask, f"學分上限（Enter 預設 {DEFAULT_MAX_CREDITS}）：")
    student["max_credits"] = ParseInt(maxText) if maxText else DEFAULT_MAX_CREDITS
    student["enrolled_courses"] = []
    ok, code = manager.AddStudent(student)
    show(ResultMessage(ok, code, "add", "student",
         student["student_id"], student["name"]))


def UpdateStudentFlow(manager, ask, show):
    studentId = AskIdentifier(ask, "要修改的學號：")
    student = manager.FindStudent(studentId)
    if student is None:
        show(ResultMessage(False, NOT_FOUND, "update", "student", studentId))
        return
    show("目前資料：" + FormatStudent(student))
    changes = AskChanges(ask, [
        ("name", "姓名（Enter 不修改）：", str.strip),
        ("department", "系所（Enter 不修改）：", str.strip),
        ("grade", "年級（Enter 不修改）：", ParseInt),
        ("max_credits", "學分上限（Enter 不修改）：", ParseInt),
    ])
    if not changes:
        show("[提示] 沒有任何修改。")
        return
    ok, code = manager.UpdateStudent(studentId, changes)
    show(ResultMessage(ok, code, "update",
         "student", studentId, student["name"]))


def DeleteStudentFlow(manager, ask, show):
    studentId = AskIdentifier(ask, "要刪除的學號：")
    student = manager.FindStudent(studentId)
    if student is None:
        show(ResultMessage(False, NOT_FOUND, "delete", "student", studentId))
        return
    show("將刪除：" + FormatStudent(student))
    if not Confirm(ask, "確定要刪除嗎（已選課程的人數會各減 1）"):
        show("[提示] 已取消刪除。")
        return
    name = student["name"]
    ok, code = manager.DeleteStudent(studentId)
    show(ResultMessage(ok, code, "delete", "student", studentId, name))


def QueryStudentsFlow(manager, ask, show):
    show("輸入查詢條件，直接按 Enter 代表不限（多個條件會同時成立）。")
    conditions = {}
    studentId = AskIdentifier(ask, "學號：")
    if studentId:
        conditions["studentId"] = studentId
    department = AskText(ask, "系級：")
    if department:
        conditions["department"] = department
    courseId = AskIdentifier(ask, "有選修的課程代號：")
    if courseId:
        conditions["courseId"] = courseId
    ShowResults(show, "學生", manager.QueryStudents(**conditions), FormatStudent)


# 教室流程
def AddClassroomFlow(manager, ask, show):
    room = {
        "classroom_id": AskIdentifier(ask, "教室代號（例如 TR-310）："),
        "building_id": AskIdentifier(ask, "大樓代號（可留空）："),
        "building_name": AskText(ask, "大樓名稱（可留空）："),
        "capacity": ParseInt(AskText(ask, "教室容量：")),
        "equipment": ParseList(AskText(ask, "設備（用逗號分隔，可留空）：")),
    }
    ok, code = manager.AddClassroom(room)
    show(ResultMessage(ok, code, "add", "classroom", room["classroom_id"]))


def DeleteClassroomFlow(manager, ask, show):
    classroomId = AskIdentifier(ask, "要刪除的教室代號：")
    room = manager.FindClassroom(classroomId)
    if room is None:
        show(ResultMessage(False, NOT_FOUND, "delete", "classroom", classroomId))
        return
    show("將刪除：" + FormatClassroom(room))
    if not Confirm(ask, "確定要刪除嗎"):
        show("[提示] 已取消刪除。")
        return
    ok, code = manager.DeleteClassroom(classroomId)
    show(ResultMessage(ok, code, "delete", "classroom", classroomId))


def ListClassroomsFlow(manager, ask, show):
    ShowResults(show, "教室", manager.GetClassrooms(), FormatClassroom)



def ViewTimetableFlow(manager, ask, show):
    student_id = AskIdentifier(ask, "請輸入學號：")
    db = {
        "courses": manager.QueryCourses(),
        "students": manager.QueryStudents(),
    }

    timetable = timetableModule.build_timetable(db, student_id)
    if timetable is None:
        show(f"[錯誤] 找不到學生：{student_id}")
        return

    summary = timetableModule.summarize_timetable(timetable, db, student_id)
    show(f"\n學生 {student_id} 的每週課表：")
    show("星期 | " + " | ".join(timetableModule.PERIODS))

    for day_index, row in enumerate(timetable):
        cells = [cell if cell is not None else "--" for cell in row]
        daily_count = summary["daily_period_counts"][day_index]
        show(f"星期{day_index + 1} | " + " | ".join(cells) + f" | 上課 {daily_count} 節")

    show(f"總學分：{summary['total_credits']}")
    show(f"佔用節數：{sum(summary['daily_period_counts'])}")
    show(f"空堂數（上課日中兩堂課之間的空節）：{summary['gap_period_count']}")
    show(f"整週空白節數：{summary['free_period_count']}")

    # 圖例：分別標示課程與活動的時段占用情況
    shown = []
    for row in timetable:
        for cell in row:
            if cell is not None and cell not in shown:
                shown.append(cell)
    for code in shown:
        course = manager.FindCourse(code)
        kind = "活動" if course and course.get("course_type") == "event" else "課程"
        title = course["title"] if course else ""
        show(f"  {code}：{title}（{kind}）")

def QueryTimetableFlow(manager, ask, show):
    student_id = AskIdentifier(ask, "請輸入學號：")
    db = {"courses": manager.QueryCourses(), "students": manager.QueryStudents()}
    timetable = timetableModule.build_timetable(db, student_id)
    if timetable is None:
        show(f"[錯誤] 找不到學生：{student_id}")
        return

    day_text = AskText(ask, "星期（1-7，留空不限）：")
    day = ParseInt(day_text) if day_text else None
    period = AskText(ask, "節次（留空不限）：") or None
    course_id = AskText(ask, "課程／活動代碼（留空不限）：") or None

    if day is not None and not isinstance(day, int):
        show("[錯誤] 星期必須輸入 1 到 7。")
        return
    try:
        results = timetableModule.query_timetable(timetable, day, period, course_id)
    except ValueError as error:
        show(f"[錯誤] {error}")
        return

    if not results:
        show("符合條件的課表時段是空的。")
        return
    for result_day, result_period, result_id in results:
        show(f"星期{result_day} 第{result_period}節：{result_id}")


def FindFreeSlotsFlow(manager, ask, show):
    student_id = AskIdentifier(ask, "請輸入學號：")
    db = {"courses": manager.QueryCourses(), "students": manager.QueryStudents()}
    timetable = timetableModule.build_timetable(db, student_id)
    if timetable is None:
        show(f"[錯誤] 找不到學生：{student_id}")
        return

    day = ParseInt(AskText(ask, "開始星期（1-7）："))
    start_period = AskText(ask, "開始節次（1-9、a-c）：").lower()
    end_day_text = AskText(ask, "結束星期（1-7，Enter 表示同一天）：")
    end_day = ParseInt(end_day_text) if end_day_text else day
    end_period = AskText(ask, "結束節次（1-9、a-c）：").lower()
    min_length = ParseInt(AskText(ask, "至少連續幾節："))

    if not all(isinstance(value, int) for value in (day, end_day, min_length)):
        show("[錯誤] 星期和連續節數都必須輸入整數。")
        return
    try:
        slots = timetableModule.find_free_slots_between(
            timetable, day, start_period, end_day, end_period, min_length
        )
    except ValueError as error:
        show(f"[錯誤] {error}")
        return

    if not slots:
        show("指定範圍內沒有符合長度的連續空堂。")
        return
    for slot_day, first_period, last_period in slots:
        show(f"星期{DAY_NAMES[slot_day]} 第{first_period}節到第{last_period}節為空堂。")

# F2 選課流程
def FormatSlotList(slots):
    """[{'day': 2, 'period': '3'}, {'day': 2, 'period': '4'}] → '星期二第 3、4 節'（日期時段會附上日期）。"""
    groups = {}
    for slot in slots:
        dateLabel = GetDateLabel(slot["day"]) or ""
        groups.setdefault((GetWeekday(slot["day"]), dateLabel), []).append(slot["period"])
    parts = []
    for (day, dateLabel), periods in sorted(groups.items()):
        periods.sort(key=VALID_PERIODS.index)
        dayLabel = f"{dateLabel}（星期{DAY_NAMES[day]}）" if dateLabel else f"星期{DAY_NAMES[day]}"
        parts.append(f"{dayLabel}第 {'、'.join(periods)} 節")
    return "；".join(parts)


def CourseLabel(manager, courseId):
    """'CS102' → 'CS102 資料結構'；找不到課程就只回傳代號。"""
    course = manager.FindCourse(courseId)
    return f"{courseId} {course['title']}" if course else courseId


def ConflictLines(manager, conflict):
    """把一筆衝突轉成兩行說明：(衝突摘要, 補充說明)。"""
    conflictType = conflict["type"]
    if conflictType == COURSE_FULL:
        course = manager.FindCourse(conflict["course_id"])
        return "課程已額滿", f"人數上限：{course['capacity']}，目前人數：{course.get('enrolled_count', 0)}"
    if conflictType == CREDIT_LIMIT_EXCEEDED:
        afterCredits = conflict["current_credits"] + conflict["course_credits"]
        return "學分超過上限", f"加選後 {afterCredits} 學分，超過上限 {conflict['max_credits']} 學分"
    summary = FormatSlotList(conflict["slots"])
    if conflictType == ROOM_CONFLICT:
        return summary, f"教室 {conflict['classroom_id']} 已排定：{CourseLabel(manager, conflict['conflict_with_course'])}"
    if "conflict_with_activity" in conflict:
        return summary, f"已參加活動：{CourseLabel(manager, conflict['conflict_with_activity'])}"
    return summary, f"已選課程：{CourseLabel(manager, conflict['conflict_with_course'])}"


def EnrollCourseFlow(manager, ask, show):
    """加選課程或報名活動；失敗時一次列出所有衝突（格式依作業規範 F2 的輸出範例）。"""
    studentId = AskIdentifier(ask, "學號：")
    student = manager.FindStudent(studentId)
    if student is None:
        show(f"[錯誤] 加選失敗：找不到學生 {studentId}。")
        return
    courseId = AskIdentifier(ask, "欲加選的課程或活動代號：")
    course = manager.FindCourse(courseId)
    if course is None:
        show(f"[錯誤] 加選失敗：找不到課程 {courseId}。")
        return

    currentCredits = manager.CountCredits(studentId)
    ok, code, conflicts = manager.EnrollCourse(studentId, courseId)
    show(f"學生：{studentId} {student['name']}")
    show(f"欲加選：{courseId} {course['title']}")
    if ok:
        show("選課結果：成功")
    elif code == ALREADY_ENROLLED or code == SAVE_FAILED:
        show(f"選課結果：失敗（{ERROR_REASONS[code]}）")
    else:
        show("選課結果：失敗")
        for number, conflict in enumerate(conflicts, start=1):
            summary, detail = ConflictLines(manager, conflict)
            show(f"衝突 {number}：{summary}")
            show(detail)
    show(f"目前學分：{currentCredits}")
    show(f"加選後學分：{currentCredits + course['credits']}")
    show(f"學分上限：{student['max_credits']}")


def DropCourseFlow(manager, ask, show):
    """退選課程或取消報名活動，同步更新課程人數。"""
    studentId = AskIdentifier(ask, "學號：")
    courseId = AskIdentifier(ask, "欲退選的課程或活動代號：")
    ok, code = manager.DropCourse(studentId, courseId)
    if ok:
        show(f"[成功] 學生 {studentId} 已退選 {CourseLabel(manager, courseId)}。")
    elif code == NOT_FOUND:
        target = "學生" if manager.FindStudent(studentId) is None else "課程"
        show(f"[錯誤] 退選失敗：找不到{target} {studentId if target == '學生' else courseId}。")
    else:
        show(f"[錯誤] 退選失敗：{ERROR_REASONS.get(code, code)}。")


# F5 課程篩選流程
EXCLUSION_LABELS = {"blocked": "落在不可上課時段", "not_preferred_day": "不在偏好星期", "full": "已額滿"}


def FeasibilityProblemText(manager, problem):
    """把一筆不可行原因轉成中文說明。"""
    problemType = problem["type"]
    if problemType == NOT_FOUND:
        return f"找不到課程 {problem['course_id']}"
    if problemType == COURSE_FULL:
        return f"必修課程 {CourseLabel(manager, problem['course_id'])} 已額滿"
    if problemType == CONFLICTING_CRITERIA:
        reason = problem["reason"]
        if reason == "credit_range":
            return f"最低學分 {problem['min_credits']} 大於最高學分 {problem['max_credits']}"
        if reason == "required_blocked":
            return f"必修課程 {CourseLabel(manager, problem['course_id'])} 落在不可上課時段"
        if reason == "required_overlap":
            first, second = (CourseLabel(manager, courseId) for courseId in problem["course_ids"])
            return f"必修課程 {first} 與 {second} 互相衝堂（{FormatSlotList(problem['slots'])}）"
        return f"必修合計 {problem['required_credits']} 學分，超過最高學分 {problem['max_credits']}"
    return f"最低需 {problem['min_credits']} 學分，目前最多只能選 {problem['reachable_credits']} 學分"


def FilterCoursesFlow(manager, ask, show):
    """輸入必修、希望課程、學分、時段與星期，列出候選課程並檢查可行性。"""
    studentId = AskIdentifier(ask, "學號：")
    student = manager.FindStudent(studentId)
    if student is None:
        show(f"[錯誤] 篩選失敗：找不到學生 {studentId}。")
        return

    def AskIds(prompt):
        return ParseList(AskText(ask, prompt).upper())

    criteria = {
        "required_ids": AskIds("必修課程代號（逗號分隔，Enter 表示沒有）："),
        "wished_ids": AskIds("希望修習的課程代號（逗號分隔，Enter 表示全部課程）："),
        "enrolled_ids": student["enrolled_courses"],
    }
    minText = AskText(ask, "最低學分（Enter 不限）：")
    criteria["min_credits"] = ParseInt(minText) if minText else None
    maxText = AskText(ask, f"最高學分（Enter 為學分上限 {student['max_credits']}）：")
    criteria["max_credits"] = ParseInt(maxText) if maxText else student["max_credits"]
    blockedText = AskText(ask, "不可上課時段（星期-節次，例如 1-1,1-2，Enter 表示沒有）：")
    criteria["blocked_slots"] = ParseTimeSlots(blockedText) if blockedText else []
    daysText = AskText(ask, "偏好星期（1-7，逗號分隔，Enter 不限）：")
    criteria["preferred_days"] = [ParseInt(day) for day in ParseList(daysText)]

    ok, code, report = courseFilter.CheckCourseFeasibility({"courses": manager.QueryCourses()}, criteria)
    if code == INVALID_FIELD:
        show("[錯誤] 篩選失敗：學分須為 0 以上的整數，時段格式如 1-1,1-2，星期須為 1 到 7。")
        return
    show(f"學生：{studentId} {student['name']}")
    show(f"檢查結果：{'可行' if ok else '不可行'}")
    for number, problem in enumerate(report["problems"], start=1):
        show(f"原因 {number}：{FeasibilityProblemText(manager, problem)}")
    show(f"不衝堂時最多可選學分：{report['reachable_credits']}")
    ShowResults(show, "候選課程", report["candidates"], FormatCourse)
    if report["excluded"]:
        show("排除的課程：")
        for courseId, reasons in report["excluded"]:
            labels = "、".join(EXCLUSION_LABELS[reason] for reason in reasons)
            show(f"  {CourseLabel(manager, courseId)}：{labels}")


def FormatPlanMetrics(metrics):
    """{'campus_days': 2, ...} → '到校 2 天｜空堂 1 節｜早八 0 天｜半天區段 3｜偏好比例 100%'"""
    return (f"到校 {metrics['campus_days']} 天｜空堂 {metrics['gap_periods']} 節｜"
            f"早八 {metrics['early_periods']} 天｜半天區段 {metrics['half_day_blocks']}｜"
            f"偏好比例 {round(metrics['preferred_ratio'] * 100)}%")


def OptimizeScheduleFlow(manager, ask, show):
    """F7：輸入必修、候選、學分、禁止時段、偏好課程與權重，列出分數最高的前三個方案。"""
    studentId = AskIdentifier(ask, "學號：")
    student = manager.FindStudent(studentId)
    if student is None:
        show(f"[錯誤] 搜尋失敗：找不到學生 {studentId}。")
        return
    preferences = {
        "required_courses": ParseList(AskText(ask, "必修課程代號（逗號分隔，Enter 表示沒有）：").upper()),
        "candidate_courses": ParseList(AskText(ask, "候選選修課程代號（逗號分隔）：").upper()),
    }
    minText = AskText(ask, "最低學分（Enter 預設 9）：")
    preferences["min_credits"] = ParseInt(minText) if minText else 9
    maxText = AskText(ask, f"最高學分（Enter 為學分上限 {student['max_credits']}）：")
    preferences["max_credits"] = ParseInt(maxText) if maxText else student["max_credits"]
    blockedText = AskText(ask, "不可上課時段（星期-節次，例如 1-1,1-2，Enter 表示沒有）：")
    blocked = ParseTimeSlots(blockedText) if blockedText else []
    preferences["preferred_courses"] = ParseList(AskText(ask, "偏好課程代號（逗號分隔，Enter 表示沒有）：").upper())
    preferences["weights"] = ParseWeights(AskText(ask, "權重（例如 early_periods=0,campus_days=3，Enter 用預設）："))
    if isinstance(blocked, str):
        show("[錯誤] 搜尋失敗：不可上課時段格式如 1-1,1-2。")
        return
    preferences["blocked_slots"] = blocked

    database = {"courses": manager.QueryCourses(), "students": manager.QueryStudents()}
    ok, code, plans = scheduleOptimizer.SearchOptimalSchedules(database, studentId, preferences)
    if code == NO_FEASIBLE_SCHEDULE:
        show("[查詢] 找不到符合所有條件的課表。")
        return
    if not ok:
        show("[錯誤] 搜尋失敗：學分須為 0 以上的整數，課程代號須存在，權重須為 0 以上的數字。")
        return
    top = plans[:3]
    show(f"[查詢] 共 {len(plans)} 個可行方案，列出前 {len(top)} 名：")
    for rank, plan in enumerate(top, start=1):
        labels = "、".join(CourseLabel(manager, courseId) for courseId in plan["courses"])
        show(f"第 {rank} 名：分數 {plan['score']}｜{labels}（{plan['total_credits']} 學分）")
        show("  " + FormatPlanMetrics(plan["metrics"]))




def CompareSearchAlgorithmsFlow(manager, ask, show):
    """F8：輸入與 F7 相同的搜尋條件與時間上限，比較窮舉法與回溯法的節點數、耗時與一致性。"""
    studentId = AskIdentifier(ask, "學號：")
    student = manager.FindStudent(studentId)
    if student is None:
        show(f"[錯誤] 比較失敗：找不到學生 {studentId}。")
        return
    preferences = {
        "required_courses": ParseList(AskText(ask, "必修課程代號（逗號分隔，Enter 表示沒有）：").upper()),
        "candidate_courses": ParseList(AskText(ask, "候選選修課程代號（逗號分隔）：").upper()),
    }
    minText = AskText(ask, "最低學分（Enter 預設 9）：")
    preferences["min_credits"] = ParseInt(minText) if minText else 9
    maxText = AskText(ask, f"最高學分（Enter 為學分上限 {student['max_credits']}）：")
    preferences["max_credits"] = ParseInt(maxText) if maxText else student["max_credits"]
    blockedText = AskText(ask, "不可上課時段（星期-節次，例如 1-1,1-2，Enter 表示沒有）：")
    blocked = ParseTimeSlots(blockedText) if blockedText else []
    if isinstance(blocked, str):
        show("[錯誤] 比較失敗：不可上課時段格式如 1-1,1-2。")
        return
    preferences["blocked_slots"] = blocked

    limitText = AskText(ask, "單一演算法時間上限（秒，Enter 預設 10）：")
    if limitText:
        try:
            timeLimit = float(limitText)
            if timeLimit < 0:
                raise ValueError
        except ValueError:
            show("[錯誤] 比較失敗：時間上限須為 0 以上的數字。")
            return
    else:
        timeLimit = 10.0

    database = {"courses": manager.QueryCourses(), "students": manager.QueryStudents()}
    ok, code, report = searchCompare.CompareAlgorithms(database, studentId, preferences, timeLimit=timeLimit)
    if not ok:
        show("[錯誤] 比較失敗：學分須為 0 以上的整數，且所有必修課程代號須存在。")
        return

    stateLabel = {True: "完成", False: "未完成（逾時）"}
    consistentLabel = {True: "是（可行解集合完全相同）", False: "否", None: "無法判定（有演算法未完成）"}
    show(f"[查詢] 候選課程數：{report['candidate_count']}（單一演算法時間上限 {timeLimit:g} 秒）")
    for key, label in (("brute_force", "窮舉法"), ("backtracking", "回溯法")):
        item = report[key]
        show(
            f"  {label}：{stateLabel[item['completed']]}｜節點 {item['nodes']:,}｜"
            f"時間 {item['seconds']:.4f} 秒｜可行解 {item['solutions']:,}"
        )
    show(f"  結果一致性：{consistentLabel[report['consistent']]}")


# ======================================================================
# 四、選單與啟動 (Menu & Main Loop)
# ======================================================================
MENU = (
    ("1", "新增課程", AddCourseFlow),
    ("2", "修改課程", UpdateCourseFlow),
    ("3", "刪除課程", DeleteCourseFlow),
    ("4", "查詢課程", QueryCoursesFlow),
    ("5", "新增學生", AddStudentFlow),
    ("6", "修改學生", UpdateStudentFlow),
    ("7", "刪除學生", DeleteStudentFlow),
    ("8", "查詢學生", QueryStudentsFlow),
    ("9", "新增教室", AddClassroomFlow),
    ("10", "刪除教室", DeleteClassroomFlow),
    ("11", "列出教室", ListClassroomsFlow),
    ("12", "查看個人課表", ViewTimetableFlow),
    ("13", "依條件查詢個人課表", QueryTimetableFlow),
    ("14", "查詢連續空堂", FindFreeSlotsFlow),
    ("15", "加選課程／報名活動", EnrollCourseFlow),
    ("16", "退選課程／取消報名", DropCourseFlow),
    ("17", "篩選課程並檢查可行性", FilterCoursesFlow),
    ("18", "最佳課表搜尋", OptimizeScheduleFlow),
    ("19", "搜尋演算法比較（窮舉／回溯）", CompareSearchAlgorithmsFlow),
)


def MenuText():
    lines = ["", "===== 校園選課與課表規劃系統 ====="]
    lines += [f" {key:>2}. {label}" for key, label, _ in MENU]
    lines.append("  0. 離開")
    return "\n".join(lines)


def OpenManager(dataDir, show=print):
    """初始化並開啟資料管理器，讀寫都在 dataDir，顯示載入狀態日誌。"""
    manager = courseDataManager.CourseDataManager(dataDir, savePath=dataDir)
    show(f"[載入] 讀取資料：{dataDir}")
    return manager


IMPORT_ENTRIES = {
    "classroom": "Classroom.json",
    "campusgraph": "CampusGraph.json",
    "courses": COURSE_DATA_DIRECTORY,
    "students": STUDENT_DATA_DIRECTORY,
}


def ImportData(sourceDir, dataDir, selectedEntries=None, show=print):
    """匯入資料；未指定區塊時覆寫整個 UserData，指定時只覆寫該區塊。"""
    sourceDir = os.path.abspath(sourceDir)
    dataDir = os.path.abspath(dataDir)
    if not os.path.isdir(sourceDir):
        show(f"[錯誤] 匯入來源不存在或不是資料夾：{sourceDir}")
        return False
    os.makedirs(dataDir, exist_ok=True)

    entries = (
        tuple(IMPORT_ENTRIES.values())
        if selectedEntries is None
        else tuple(IMPORT_ENTRIES[name] for name in selectedEntries)
    )
    sourceEntries = [entry for entry in entries if os.path.exists(os.path.join(sourceDir, entry))]
    if len(sourceEntries) != len(entries):
        missing = [entry for entry in entries if entry not in sourceEntries]
        show(f"[錯誤] 匯入來源缺少資料：{', '.join(missing)}")
        return False
    if not sourceEntries:
        show(f"[錯誤] 匯入來源沒有可用的資料檔：{sourceDir}")
        return False

    for entry in sourceEntries:
        sourcePath = os.path.join(sourceDir, entry)
        if os.path.isfile(sourcePath) and entry.lower().endswith(".json"):
            try:
                with open(sourcePath, encoding="utf-8") as file:
                    json.load(file)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
                show(f"[錯誤] JSON 檔案無法讀取 {sourcePath}：{error}")
                return False
        elif os.path.isdir(sourcePath):
            for root, _, files in os.walk(sourcePath):
                for fileName in files:
                    if not fileName.lower().endswith(".json"):
                        continue
                    filePath = os.path.join(root, fileName)
                    try:
                        with open(filePath, encoding="utf-8") as file:
                            json.load(file)
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
                        show(f"[錯誤] JSON 檔案無法讀取 {filePath}：{error}")
                        return False

    try:
        if selectedEntries is None:
            for entry in os.listdir(dataDir):
                targetPath = os.path.join(dataDir, entry)
                if os.path.isdir(targetPath):
                    shutil.rmtree(targetPath)
                else:
                    os.remove(targetPath)
        for entry in sourceEntries:
            sourcePath = os.path.join(sourceDir, entry)
            targetPath = os.path.join(dataDir, entry)
            if os.path.exists(targetPath):
                if os.path.isdir(targetPath):
                    shutil.rmtree(targetPath)
                else:
                    os.remove(targetPath)
            if os.path.isdir(sourcePath):
                shutil.copytree(sourcePath, targetPath)
            else:
                shutil.copy2(sourcePath, targetPath)
    except OSError as error:
        show(f"[錯誤] 匯入資料失敗：{error}")
        return False

    show(f"[成功] 已將資料匯入：{dataDir}")
    return True


def HiddenImportCommand(arguments, show=print):
    """處理不顯示於互動選單的 CI 匯入指令。"""
    if not arguments or arguments[0].lower() != "import":
        return None
    options = list(arguments[1:])
    selectedEntries = None
    if "--only" in options:
        index = options.index("--only")
        if index + 1 >= len(options):
            show("用法：python Main.py import [--only classroom,campusgraph,courses,students] <來源> [目標]")
            return False
        selectedEntries = [name.strip().lower() for name in options[index + 1].split(",") if name.strip()]
        if not selectedEntries or any(name not in IMPORT_ENTRIES for name in selectedEntries):
            show("錯誤：--only 只能使用 classroom、campusgraph、courses、students")
            return False
        del options[index:index + 2]
    if len(options) not in (1, 2):
        show("用法：python Main.py import [--only classroom,campusgraph,courses,students] <來源> [目標]")
        return False
    sourceDir = options[0]
    dataDir = options[1] if len(options) == 2 else DATADIR
    return ImportData(sourceDir, dataDir, selectedEntries, show)


def Run(manager, ask=input, show=print):
    """主介面迴圈：負責使用者互動、呼叫流程並處理終止/日誌顯示。"""
    if manager.loadErrors:
        show(f"[警告] 載入時略過 {len(manager.loadErrors)} 筆有問題的資料：")
        for message in manager.loadErrors:
            show("  " + message)
    actions = {key: flow for key, _, flow in MENU}
    while True:
        show(MenuText())
        try:
            choice = AskText(ask, "請選擇功能：")
        except (EOFError, KeyboardInterrupt):
            show("\n再見！")
            return
        if choice == "0":
            show("再見！")
            return
        flow = actions.get(choice)
        if flow is None:
            show("[錯誤] 沒有這個選項，請輸入選單上的數字。")
            continue
        try:
            flow(manager, ask, show)
        except (EOFError, KeyboardInterrupt):
            show("\n已取消並離開。")
            return
        except Exception as error:
            show(f"[錯誤] 發生未預期的錯誤：{error}")


def Main(ask=input, show=print, dataDir=DATADIR, arguments=None):
    importResult = HiddenImportCommand(
        sys.argv[1:] if arguments is None else arguments,
        show,
    )
    if importResult is not None:
        return importResult
    manager = OpenManager(dataDir, show)
    Run(manager, ask, show)


if __name__ == "__main__":
    result = Main()
    raise SystemExit(1 if result is False else 0)

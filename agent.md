# Agent 開發指引

## 1. 專案定位

本專案是以 Python 撰寫的 CLI 校園課程選課與排程系統。必須遵循以下規格來源：

1. `規格書與分工表/需求規格書.md`
2. `規格書與分工表/UseCase.md`
3. `規格書與分工表/工作分解表v2.md`
4. `README.md`
5. `CampusPlanner/Code/Constants.py` 中已實作的資料欄位與錯誤代碼

規格如有衝突，以需求規格、Use Case 與實際測試為準；修改規則時應同步更新相關規格、介面與測試，不得只修其中一處。

## 2. 不可變更的專案規則

- 不使用全域可變狀態或全域資料實例；資料存取由類別或函式建立並傳入。
- 保持模組分層：CLI/輸入輸出、資料管理、儲存、衝堂、篩選、課表、活動、路徑及重排各有其職責。
- 資料一致性優先於方便修改；共用規則集中於 `Constants.py` 或對應資料管理層，不要跨模組重複實作。
- Python 程式碼命名規則：變數、參數、屬性及區域名稱使用小駝峰命名（例如 `courseId`、`remainingSeats`）；函式使用大駝峰命名（例如 `GetCourse`、`CheckTimeConflict`）。
- 類別名稱使用大駝峰命名；模組、常數及檔案依專案既有慣例維持原有名稱。
- Pylance 必須使用 `strict` 型別檢查模式。修改或新增程式碼時不得新增型別錯誤，不可用 `# type: ignore`、`as any` 或不必要的 `as unknown as ...` 繞過檢查。
- 公開函式及類別方法應提供明確的參數與回傳型別；跨模組傳遞的資料結構優先使用型別別名、`TypedDict`、資料類別或其他專案既有型別方式。
- 不確定型別時應先使用 Pylance/型別推斷與現有呼叫端驗證，不得猜測型別或放寬檔案的 strict 設定。
- 課程代號與學生代號全系統唯一；課程學分必須為正整數，容量至少為 1。
- 時段格式為 `星期-節次`，星期為 1–7，節次為 1–9 或 a/b/c，例如 `2-3,2-4,4-a`。
- 課程仍有學生選修時不得刪除；學生退選後才可刪除課程。
- 選課失敗時不得修改學生選課、課程人數或教室占用；成功時所有相關資料必須同步更新。
- 衝堂檢查、學分上限、課程額滿、教室衝突與活動衝突應可被同時檢查，不可只回報第一個錯誤。
- 使用既有錯誤代碼，例如 `DUPLICATE_ID`、`INVALID_TIME_SLOTS`、`TIME_CONFLICT`、`COURSE_FULL`、`NO_FEASIBLE_SCHEDULE`；若新增代碼，需同步加入 `Constants.py` 與 CLI 訊息對照。

## 3. 資料與持久化

- 動態課程資料存放於 `CampusPlanner/UserData/Courses/{course_id}.json`。
- 動態學生資料存放於 `CampusPlanner/UserData/Students/{student_id}.json`。
- 教室存放於 `CampusPlanner/UserData/Classroom.json`。
- 校園圖存放於 `CampusPlanner/UserData/CampusGraph.json`。
- 測試資料應使用 `TestDriver/TestInput/` 或測試內建立的隔離資料夾，不得直接污染預設 `UserData/`。
- 單一課程、學生或教室資料損毀時應略過該筆並產生 `{檔名}.corrupt.bak`，不得使其他有效資料載入失敗。
- 活動可依參考格式轉成內部課程資料：使用活動 ID 作為 `course_id`、學分為 0、教師預設為 `NPC`。
- 活動時間若使用 Unix 時間戳，應透過既有時間工具處理，不在業務模組重複轉換。
- 儲存層只負責讀寫與資料正規化，不加入業務規則；業務規則放在對應管理或檢查模組。

## 4. 模組與功能對應

- `CourseDataManager.py`：F1 課程、學生與教室 CRUD、選課與退選。
- `StorageManager.py`：F6 JSON/CSV 載入、儲存、正規化與容錯。
- `ConflictChecker.py`：F2 課程、教室、活動與學分衝突。
- `Timetable.py`：F3 二維課表、空閒時段與課表統計。
- `VenueManager.py`：F4 活動與教室設備、容量配置。
- `CourseFilter.py`：F5 多條件課程篩選。
- `ScheduleOptimizer.py`：F7 最佳課表搜尋與評分。
- `SearchCompare.py`：F8窮舉與回溯演算法效能比較。
- `CampusPath.py`：F9 校園圖、BFS/Dijkstra 最短路徑。
- `ScheduleReplanner.py`：F10 取消、調課、衝堂與地點異動的最小重排。
- `Main.py`：CLI、參數解析、選單與錯誤訊息呈現；不得實作跨模組業務規則。
- `Constants.py`：共用常數、欄位定義、檔名與錯誤代碼。
- `TimeSlotUtils.py`：星期、日期、時間戳與時段工具。

修改模組前應先閱讀公開介面、呼叫端與既有測試；若需重構，先確保測試可界定現有行為。

## 5. 團隊分工

- 成員 A 索云（組長）：專案經理、系統整合、WBS/Git、F0 架構、全系統 CLI 與最終 Code Review。
- 成員 B 阿福：需求、Use Case、F1 課程與學生 CRUD、F6 資料持久化與容錯載入。
- 成員 C Steve（副組長）：F2 衝堂檢查、F5 課程篩選、F7 最佳課表搜尋。
- 成員 E 晴：F9 校園路徑、F10 動態重排。
- 成員 F minnn：F8 演算法效能比較、自動化測試、TDD、F11 AI 品質改善報告。
- 成員 D 已退選；不得將成員 D 的職責視為仍有成員負責，除非工作分解表與任務來源明確更新。

任務涉及多人負責的模組時，先確認每個呼叫介面與資料契約，再由整合負責人統一 CLI 與系統層整合。

## 6. 開發流程

1. 修改前先讀規格、相關模組、測試與目前工作區變更。
2. 先確認可重現問題或失敗案例。
3. 優先以 TDD 新增或修正聚焦測試，再做最小實作。
4. 測試應覆蓋正常、邊界、錯誤、持久化及 CLI 行為；避免只測常數或實作細節。
5. 修改共用介面時同步檢查所有呼叫端與現有測試。
6. 不得覆蓋或刪除使用者未提交的變更，不解決無關既有問題。
7. 完成後執行最小測試，再視變更範圍執行完整測試。
8. 完成程式修改後至少執行 Pylance 型別與語法檢查，確認沒有新增 `error` 級別診斷。

## 7. 測試與執行

- 專案使用 Python 3.14 與 pytest；套件由 `uv` 管理。
- 根目錄完整測試：
  - `python TestDriver.py`
- 傳入 pytest 參數：
  - `python TestDriver.py -m f2 -v`
- 直接執行目前可用的完整 pytest：`uv run pytest`。
- 常用測試 marker 包含 `normal`、`boundary`、`error`、`extra`、`persistence`、`acceptance`、`cli`、`f2`、`f3`、`f4`、`f5`、`f7`、`f8`、`f9`、`f10`。
- 新增測試時若屬新的功能領域，應在 `TestDriver/conftest.py` 註冊 marker。
- 報告測試結果時提供指令、通過數、失敗數及失敗原因；不可只寫「測試已通過」。
- Pylance 設定應維持 `typeCheckingMode: strict`；回報型別檢查時應區分既有診斷與本次新增診斷。

## 8. Git 與安全

- 開發前先確認 `git status`，保護未提交及其他使用者的變更。
- 不提交 `.venv/`、秘密、個人憑證或測試產生的暫存資料。
- 不使用破壞性回復指令覆蓋工作區；需要回復已修改檔案時先確認內容與使用者意圖。
- 提交前檢查差異，確保只包含與需求直接相關的檔案。
- 建立提交時使用繁體中文或專案既有格式，並依系統要求附上 Copilot Co-authored-by trailer。

## 9. 完成任務的輸出

完成實作或修正後，應簡要報告：

- 修改了哪些檔案與功能。
- 是否符合對應規格與 Use Case。
- 執行了哪些驗證指令及結果。
- 是否存在未解決或需人工確認的限制。
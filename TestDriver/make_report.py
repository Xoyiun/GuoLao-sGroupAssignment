#!/usr/bin/env python3
"""把 pytest 測試結果做成單一 HTML 報告，方便給小組員看。

用法：
    python TestDriver/make_report.py
    python TestDriver/make_report.py test_f2.py
    python TestDriver/make_report.py -o report.html
    python TestDriver/make_report.py --from-xml test-results.xml

報告內容：
    - 全部測試的通過數與通過率
    - 核心測試（正常、邊界、錯誤各至少 10 個測試函式）的進度
    - 每個測試的中文說明（取自測試函式的 docstring）與結果
    - 失敗測試的錯誤訊息（可展開）

說明與分類的來源：
    分類 = 測試函式上的 @pytest.mark.normal / boundary / error / extra / persistence / acceptance
    說明 = 測試函式的第一行 docstring
需要安裝 pytest（只有在不使用 --from-xml 時）。
"""

import argparse
import ast
import datetime
import html
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

# (標記, 顯示名稱, 說明, 目標函式數；None 表示不計入核心)
CATEGORIES = [
    ("normal", "正常案例", "合法輸入，預期成功", 10),
    ("boundary", "邊界案例", "剛好在合法範圍邊緣，預期成功或行為正確", 10),
    ("error", "錯誤與衝突案例", "違規輸入，預期被拒絕並回傳正確的錯誤碼", 10),
    ("extra", "補充案例", "更多數值與較細的規則（不計入核心 30 個）", None),
    ("persistence", "存檔與容錯載入", "F6 相關（不計入核心 30 個）", None),
    ("acceptance", "驗收條件", "F1 資料量驗收（不計入核心 30 個）", None),
    ("cli", "命令列介面", "Main.py CLI 流程與互動測試", None),
    ("f2", "F2 衝堂與選課檢查", "模組層衝突檢查與加退選測試", None),
    ("f3", "F3 個人課表與空閒時段", "課表矩陣、空堂與查詢測試", None),
    ("f4", "F4 校園活動與教室配置", "活動及教室配置測試", None),
    ("f5", "F5 多條件課程篩選", "課程篩選與條件衝突測試", None),
    ("f7", "F7 多條件最佳課表搜尋", "可行課表組合與排序測試", None),
    ("f8", "F8 搜尋演算法比較", "窮舉與回溯效能指標測試", None),
    ("f9", "F9 校園路徑規劃", "Dijkstra、BFS 與無路徑測試", None),
    ("f10", "F10 動態重新規劃", "停課替代課程與失敗案例測試", None),
    ("report", "測試報告產生器", "完整套件彙整、分類與結果解析", None),
]
CORE = [c for c in CATEGORIES if c[3] is not None]
STATUSLABEL = {"passed": "通過", "failed": "失敗", "skipped": "略過", "notrun": "未執行"}
STATUSICON = {"passed": "✓", "failed": "✗", "skipped": "–", "notrun": "?"}
TEST_DIRECTORY = Path(__file__).resolve().parent


# ----------------------------------------------------------------------
# 讀取測試檔的標記與說明（不需要 import 測試檔，也不需要 pytest）
# ----------------------------------------------------------------------
def DiscoverTestFiles(directory=TEST_DIRECTORY):
    return sorted(
        path.resolve()
        for path in Path(directory).glob("test_*.py")
        if path.is_file()
    )


def ParseTests(paths):
    tests = []
    for path in paths:
        path = Path(path)
        with path.open(encoding="utf-8") as f:
            tree = ast.parse(f.read())
        moduleMarks = set()
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            if not any(isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets):
                continue
            value = node.value
            values = value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]
            for mark in values:
                target = mark.func if isinstance(mark, ast.Call) else mark
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Attribute)
                    and isinstance(target.value.value, ast.Name)
                    and target.value.value.id == "pytest"
                    and target.value.attr == "mark"
                ):
                    moduleMarks.add(target.attr)

        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith("test_"):
                continue
            marks = []
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Attribute)
                    and isinstance(target.value.value, ast.Name)
                    and target.value.value.id == "pytest"
                    and target.value.attr == "mark"
                    and target.attr != "parametrize"
                ):
                    marks.append(target.attr)
            doc = (ast.get_docstring(node) or "").strip().splitlines()
            desc = doc[0] if doc else node.name[len("test_"):].replace("_", " ")
            tests.append({
                "module": path.stem,
                "source": path.name,
                "name": node.name,
                "marks": list(dict.fromkeys(marks + sorted(moduleMarks))),
                "desc": desc,
            })
    return tests


# ----------------------------------------------------------------------
# 讀取 pytest 的 junit XML 結果
# ----------------------------------------------------------------------
def ParseResults(xmlPath):
    root = ET.parse(xmlPath).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    suite = suites[0] if suites else None
    meta = {
        "timestamp": suite.get("timestamp", "") if suite is not None else "",
        "hostname": suite.get("hostname", "") if suite is not None else "",
        "errors": [],
    }
    for suite in suites:
        if int(suite.get("errors", "0")):
            meta["errors"].append(
                f"JUnit reports {suite.get('errors')} collection or execution error(s)"
            )
        for child in suite.findall("error"):
            meta["errors"].append(
                ((child.get("message") or "") + "\n" + (child.text or "")).strip()
            )
    byFunc = {}
    for tc in root.iter("testcase"):
        full = tc.get("name", "")
        base = full.split("[", 1)[0]
        module = tc.get("classname", "").rsplit(".", 1)[-1]
        status, message = "passed", ""
        for child in tc:
            if child.tag in ("failure", "error"):
                status = "failed"
                message = ((child.get("message") or "") + "\n" + (child.text or "")).strip()
            elif child.tag == "skipped":
                status = "skipped"
        byFunc.setdefault((module, base), []).append(
            {"case": full, "status": status, "time": float(tc.get("time") or 0), "message": message}
        )
    return byFunc, meta


def FuncStatus(cases):
    if not cases:
        return "notrun"
    if any(c["status"] == "failed" for c in cases):
        return "failed"
    if all(c["status"] == "skipped" for c in cases):
        return "skipped"
    return "passed"


def ShortId(name):
    m = re.match(r"test_([a-z])(\d+)_", name)
    return f"{m.group(1).upper()}{m.group(2)}" if m else name[len("test_"):]


# ----------------------------------------------------------------------
# 組裝 HTML
# ----------------------------------------------------------------------
CSS = """
:root{--bg:#fafaf9;--fg:#1c1917;--muted:#6b6560;--card:#fff;--border:#e2dfdc;
--ok:#166534;--ok-bg:#dcfce7;--bad:#991b1b;--bad-bg:#fee2e2;--neutral-bg:#f0eeec;--accent:#1d4ed8;}
@media (prefers-color-scheme:dark){:root{--bg:#161412;--fg:#f2efec;--muted:#a8a29e;--card:#201d1b;
--border:#3a3532;--ok:#86efac;--ok-bg:#14301f;--bad:#fca5a5;--bad-bg:#3b1515;--neutral-bg:#2a2624;--accent:#93c5fd;}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,-apple-system,"Segoe UI","Microsoft JhengHei","Noto Sans TC",sans-serif;line-height:1.55}
main{max-width:980px;margin:0 auto;padding:28px 16px 56px}
h1{font-size:1.5rem;margin:0 0 4px}h2{font-size:1.15rem;margin:36px 0 4px}
.sub{color:var(--muted);font-size:.9rem;margin:0 0 20px}
.banner{padding:12px 16px;border-radius:10px;font-weight:600;margin:16px 0}
.banner.ok{background:var(--ok-bg);color:var(--ok)}.banner.bad{background:var(--bad-bg);color:var(--bad)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px}
.card .label{color:var(--muted);font-size:.85rem}.card .num{font-size:1.7rem;font-weight:700;margin:2px 0}
.card .note{color:var(--muted);font-size:.8rem}
.bar{height:8px;background:var(--neutral-bg);border-radius:99px;overflow:hidden;margin-top:8px}
.fill{height:100%;background:var(--ok)}.fill.bad{background:var(--bad)}
.catdesc{color:var(--muted);font-size:.88rem;margin:0 0 10px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;font-size:.92rem}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--border);vertical-align:top}
th{background:var(--neutral-bg);font-weight:600;font-size:.82rem;color:var(--muted)}
tr:last-child td{border-bottom:none}
td.id{white-space:nowrap;font-weight:600;width:1%}td.num{white-space:nowrap;color:var(--muted);width:1%}
.badge{display:inline-block;padding:2px 9px;border-radius:99px;font-size:.8rem;font-weight:600;white-space:nowrap}
.badge.passed{background:var(--ok-bg);color:var(--ok)}.badge.failed{background:var(--bad-bg);color:var(--bad)}
.badge.skipped,.badge.notrun{background:var(--neutral-bg);color:var(--muted)}
.fname{display:block;color:var(--muted);font-size:.78rem;font-family:ui-monospace,Consolas,monospace}
details{margin-top:6px}summary{cursor:pointer;color:var(--accent);font-size:.85rem}
pre{white-space:pre-wrap;word-break:break-word;background:var(--neutral-bg);padding:10px;border-radius:8px;font-size:.8rem;margin:6px 0 0}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:24px 0 0}
.filters button{border:1px solid var(--border);background:var(--card);color:var(--fg);padding:6px 14px;border-radius:99px;cursor:pointer;font-size:.88rem}
.filters button[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#fff}
footer{margin-top:40px;color:var(--muted);font-size:.8rem}
@media (max-width:560px){th:nth-child(4),td.num{display:none}}
"""

JS = """
const buttons=document.querySelectorAll('.filters button');
buttons.forEach(b=>b.addEventListener('click',()=>{
  buttons.forEach(x=>x.setAttribute('aria-pressed',x===b));
  const f=b.dataset.filter;
  document.querySelectorAll('tbody tr').forEach(r=>{r.hidden=!(f==='all'||r.dataset.status===f);});
}));
"""


def Esc(s):
    return html.escape(str(s), quote=True)


def BuildHtml(title, tests, byFunc, meta, testFiles, runOutput=""):
    # 分組
    groups = {key: [] for key, *_ in CATEGORIES}
    groups["uncategorized"] = []
    for t in tests:
        cases = byFunc.get((t["module"], t["name"]), [])
        t = dict(t, cases=cases, status=FuncStatus(cases))
        keys = [m for m in t["marks"] if m in groups] or ["uncategorized"]
        for k in keys:
            groups[k].append(t)

    allCases = [
        case
        for test in tests
        for case in byFunc.get((test["module"], test["name"]), [])
    ]
    nCases = len(allCases)
    nPass = sum(1 for c in allCases if c["status"] == "passed")
    nFail = sum(1 for c in allCases if c["status"] == "failed")
    nSkip = sum(1 for c in allCases if c["status"] == "skipped")
    totalTime = sum(c["time"] for c in allCases)
    rate = (nPass / nCases * 100) if nCases else 0
    runError = bool(meta.get("errors")) or (
        meta.get("pytest_exit_code") not in (None, 0) and nFail == 0
    )
    ok = nCases > 0 and nFail == 0 and nSkip == 0 and not runError

    out = []
    out.append(f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
               f'<meta name="viewport" content="width=device-width,initial-scale=1">'
               f'<title>{Esc(title)}</title><style>{CSS}</style></head><body><main>')
    out.append(f"<h1>{Esc(title)}</h1>")
    when = meta.get("timestamp") or datetime.datetime.now().isoformat(timespec="seconds")
    testNames = ", ".join(Path(path).name for path in testFiles)
    out.append(f'<p class="sub">測試檔：{Esc(testNames)} ｜ 執行時間：{Esc(when[:19].replace("T", " "))}'
               f' ｜ 耗時 {totalTime:.2f} 秒</p>')

    if nCases == 0:
        out.append(
            '<div class="banner bad">✗ 沒有讀到任何測試案例結果'
            f'{"；pytest 收集／執行錯誤" if runError else "；測試可能未收集或未執行"}</div>'
        )
    elif ok:
        out.append(f'<div class="banner ok">✓ 全部通過：{nPass} / {nCases} 個測試案例</div>')
    elif nFail == 0 and nSkip > 0 and not runError:
        out.append(f'<div class="banner ok">✓ 已執行案例皆通過：{nPass} 個通過、{nSkip} 個略過</div>')
    else:
        out.append(f'<div class="banner bad">✗ 測試未全數通過：{nFail} 個案例失敗（共 {nCases} 個）'
                   f'{"；pytest 收集／執行錯誤" if runError else ""}</div>')
    if meta.get("errors") or (meta.get("pytest_exit_code") not in (None, 0) and runOutput):
        errorDetails = "\n\n".join(meta.get("errors", []))
        if runOutput:
            errorDetails = (errorDetails + "\n\n" + runOutput[-6000:]).strip()
        out.append(f'<details><summary>查看 pytest 錯誤輸出</summary><pre>{Esc(errorDetails)}</pre></details>')

    # 總覽卡片
    out.append('<div class="grid">')
    out.append(f'<div class="card"><div class="label">測試案例總數</div><div class="num">{nCases}</div>'
               f'<div class="note">通過 {nPass}・失敗 {nFail}・略過 {nSkip}</div></div>')
    out.append(f'<div class="card"><div class="label">通過率</div><div class="num">{rate:.0f}%</div>'
               f'<div class="bar"><div class="fill{" bad" if nFail else ""}" style="width:{rate:.1f}%"></div></div></div>')
    coreTotal = corePass = 0
    for key, name, d, target in CORE:
        funcs = groups[key]
        coreTotal += len(funcs)
        corePass += sum(1 for f in funcs if f["status"] == "passed")
    out.append(f'<div class="card"><div class="label">核心案例（正常＋邊界＋錯誤）</div>'
               f'<div class="num">{corePass} / {coreTotal}</div>'
               f'<div class="note">最低目標：各類至少 10 個測試函式</div></div>')
    out.append("</div>")

    # 核心三類進度
    out.append("<h2>核心案例進度</h2>")
    out.append('<p class="catdesc">作業要求正常、邊界、錯誤各至少 10 個測試案例（此處以測試函式計）。</p>')
    out.append('<div class="grid">')
    for key, name, d, target in CORE:
        funcs = groups[key]
        passed = sum(1 for f in funcs if f["status"] == "passed")
        pct = passed / len(funcs) * 100 if funcs else 0
        note = f"通過 {passed} / 共 {len(funcs)} 個函式；最低目標 {target}"
        out.append(f'<div class="card"><div class="label">{Esc(name)}</div>'
                   f'<div class="num">{passed} / {len(funcs)}</div>'
                   f'<div class="bar"><div class="fill{" bad" if passed < len(funcs) else ""}" style="width:{pct:.0f}%"></div></div>'
                   f'<div class="note">{Esc(note)}</div></div>')
    out.append("</div>")

    # 篩選
    out.append('<div class="filters" role="group" aria-label="篩選結果">'
               '<button data-filter="all" aria-pressed="true">全部</button>'
               '<button data-filter="passed" aria-pressed="false">只看通過</button>'
               '<button data-filter="failed" aria-pressed="false">只看失敗</button></div>')

    # 各類明細
    sections = list(CATEGORIES) + [("uncategorized", "未分類", "沒有標記的測試", None)]
    for key, name, desc, target in sections:
        funcs = groups[key]
        if not funcs:
            continue
        out.append(f"<h2>{Esc(name)}（{len(funcs)}）</h2>")
        out.append(f'<p class="catdesc">{Esc(desc)}</p>')
        out.append('<table><thead><tr><th>編號</th><th>測試內容與預期</th><th>結果</th><th>案例數</th></tr></thead><tbody>')
        for f in funcs:
            cases = f["cases"]
            n = len(cases)
            nOk = sum(1 for c in cases if c["status"] == "passed")
            counts = f"{nOk}/{n}" if n else "–"
            fails = [c for c in cases if c["status"] == "failed"]
            detail = ""
            if fails:
                body = "\n\n".join(f"[{c['case']}]\n{c['message']}" for c in fails)
                detail = f"<details><summary>查看失敗訊息</summary><pre>{Esc(body)}</pre></details>"
            out.append(
                f'<tr data-status="{f["status"]}"><td class="id">{Esc(ShortId(f["name"]))}</td>'
                f'<td>{Esc(f["desc"])}<span class="fname">{Esc(f["source"])}::{Esc(f["name"])}</span>{detail}</td>'
                f'<td><span class="badge {f["status"]}">{STATUSICON[f["status"]]} {STATUSLABEL[f["status"]]}</span></td>'
                f'<td class="num">{counts}</td></tr>'
            )
        out.append("</tbody></table>")

    out.append('<footer>參數化測試會展開為多個案例；核心進度以測試函式數計，案例總數則以 pytest 展開後的案例數計。'
               "F11 是流程性需求，沒有執行期 API，不列為自動化函式測試。本報告由 make_report.py 自動產生。</footer>")
    out.append(f"<script>{JS}</script></main></body></html>")
    return "".join(out)


# ----------------------------------------------------------------------
def RunPytest(testFiles, xmlPath):
    """執行指定測試檔並輸出 junit XML。"""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *(str(path) for path in testFiles), "--junitxml", xmlPath, "-q"],
        cwd=TEST_DIRECTORY,
        capture_output=True, env=env,
    )
    text = proc.stdout.decode("utf-8", errors="replace") + proc.stderr.decode("utf-8", errors="replace")
    if not os.path.exists(xmlPath) or os.path.getsize(xmlPath) == 0:
        raise RuntimeError("pytest 沒有產生結果檔。請確認已安裝 pytest（pip install pytest）。\n" + text[-1500:])
    return proc.returncode, text


def Main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="把 pytest 結果做成單一 HTML 報告")
    ap.add_argument("testFile", nargs="?", help="指定單一測試檔；未指定時執行整個 TestDriver 套件")
    ap.add_argument("-o", "--output", help="輸出的 HTML 檔名")
    ap.add_argument("--from-xml", dest="fromXml", help="直接讀既有的 junit XML，不重新執行測試")
    ap.add_argument("--title", help="報告標題")
    args = ap.parse_args(argv)

    if args.testFile:
        testFile = Path(args.testFile)
        if not testFile.is_absolute() and not testFile.is_file():
            testFile = TEST_DIRECTORY / testFile
        if not testFile.is_file():
            ap.error(f"找不到測試檔：{args.testFile}")
        testFiles = [testFile.resolve()]
    else:
        testFiles = DiscoverTestFiles()
    if not testFiles:
        ap.error(f"找不到測試檔：{TEST_DIRECTORY}")

    isSuite = args.testFile is None
    stem = "all" if isSuite else testFiles[0].stem.removeprefix("test_")
    output = args.output or f"report_{stem}.html"
    title = args.title or ("全功能測試報告" if isSuite else f"{stem.upper()} 測試報告")

    tmpXml = None
    runOutput = ""
    exitCode = None
    if args.fromXml:
        xmlPath = args.fromXml
    else:
        fd, tmpXml = tempfile.mkstemp(suffix=".xml")
        os.close(fd)
        xmlPath = tmpXml
        exitCode, runOutput = RunPytest(testFiles, xmlPath)
    try:
        byFunc, meta = ParseResults(xmlPath)
    finally:
        if tmpXml and os.path.exists(tmpXml):
            os.remove(tmpXml)

    meta["pytest_exit_code"] = exitCode

    tests = ParseTests(testFiles)
    testKeys = {(test["module"], test["name"]) for test in tests}
    unmatchedResults = set(byFunc) - testKeys
    if unmatchedResults:
        meta["errors"].append(
            f"JUnit contains results for {len(unmatchedResults)} test function(s) "
            "that do not match the selected source files"
        )
    page = BuildHtml(title, tests, byFunc, meta, testFiles, runOutput)
    with open(output, "w", encoding="utf-8") as f:
        f.write(page)

    cases = [
        case
        for test in tests
        for case in byFunc.get((test["module"], test["name"]), [])
    ]
    failed = sum(1 for c in cases if c["status"] == "failed")
    print(f"已產生 {output}：{len(cases)} 個案例，失敗 {failed} 個，測試檔 {len(testFiles)} 個")
    sys.exit(1 if not cases or failed or exitCode not in (None, 0) or meta["errors"] else 0)


if __name__ == "__main__":
    Main()

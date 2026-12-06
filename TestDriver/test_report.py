import io
import xml.etree.ElementTree as ET

import make_report as report
import pytest


pytestmark = pytest.mark.report


def test_default_discovery_includes_all_functional_test_modules():
    modules = {path.stem for path in report.DiscoverTestFiles()}

    assert {
        "test_f1", "test_f2", "test_f3", "test_f4", "test_f5",
        "test_f7", "test_f8", "test_f9", "test_fA", "test_main",
        "test_driver", "test_report",
    } <= modules


def test_parse_results_keys_cases_by_module_and_function(tmp_path):
    xml_path = tmp_path / "results.xml"
    ET.ElementTree(ET.fromstring(
        """<testsuites><testsuite timestamp="2026-12-06T00:00:00">
        <testcase classname="test_f2" name="test_shared[param-a]" time="0.1" />
        <testcase classname="test_f2" name="test_shared[param-b]" time="0.2">
          <failure message="expected">assert False</failure>
        </testcase>
        <testcase classname="test_f7" name="test_shared" time="0.3" />
        </testsuite></testsuites>"""
    )).write(xml_path, encoding="utf-8")

    cases, _ = report.ParseResults(xml_path)

    assert [case["status"] for case in cases[("test_f2", "test_shared")]] == [
        "passed", "failed",
    ]
    assert len(cases[("test_f7", "test_shared")]) == 1


def test_collection_error_never_renders_as_all_passed():
    tests = [{
        "module": "test_f2",
        "source": "test_f2.py",
        "name": "test_uncollected",
        "marks": ["f2"],
        "desc": "尚未執行",
    }]
    html = report.BuildHtml(
        "全功能測試報告",
        tests,
        {},
        {"errors": ["ImportError during collection"], "pytest_exit_code": 2},
        ["test_f2.py"],
        "collection failed",
    )

    assert "全部通過" not in html
    assert "pytest 收集／執行錯誤" in html
    assert "未執行" in html


def test_assertion_failure_is_not_mislabeled_as_collection_error():
    tests = [{
        "module": "test_f2",
        "source": "test_f2.py",
        "name": "test_failure",
        "marks": ["f2"],
        "desc": "預期的錯誤案例",
    }]
    html = report.BuildHtml(
        "全功能測試報告",
        tests,
        {("test_f2", "test_failure"): [{
            "case": "test_failure",
            "status": "failed",
            "time": 0.1,
            "message": "assert False",
        }]},
        {"errors": [], "pytest_exit_code": 1},
        ["test_f2.py"],
        "1 failed",
    )

    assert "1 個案例失敗" in html
    assert "pytest 收集／執行錯誤" not in html
    assert "assert False" in html


def test_skipped_cases_are_not_counted_as_all_passed():
    tests = [{
        "module": "test_f2",
        "source": "test_f2.py",
        "name": "test_skipped",
        "marks": ["f2"],
        "desc": "略過案例",
    }]
    html = report.BuildHtml(
        "全功能測試報告",
        tests,
        {("test_f2", "test_skipped"): [{
            "case": "test_skipped",
            "status": "skipped",
            "time": 0.0,
            "message": "",
        }]},
        {"errors": [], "pytest_exit_code": 0},
        ["test_f2.py"],
    )

    assert "全部通過" not in html
    assert "0 個通過、1 個略過" in html


def test_empty_junit_report_exits_with_failure(tmp_path, monkeypatch):
    xml_path = tmp_path / "empty.xml"
    output_path = tmp_path / "empty.html"
    xml_path.write_text(
        '<testsuites><testsuite tests="0" errors="0" failures="0" /></testsuites>',
        encoding="utf-8",
    )
    monkeypatch.setattr(report.sys, "stdout", io.StringIO())

    with pytest.raises(SystemExit) as result:
        report.Main(["--from-xml", str(xml_path), "-o", str(output_path)])

    assert result.value.code == 1
    assert "沒有讀到任何測試案例結果" in output_path.read_text(encoding="utf-8")

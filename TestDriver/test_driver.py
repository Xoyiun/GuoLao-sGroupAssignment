import importlib.util
from pathlib import Path


driverPath = Path(__file__).resolve().parents[1] / "TestDriver.py"
driverSpec = importlib.util.spec_from_file_location("project_test_driver", driverPath)
if driverSpec is None or driverSpec.loader is None:
    raise ImportError(f"Unable to load pytest driver from {driverPath}")
testDriver = importlib.util.module_from_spec(driverSpec)
driverSpec.loader.exec_module(testDriver)


def test_mainUsesQuietPytestDefaultWhenNoArgumentsAreProvided(monkeypatch):
    calls = []
    monkeypatch.setattr(testDriver.pytest, "main", lambda arguments: calls.append(arguments) or 7)

    assert testDriver.main() == 7
    assert calls == [["-q"]]


def test_mainForwardsPytestArgumentsUnchanged(monkeypatch):
    calls = []
    arguments = ["-m", "f8", "-v"]
    monkeypatch.setattr(testDriver.pytest, "main", lambda received: calls.append(received) or 0)

    assert testDriver.main(arguments) == 0
    assert calls == [arguments]

import TestDriver as testDriver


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

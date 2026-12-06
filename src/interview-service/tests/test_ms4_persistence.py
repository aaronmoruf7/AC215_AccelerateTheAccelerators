"""Guard the explicit fixture helper against nonlocal/live accidental writes."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "scripts/ms4_persistence.py"
SPEC = importlib.util.spec_from_file_location("ms4_persistence", PATH)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)


@pytest.mark.parametrize("url", [
    "https://example.com", "http://example.com", "http://localhost:8002/path",
    "http://user:secret@localhost:8002", "http://localhost:8002?token=secret",
])
def test_only_loopback_root_allowed(url):
    with pytest.raises(ValueError):
        helper.local_url(url)


def test_live_health_never_makes_a_mutation(monkeypatch, tmp_path):
    calls = []

    def request(base, path, body=None):
        calls.append((path, body))
        return {"mode": "live", "reasoning_provider": "google_vertex", "storage": "sqlite"}

    monkeypatch.setattr(helper, "request", request)
    monkeypatch.setattr("sys.argv", ["ms4_persistence", "--record", str(tmp_path / "new.json")])
    with pytest.raises(ValueError, match="scripted SQLite"):
        helper.main()
    assert calls == [("/api/health", None)]
    assert not (tmp_path / "new.json").exists()


def test_existing_record_rejected_before_network(monkeypatch, tmp_path):
    record = tmp_path / "existing.json"
    record.write_text("kept")
    monkeypatch.setattr(helper, "request", lambda *a, **k: pytest.fail("No HTTP request expected"))
    monkeypatch.setattr("sys.argv", ["ms4_persistence", "--record", str(record)])
    with pytest.raises(FileExistsError):
        helper.main()
    assert record.read_text() == "kept"

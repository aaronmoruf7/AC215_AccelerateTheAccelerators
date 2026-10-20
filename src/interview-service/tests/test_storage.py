import multiprocessing
import queue

import pytest

from interviewer.storage import StorageConflict, create_store


def test_cas_history_and_restart(tmp_path):
    url = f"sqlite:///{tmp_path / 'sessions.db'}"
    store = create_store(url)
    initial = {"session_id": "a", "revision": 0, "facts": ["original"]}
    store.create(initial)
    with pytest.raises(StorageConflict):
        store.create(initial)
    updated = {**initial, "revision": 1, "facts": ["original", "correction"]}
    store.save(updated, expected_revision=0)
    with pytest.raises(StorageConflict):
        store.save({**updated, "facts": ["lost update"]}, expected_revision=0)
    reopened = create_store(url)
    assert reopened.get("a") == updated
    assert reopened.history("a") == [initial, updated]
    assert reopened.get("missing") is None


def test_mutating_read_does_not_mutate_database(tmp_path):
    store = create_store(f"sqlite:///{tmp_path / 'sessions.db'}")
    store.create({"id": "a", "revision": 0, "nested": {"value": 1}})
    read = store.get("a")
    read["nested"]["value"] = 2
    assert store.get("a")["nested"]["value"] == 1
    with pytest.raises(ValueError):
        store.save({"id": "a", "revision": 3}, expected_revision=0)


def test_lock_does_not_hold_transaction(tmp_path):
    url = f"sqlite:///{tmp_path / 'sessions.db'}"
    first, second = create_store(url), create_store(url)
    first.create({"session_id": "a", "revision": 0})
    with first.session_lock("a"):
        # A second session can commit while a model call holds the first session's lock.
        second.create({"session_id": "b", "revision": 0})
        first.save({"session_id": "a", "revision": 1}, expected_revision=0)
    assert second.get("a")["revision"] == 1


def test_unknown_storage_backend_fails():
    with pytest.raises(ValueError):
        create_store("mysql://localhost/db")


def _acquire_other_process(url, output):
    store = create_store(url)
    output.put("attempting")
    with store.session_lock("shared"):
        output.put("acquired")


def test_session_lock_coordinates_processes(tmp_path):
    url = f"sqlite:///{tmp_path / 'sessions.db'}"
    store = create_store(url)
    context = multiprocessing.get_context("spawn")
    output = context.Queue()
    process = context.Process(target=_acquire_other_process, args=(url, output))
    try:
        with store.session_lock("shared"):
            process.start()
            assert output.get(timeout=5) == "attempting"
            with pytest.raises(queue.Empty):
                output.get(timeout=0.15)
        assert output.get(timeout=5) == "acquired"
        process.join(timeout=5)
        assert process.exitcode == 0
    finally:
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)

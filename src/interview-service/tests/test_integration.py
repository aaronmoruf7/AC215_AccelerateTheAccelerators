"""Public integration seams must work outside the original checkout and UI."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

import interviewer.api as api_module
from interviewer.api import create_app, create_router
from interviewer.bootstrap import build_controller
from interviewer.configuration import Configuration
from interviewer.paths import SOURCE_ROOT, corpus_cards_path, database_location
from interviewer.retrieval import RetrievalService

APPLICATION = "We build industrial quotation software for machine shops."


def test_headless_app_and_optional_demo_ui(controller):
    with TestClient(create_app(controller, include_ui=False)) as client:
        assert client.get("/").status_code == 404
        assert client.get("/static/app.js").status_code == 404
        assert client.get("/api/profiles").status_code == 200
    if not (Path(api_module.__file__).parent / "static/index.html").exists():
        pytest.skip("UI assets intentionally omitted from this source bundle")
    with TestClient(create_app(controller, include_ui=True)) as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/app.js").status_code == 200


def test_prefixed_router_owns_errors_without_changing_host(controller):
    app = FastAPI()

    @app.exception_handler(ValueError)
    async def host_error(request, exc):
        return JSONResponse(status_code=418, content={"detail": "host policy"})

    @app.get("/team-error")
    def host_route():
        raise ValueError("host error")

    app.include_router(create_router(controller), prefix="/interviews")
    with TestClient(app) as client:
        assert client.get("/interviews/health").status_code == 200
        assert client.get("/interviews/sessions/missing").status_code == 404
        response = client.post("/interviews/sessions", json={"application": APPLICATION})
        assert response.status_code == 201
        state = response.json()
        base = f"/interviews/sessions/{state['session_id']}"
        stale = client.post(base + "/start", json={"expected_revision": -1})
        assert stale.status_code == 422  # Request validation still belongs to FastAPI.
        stale = client.post(base + "/start", json={"expected_revision": 999})
        assert stale.status_code == 409
        started = client.post(base + "/start", json={"expected_revision": state['revision']})
        assert started.json()["status"] == "active"
        assert client.get("/team-error").status_code == 418
        assert client.get("/api/profiles").status_code == 404


def test_relocated_assets_and_separate_writable_data(tmp_path, monkeypatch):
    assets, data = tmp_path / "team/interviewer", tmp_path / "state"
    for directory in ("config", "prompts"):
        shutil.copytree(SOURCE_ROOT / directory, assets / directory)
    shutil.copytree(corpus_cards_path(root=SOURCE_ROOT), assets / "resources/corpus/cards")
    monkeypatch.setenv("INTERVIEWER_ROOT", str(assets))
    monkeypatch.setenv("INTERVIEWER_DATA_DIR", str(data))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)
    assert Configuration().root == assets
    ctl = build_controller(mode="demo", embedding_backend="hash")
    assert ctl.retrieval.data_dir == data
    assert ctl.retrieval.database_url == database_location()
    state = ctl.create(api_module.CreateSession(application=APPLICATION))
    assert state["status"] == "ready", state["error"]
    assert (data / "runtime/demo.sqlite").is_file()
    assert not (assets / "data/runtime").exists()
    assert not (assets / "data/normalized").exists()
    assert ctl.retrieval.search("deployment reusable integration", scope="shared_knowledge")
    explicit = Configuration(SOURCE_ROOT)
    assert explicit.root == SOURCE_ROOT
    retrieval = RetrievalService("sqlite:///:memory:", data_dir=tmp_path / "override")
    assert retrieval.data_dir == tmp_path / "override"
    assert retrieval.ingest_cards()["documents"] == 6


def test_explicit_root_bootstrap_uses_resource_cards_from_unrelated_cwd(tmp_path, monkeypatch):
    assets = tmp_path / "component"
    for directory in ("config", "prompts"):
        shutil.copytree(SOURCE_ROOT / directory, assets / directory)
    shutil.copytree(corpus_cards_path(root=SOURCE_ROOT), assets / "resources/corpus/cards")
    # Stale local compatibility files must not shadow tracked resources.
    (assets / "data/cards").mkdir(parents=True)
    (assets / "data/cards/stale.yaml").write_text("invalid legacy cards")
    monkeypatch.setenv("INTERVIEWER_ROOT", str(tmp_path / "wrong-root"))
    monkeypatch.delenv("INTERVIEWER_DATA_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    ctl = build_controller(root=assets, database_url="sqlite:///:memory:",
                           mode="demo", embedding_backend="hash")
    assert ctl.retrieval.root == assets
    assert ctl.retrieval.data_dir == assets / "data"
    chunks = ctl.retrieval.search("deployment reusable integration", scope="shared_knowledge")
    assert chunks and all(chunk["original_or_derived"] == "derived" for chunk in chunks)


@pytest.mark.parametrize("empty_static_directory", [False, True])
def test_import_without_ui_assets_does_not_create_package_files(tmp_path, empty_static_directory):
    package = tmp_path / "interviewer"
    shutil.copytree(SOURCE_ROOT / "src/interviewer", package,
                    ignore=shutil.ignore_patterns("static", "__pycache__"))
    if empty_static_directory:
        (package / "static").mkdir()
    before = {str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*")}
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(
        [sys.executable, "-c", "from interviewer.api import app; assert app is not None"],
        cwd=tmp_path, env=env, check=True, capture_output=True, text=True,
    )
    assert before == {str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*")}


def test_explicit_live_configuration_never_uses_demo_embeddings():
    with pytest.raises(ValueError, match="real embeddings"):
        build_controller(mode="live", embedding_backend="hash")


def test_graph_route_reads_exact_history_without_writes(controller):
    with TestClient(create_app(controller, include_ui=False)) as client:
        prepared = client.post("/api/sessions", json={"application": APPLICATION}).json()
        base = f"/api/sessions/{prepared['session_id']}"
        active = client.post(base + "/start", json={"expected_revision": prepared["revision"]}).json()
        graph = client.get(base + "/graph", params={"revision": prepared["revision"]})
        assert graph.status_code == 200
        assert graph.json()["as_of_revision"] == prepared["revision"]
        assert graph.json()["status"] == "ready"
        assert graph.json()["current_revision"] == active["revision"]
        assert client.get(base + "/graph", params={"revision": active["revision"] + 1}).status_code == 422
        assert client.get(base + "/graph", params={"target_id": "missing"}).status_code == 422
        assert client.get("/api/sessions/missing/graph").status_code == 404
        after = client.get(base).json()
        assert after["revision"] == active["revision"]
        assert after["model_calls"] == active["model_calls"]

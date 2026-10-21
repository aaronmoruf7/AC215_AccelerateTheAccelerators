"""Portable source-context checks, not a substitute for executing Docker."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def clean_context(tmp_path):
    context = tmp_path / "source"
    context.mkdir()
    for name in ("src", "config", "prompts", "resources", "scripts"):
        assert (ROOT / name).is_dir(), f"Missing distributable source directory: {name}"
        shutil.copytree(
            ROOT / name, context / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    for name in ("Dockerfile", "pyproject.toml", "uv.lock"):
        shutil.copy2(ROOT / name, context / name)
    assert not (context / "data").exists()
    return context


def test_local_docker_copy_inputs_exist_without_data_sidecars(clean_context):
    """Understand only the simple COPY form used here; fail on new syntax."""
    checked = []
    for number, line in enumerate((clean_context / "Dockerfile").read_text().splitlines(), 1):
        instruction = line.strip()
        if not instruction.upper().startswith("COPY "):
            continue
        tokens = shlex.split(instruction)
        if any(token.startswith("--from=") for token in tokens[1:]):
            continue
        assert not instruction.endswith("\\"), f"Unsupported multiline COPY at line {number}"
        assert len(tokens) >= 3 and not instruction[5:].lstrip().startswith("["), (
            f"Unsupported COPY syntax at line {number}; update this narrow guard explicitly"
        )
        for source in tokens[1:-1]:
            path = Path(source)
            assert not (
                source.startswith("--") or any(char in source for char in "*$?[]")
                or path.is_absolute() or ".." in path.parts
            ), f"Unsupported COPY source at line {number}: {source}"
            assert (clean_context / path).exists(), (
                f"Docker COPY input missing from source-only context: {source} (line {number})"
            )
            checked.append(source)
    assert checked, "The Dockerfile contains no checked local COPY inputs"


def test_source_only_demo_uses_shipped_cards_and_saved_projections(clean_context, tmp_path):
    work = tmp_path / "unrelated-cwd"
    work.mkdir()
    data = tmp_path / "writable-state"
    excluded_prefixes = (
        "INTERVIEWER_", "INTERVIEW_", "OPENAI_", "GOOGLE_", "GEMINI_", "EMBEDDING_",
        "HF_", "HUGGINGFACE_", "SENTENCE_TRANSFORMERS_", "TRANSFORMERS_", "UV_",
    )
    excluded_keys = {"DATABASE_URL", "CORPUS_RELEASE_MANIFEST", "PYTHONPATH", "PYTHONHOME"}
    env = {
        key: value for key, value in os.environ.items()
        if key not in excluded_keys and not key.startswith(excluded_prefixes)
    }
    env.update({
        "PYTHONPATH": str(clean_context / "src"), "PYTHONDONTWRITEBYTECODE": "1",
        "INTERVIEWER_DATA_DIR": str(data), "INTERVIEW_MODE": "demo",
        "INTERVIEWER_ORCHESTRATION": "legacy", "EMBEDDING_BACKEND": "hash",
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
    })
    code = r'''
import json
import socket
import sys
from copy import deepcopy
from pathlib import Path

def no_network(*args, **kwargs):
    raise AssertionError("Source-only demo must not make network requests")

socket.socket.connect = no_network
socket.create_connection = no_network

import interviewer
from interviewer.bootstrap import build_controller
from interviewer.models import AnswerRequest, CreateSession

source, data = map(Path, sys.argv[1:])
assert Path(interviewer.__file__).resolve().is_relative_to(source / "src")
assert not (source / "data").exists()
ctl = build_controller()
assert ctl.config.root == source
assert ctl.retrieval.data_dir == data
hits = ctl.retrieval.search("evidence reusable delivery effort", scope="shared_knowledge", top_k=50)
card_ids = {hit["source_id"] for hit in hits}
assert len(card_ids) == 6 and all(identity.startswith("CARD_") for identity in card_ids), card_ids

state = ctl.create(CreateSession(
    application="We build industrial quotation software for machine shops. Calendar deployment fell from six weeks with two staff to two weeks with six staff.",
    sector="industrial software", clock_mode="untimed",
))
assert state["status"] == "ready", state.get("error")
sid, prepared_revision = state["session_id"], state["revision"]
pre = deepcopy(state["evaluations"]["pre_interview"])
assert pre
state = ctl.start(sid, state["revision"])
assert state["status"] == "active" and state["pending_question"]
state = ctl.answer(sid, AnswerRequest(
    expected_revision=state["revision"], client_message_id="clean-context-answer",
    answer="We reused the same connector on three comparable projects. Logged engineering work fell from 80 hours to 20 hours. Scope was comparable.",
))
assert state["status"] == "active", state.get("error")
state = ctl.finish(sid, state["revision"])
assert state["status"] == "finished" and state["report"]
assert state["evaluations"]["pre_interview"] == pre
assert state["evaluations"]["post_interview"]
assert state["evaluations"]["comparison"] is not None
assert state["evaluations"]["post_interview"]["unassessed_answer_ids"] == []
assert all(call["provider"] == "scripted_demo" for call in state["model_calls"])

saved = ctl.store.get(sid)
assert ctl.graph(sid, revision=prepared_revision)["as_of_revision"] == prepared_revision
replay = ctl.evolution(sid, revision=prepared_revision)
assert replay["as_of_revision"] == prepared_revision
assert replay["graph"]["status"] == "ready"
assert ctl.evolution(sid)["as_of_revision"] == state["revision"]
assert ctl.evaluations(sid)["pre_interview"] == pre
assert ctl.store.get(sid) == saved
assert not (source / "data").exists()
assert (data / "runtime/demo.sqlite").is_file()
print(json.dumps({"cards": len(card_ids), "status": state["status"], "paid_calls": 0}))
'''
    result = subprocess.run(
        [sys.executable, "-c", code, str(clean_context), str(data)],
        cwd=work, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"cards": 6, "status": "finished", "paid_calls": 0}
    assert not (clean_context / "data").exists()

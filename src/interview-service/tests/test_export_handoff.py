import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "export_handoff", Path(__file__).resolve().parents[1] / "scripts/export_handoff.py"
)
exporter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(exporter)


def write(root, path, content="example"):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)


@pytest.fixture
def project(tmp_path):
    for path in ["pyproject.toml", "uv.lock", "README.md", ".gitignore", ".env.example",
                 "src/interviewer/controller.py", "src/interviewer/static/index.html",
                 "config/programs/demo.yaml", "prompts/common.txt", "resources/corpus/sources.yaml",
                 "resources/corpus/cards/example.yaml", "resources/README.md",
                 "tests/test_controller.py", "scripts/run.py",
                 "docs/integration.md", "evidence/README.md"]:
        write(tmp_path, path)
    return tmp_path


def test_only_source_is_exported_with_verifiable_manifest(project):
    excluded = [".env", ".env.production", ".git/config", ".venv/site.py", "data/runtime/session.json",
                "data/raw/source.html", "data/normalized/source.json", "data/cache/model.py",
                "data/manifest.json", "data/ingestion_report.json", "evidence/demo/answer.json",
                "evidence/screenshot.png", "docs/implementation-brief.txt", "docs/private-notes.md",
                "src/interviewer/__pycache__/secret.py", "src/interviewer/.env",
                "tests/fixtures/private.json", "build/source.py",
                "prompts/VC_Interviewer_MS2_Codex_Brief.txt", "prompts/implementation-brief.txt",
                "data/releases/private-session.json", "data/runtime/corpus-releases/ms2-local-v1/raw/source.html",
                "data/sources.yaml", "data/cards/example.yaml", "data/releases/ms2-local-v1.json",
                "data/releases/ms2-local-v2.json", "resources/corpus/private-session.json"]
    for path in excluded:
        write(project, path, "must not leave this machine")
    result = exporter.export_handoff(project)
    tree = Path(result["directory"])
    manifest = json.loads((tree / exporter.MANIFEST_NAME).read_text())
    included = {entry["path"] for entry in manifest["files"]}
    assert not included.intersection(excluded)
    assert {"src/interviewer/controller.py", ".env.example", "evidence/README.md"} <= included
    assert {"resources/corpus/sources.yaml", "resources/corpus/cards/example.yaml",
            "resources/README.md"} <= included
    assert not any(path.startswith("data/") for path in included)
    for entry in manifest["files"]:
        payload = (tree / entry["path"]).read_bytes()
        assert len(payload) == entry["bytes"]
        assert hashlib.sha256(payload).hexdigest() == entry["sha256"]
    with zipfile.ZipFile(result["archive"]) as archive:
        archived = {name.removeprefix("interviewer-source/") for name in archive.namelist()}
        assert archived == included | {exporter.MANIFEST_NAME}


def test_headless_omits_static_assets_but_preserves_reusable_api(project):
    write(project, "src/interviewer/api.py")
    write(project, "src/interviewer/static/app.js")
    result = exporter.export_handoff(project, name="headless", headless=True)
    tree = Path(result["directory"])
    assert (tree / "src/interviewer/api.py").is_file()
    assert (tree / "resources/corpus/sources.yaml").is_file()
    assert (tree / "resources/corpus/cards/example.yaml").is_file()
    assert not (tree / "src/interviewer/static").exists()
    assert result["mode"] == "headless"


@pytest.mark.parametrize("headless", [False, True])
def test_exports_root_instructions_and_exact_browser_test_without_broadening_tests(project, headless):
    instructions = "# Repository instructions\nUse the documented test commands.\n"
    browser_test = "// Offline browser dimension test\nconst assert = require('node:assert/strict');\n"
    write(project, "AGENTS.md", instructions)
    write(project, "tests/view_dimensions_browser.cjs", browser_test)
    write(project, "tests/ui_progress_browser.cjs", browser_test)
    write(project, "tests/private-browser-notes.cjs", "Not explicitly allowlisted")
    write(project, "data/AGENTS.md", "Runtime-adjacent notes must not be swept in")
    result = exporter.export_handoff(project, name="narrow-browser-export", headless=headless)
    tree = Path(result["directory"])
    assert (tree / "AGENTS.md").read_text() == instructions
    assert (tree / "tests/view_dimensions_browser.cjs").read_text() == browser_test
    assert (tree / "tests/ui_progress_browser.cjs").read_text() == browser_test
    assert not (tree / "tests/private-browser-notes.cjs").exists()
    assert not (tree / "data/AGENTS.md").exists()
    with zipfile.ZipFile(result["archive"]) as archive:
        assert archive.read("narrow-browser-export/AGENTS.md").decode() == instructions
        assert archive.read("narrow-browser-export/tests/view_dimensions_browser.cjs").decode() == browser_test
        assert archive.read("narrow-browser-export/tests/ui_progress_browser.cjs").decode() == browser_test


@pytest.mark.parametrize("headless", [False, True])
def test_ms4_handoff_preserves_runtime_and_locked_test_sources_only(project, headless):
    required = {
        "Makefile", "Dockerfile.ms4", "compose.ms4.yaml",
        "docs/ms4-design.md", "docs/ms4-testing.md", "docs/ms4-verification.md",
        "docs/assets/ms4/ms2-wireframe-rendered.png",
        "docs/assets/ms4/scripted-demo-interview-opening.png",
        "scripts/ms4_persistence.py", "tests/test_ms4_persistence.py",
        "src/interviewer/reviewer_view.py", "tests/test_reviewer_view.py",
        "tests/session_state.test.cjs", "tests/reviewer_summary.test.cjs",
        "tests/browser/package.json", "tests/browser/pnpm-lock.yaml",
        "tests/browser/playwright.config.cjs", "tests/browser/interview.spec.cjs",
        "tests/browser/server.py",
    }
    excluded = {
        "tests/browser/private-notes.cjs", "tests/browser/private.json",
        "tests/browser/other-lock.yaml", "tests/browser/.env",
        "tests/browser/node_modules/dependency/private.py",
        "tests/browser/test-results/trace.zip", "tests/browser/test-results/raw.py",
        "tests/browser/playwright-report/index.html", "tests/browser/playwright-report/raw.py",
        "tests/htmlcov/raw.py", "evidence/ms4-persistence.json", "coverage.xml",
    }
    for path in required | excluded:
        write(project, path, f"source or artifact: {path}")
    result = exporter.export_handoff(project, name="ms4-source", headless=headless)
    tree = Path(result["directory"])
    manifest = json.loads((tree / exporter.MANIFEST_NAME).read_text())
    included = {item["path"] for item in manifest["files"]}
    assert required <= included
    assert not excluded & included
    for path in required:
        assert (tree / path).read_bytes() == (project / path).read_bytes()
    assert (tree / "src/interviewer/static/index.html").exists() is not headless
    with zipfile.ZipFile(result["archive"]) as archive:
        archived = {name.removeprefix("ms4-source/") for name in archive.namelist()}
        assert archived == included | {exporter.MANIFEST_NAME}


@pytest.mark.parametrize("existing", ["directory", "archive"])
def test_existing_outputs_are_never_overwritten(project, existing):
    if existing == "directory":
        write(project, "dist/interviewer-source/precious.txt", "original")
    else:
        write(project, "dist/interviewer-source.zip", "original")
    with pytest.raises(exporter.ExportError, match="already exists"):
        exporter.export_handoff(project)
    path = "dist/interviewer-source/precious.txt" if existing == "directory" else "dist/interviewer-source.zip"
    assert (project / path).read_text() == "original"


@pytest.mark.parametrize("path", ["src/interviewer/linked.py", "src/interviewer/linked", "dist", ".env.example",
                                  "AGENTS.md", "tests/view_dimensions_browser.cjs",
                                  "resources/corpus/sources.yaml"])
def test_symlinks_are_rejected(project, path, tmp_path_factory):
    external = tmp_path_factory.mktemp("external")
    write(external, "secret.py", "private")
    target = project / path
    if target.exists():
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.symlink_to(external if path in {"src/interviewer/linked", "dist"} else external / "secret.py")
    with pytest.raises(exporter.ExportError, match="[Ss]ymlink"):
        exporter.export_handoff(project)


@pytest.mark.parametrize("name", ["../outside", "/absolute", ".", "..", "has/slash", ""])
def test_output_name_cannot_escape_dist(project, name):
    with pytest.raises(exporter.ExportError, match="name"):
        exporter.export_handoff(project, name=name)


def test_ms4_synthetic_screenshots_are_exactly_allowlisted(project):
    approved = {
        "docs/assets/ms4/scripted-demo-reviewer-desktop.png",
        "docs/assets/ms4/scripted-demo-reviewer-evidence.png",
        "docs/assets/ms4/scripted-demo-evidence-graph.png",
        "docs/assets/ms4/scripted-demo-reviewer-mobile.png",
        "docs/assets/ms4/live-completed-reviewer.png",
        "docs/assets/ms4/live-completed-replay.png",
        "tests/ms4_readonly_capture.cjs",
    }
    excluded = {"docs/assets/ms4/private-founder.png", "docs/assets/ms4/verification.json"}
    for path in approved | excluded:
        write(project, path)
    selected = {path.as_posix() for path in exporter.selected_files(project)}
    assert approved <= selected
    assert not selected.intersection(excluded)

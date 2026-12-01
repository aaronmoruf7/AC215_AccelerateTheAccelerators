"""Export an allowlisted source tree and ZIP without runtime data or Git operations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT_FILES = {
    ".dockerignore", ".env.example", ".gitignore", "Dockerfile", "Dockerfile.preview",
    "Dockerfile.ms4", "Makefile", "README.md", "AGENTS.md", "compose.yaml",
    "compose.ms4.yaml", "pyproject.toml", "uv.lock",
    "LICENSE", "LICENSE.md", "LICENSE.txt",
    "CONTRIBUTIONS.md",
}
DOC_FILES = {
    "architecture.md", "corpus.md", "evaluation.md", "integration.md",
    "verification.md", "wireframe.md", "gcp.md", "explanations.md",
    "venture-evaluations.md",
    "graph.md", "local-demo.md", "investigation.md", "live-walkthrough.md",
    "full-live-preparation-walkthrough.md",
    "post-ms2-backlog.md",
    "ms2-demo-checklist.md",
    "team-integration.md",
    "ms3-interview-integration.md", "ms3-rag-evaluation.md",
    "ms3-cloud-verification.md",
    "ms4-design.md", "ms4-testing.md", "ms4-verification.md",
}
DIRECTORY_RULES = {
    "src/interviewer": {".py", ".html", ".css", ".js"},
    "config": {".yaml", ".yml"},
    "prompts": {".txt"},
    "resources/corpus": {".yaml", ".yml"},
    "scripts": {".py", ".cjs"},
    "tests": {".py"},
}
EXTRA_FILES = {
    "resources/README.md", "evidence/README.md",
    "tests/view_dimensions_browser.cjs", "tests/ui_progress_browser.cjs",
    "tests/question_map_browser.cjs", "tests/session_state.test.cjs",
    "tests/reviewer_summary.test.cjs", "tests/ms4_readonly_capture.cjs",
    "docs/assets/ms4/scripted-demo-reviewer-desktop.png",
    "docs/assets/ms4/scripted-demo-reviewer-evidence.png",
    "docs/assets/ms4/scripted-demo-evidence-graph.png",
    "docs/assets/ms4/scripted-demo-reviewer-mobile.png",
    "docs/assets/ms4/ms2-wireframe-rendered.png",
    "docs/assets/ms4/scripted-demo-interview-opening.png",
    "docs/assets/ms4/live-completed-reviewer.png",
    "docs/assets/ms4/live-completed-replay.png",
    "tests/browser/package.json", "tests/browser/pnpm-lock.yaml",
    "tests/browser/playwright.config.cjs", "tests/browser/interview.spec.cjs",
    "tests/browser/server.py",
}
EXCLUDED_DIR_NAMES = {
    "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".git",
    ".venv", "venv", "node_modules", "dist", "build", "cache", "runtime",
    "test-results", "playwright-report", "htmlcov",
}
MANIFEST_NAME = "handoff-manifest.json"
LOCAL_BRIEF_NAMES = {"implementation-brief.txt", "vc_interviewer_ms2_codex_brief.txt"}


class ExportError(ValueError):
    """Unsafe input or an existing output prevents export."""


def _check_path(path: Path, root: Path) -> None:
    """Reject symlink files and parents, rather than following links outside the tree."""
    current = root
    if root.is_symlink():
        raise ExportError(f"Project root is a symlink: {root}")
    for part in path.relative_to(root).parts:
        current /= part
        if current.is_symlink():
            raise ExportError(f"Symlinks are not exported: {current.relative_to(root)}")


def selected_files(root: Path, *, headless: bool = False) -> list[Path]:
    """Return relative paths from explicit source rules, never arbitrary tracked files."""
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise ExportError("Project root must be a real directory, not a symlink")
    if not (root / "pyproject.toml").is_file():
        raise ExportError("Project root must contain pyproject.toml")
    selected: set[Path] = set()
    for relative in sorted(ROOT_FILES | EXTRA_FILES | {f"docs/{name}" for name in DOC_FILES}):
        path = root / relative
        _check_path(path, root)
        if path.is_file():
            selected.add(Path(relative))
        elif path.exists():
            raise ExportError(f"Expected a regular source file: {relative}")
    for directory, extensions in DIRECTORY_RULES.items():
        start = root / directory
        _check_path(start, root)
        if not start.exists():
            continue
        if not start.is_dir():
            raise ExportError(f"Expected source directory: {directory}")
        for walk_root, directories, files in os.walk(start, followlinks=False):
            parent = Path(walk_root)
            for name in list(directories):
                child = parent / name
                _check_path(child, root)
                if name in EXCLUDED_DIR_NAMES or name.startswith("."):
                    directories.remove(name)
                elif headless and child.relative_to(root) == Path("src/interviewer/static"):
                    directories.remove(name)
            for name in files:
                path = parent / name
                _check_path(path, root)
                if name.startswith(".") or path.suffix not in extensions or name.lower() in LOCAL_BRIEF_NAMES:
                    continue
                # HTML/CSS/JS are admitted only from the optional UI asset directory.
                relative = path.relative_to(root)
                if directory == "src/interviewer" and path.suffix != ".py":
                    if Path("src/interviewer/static") not in relative.parents:
                        continue
                if not path.is_file():
                    raise ExportError(f"Expected regular file: {relative}")
                selected.add(relative)
    return sorted(selected, key=lambda value: value.as_posix())


def export_handoff(root: Path, *, name: str = "interviewer-source", headless: bool = False) -> dict:
    """Write dist/name and dist/name.zip. Existing outputs are never overwritten."""
    root = Path(root).absolute()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
        raise ExportError("Export name must be 1–64 letters/digits/dots/dashes/underscores, starting with a letter or digit")
    relative_files = selected_files(root, headless=headless)
    output_root = root / "dist"
    output_dir = output_root / name
    archive = output_root / f"{name}.zip"
    for path in (output_root, output_dir, archive):
        _check_path(path, root)
    if output_root.exists() and not output_root.is_dir():
        raise ExportError("dist must be a directory")
    if output_dir.exists() or archive.exists():
        raise ExportError(f"Output already exists; choose a new --name: {name}")

    # Read all allowlisted sources before creating outputs, so broken inputs fail early.
    payloads = []
    for relative in relative_files:
        path = root / relative
        _check_path(path, root)
        content = path.read_bytes()
        payloads.append((relative, content, path.stat().st_mode & 0o777))
    manifest = {
        "schema_version": 1,
        "export_name": name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "headless" if headless else "with_optional_ui",
        "files": [{"path": path.as_posix(), "bytes": len(content),
                   "sha256": hashlib.sha256(content).hexdigest()} for path, content, _ in payloads],
        "exclusions": ["Git history", "environment secrets", "downloaded sources", "databases and applicant state",
                       "model/build caches", "generated evidence and reports", "user-provided implementation brief"],
        "note": "Allowlisted source paths only. This is not a content-level secret scan; review source before sharing. The manifest does not include its own hash.",
    }
    output_root.mkdir(exist_ok=True)
    try:
        output_dir.mkdir()  # Exclusive reservation prevents overwriting another export.
    except FileExistsError as exc:
        raise ExportError(f"Output appeared during export; nothing overwritten: {output_dir}") from exc
    for relative, content, mode in payloads:
        target = output_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        _check_path(target, root)
        with target.open("xb") as handle:
            handle.write(content)
        target.chmod(mode)
    manifest_path = output_dir / MANIFEST_NAME
    with manifest_path.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")
    try:
        with zipfile.ZipFile(archive, mode="x", compression=zipfile.ZIP_DEFLATED) as bundle:
            for relative in [*relative_files, Path(MANIFEST_NAME)]:
                bundle.write(output_dir / relative, arcname=f"{name}/{relative.as_posix()}")
    except FileExistsError as exc:
        raise ExportError(f"Archive appeared during export; source tree is complete and nothing overwritten: {archive}") from exc
    return {"directory": str(output_dir), "archive": str(archive), "files": len(relative_files),
            "mode": manifest["mode"], "manifest": str(manifest_path)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Project source root")
    parser.add_argument("--name", default="interviewer-source", help="New export name under dist/ (never overwritten)")
    parser.add_argument("--headless", action="store_true", help="Omit the optional static HTML/CSS/JS interface")
    args = parser.parse_args(argv)
    try:
        result = export_handoff(args.root, name=args.name, headless=args.headless)
    except (ExportError, OSError) as exc:
        print(f"Export failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

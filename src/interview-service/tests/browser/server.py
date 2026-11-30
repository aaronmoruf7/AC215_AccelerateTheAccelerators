"""Launch a real isolated scripted server for browser tests, without credentials."""

import os
import sys
import tempfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    # Whitelist environment: never inherit cloud credentials, provider overrides,
    # existing state, embedding settings or a frozen corpus from a developer shell.
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "LANG", "TMPDIR")
           if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="interviewer-e2e-") as directory:
        env.update({
            "INTERVIEWER_ROOT": str(root),
            "INTERVIEWER_DATA_DIR": directory,
            "DATABASE_URL": f"sqlite:///{directory}/runtime/test.sqlite",
            "INTERVIEW_MODE": "demo",
            "EMBEDDING_BACKEND": "hash",
            "INTERVIEWER_ORCHESTRATION": "legacy",
            "INTERVIEWER_UI": "on",
            "PYTHONPATH": str(root / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        })
        port = int(os.getenv("BROWSER_PORT", "8765"))
        os.environ.clear()
        os.environ.update(env)
        sys.path.insert(0, str(root / "src"))
        import uvicorn

        uvicorn.run("interviewer.api:app", host="127.0.0.1", port=port, log_level="warning")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

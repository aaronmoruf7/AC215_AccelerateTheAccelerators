"""Resolve checkout assets and writable data at construction time, never at import."""

import os
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[2]


def asset_root(root: Path | str | None = None) -> Path:
    """A root contains config/, prompts/, and the source inventory/cards in data/."""
    return Path(root or os.getenv("INTERVIEWER_ROOT") or SOURCE_ROOT).expanduser().resolve()


def data_root(data_dir: Path | str | None = None, *, root=None) -> Path:
    return Path(
        data_dir or os.getenv("INTERVIEWER_DATA_DIR") or asset_root(root) / "data"
    ).expanduser().resolve()


def database_location(database_url: str | None = None, *, data_dir=None, root=None) -> str:
    return database_url or os.getenv("DATABASE_URL") or (
        f"sqlite:///{data_root(data_dir, root=root) / 'runtime/demo.sqlite'}"
    )

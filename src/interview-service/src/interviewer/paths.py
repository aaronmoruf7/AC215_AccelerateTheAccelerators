"""Resolve checkout assets and writable data at construction time, never at import."""

import os
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[2]


def asset_root(root: Path | str | None = None) -> Path:
    """A root contains config/, prompts/, and tracked resources/corpus/ inputs."""
    return Path(root or os.getenv("INTERVIEWER_ROOT") or SOURCE_ROOT).expanduser().resolve()


def data_root(data_dir: Path | str | None = None, *, root=None) -> Path:
    return Path(
        data_dir or os.getenv("INTERVIEWER_DATA_DIR") or asset_root(root) / "data"
    ).expanduser().resolve()


def _corpus_input_path(relative: str, explicit, *, data_dir=None, root=None) -> Path:
    if explicit is not None:
        # Do not resolve symlinks: the release verifier must still reject them.
        return Path(explicit).expanduser()
    assets = asset_root(root)
    writable = data_root(data_dir, root=assets)
    legacy = assets / "data" / relative
    external = writable / relative
    if writable != (assets / "data").resolve() and external.exists():
        return external
    canonical = assets / "resources/corpus" / relative
    return canonical if canonical.exists() else legacy


def source_inventory_path(
    inventory_path: Path | str | None = None, *, data_dir=None, root=None
) -> Path:
    """Prefer explicit/external inputs, then tracked resources, then legacy assets."""
    return _corpus_input_path("sources.yaml", inventory_path, data_dir=data_dir, root=root)


def corpus_cards_path(
    cards_dir: Path | str | None = None, *, data_dir=None, root=None
) -> Path:
    """Resolve cards independently from writable snapshots and runtime state."""
    return _corpus_input_path("cards", cards_dir, data_dir=data_dir, root=root)


def database_location(database_url: str | None = None, *, data_dir=None, root=None) -> str:
    return database_url or os.getenv("DATABASE_URL") or (
        f"sqlite:///{data_root(data_dir, root=root) / 'runtime/demo.sqlite'}"
    )

"""Paths into the ai-job-search workspace, plus locked atomic writes.

The lock only serializes JobPilot's own writers (API requests, scheduler, run threads). A Claude
Code session in a terminal does not take it, so every write re-reads the file right before
replacing it and touches only what it means to change.
"""

import os
import tempfile
from pathlib import Path

from filelock import FileLock

from app.core.config import settings
from app.core.errors import AppError

# Outside the workspace, so JobPilot never adds untracked files to it
_LOCK = FileLock(str(Path(tempfile.gettempdir()) / "jobpilot-workspace.lock"), timeout=30)


def workspace_lock() -> FileLock:
    return _LOCK


def root() -> Path:
    path = settings.workspace_path
    if not (path / "CLAUDE.md").is_file() or not (path / ".claude").is_dir():
        raise AppError(
            f"No se encontró un workspace de ai-job-search en {path}. "
            "Ajusta WORKSPACE_PATH en backend/.env y reinicia el backend.",
            503,
        )
    return path


def tracker_path() -> Path:
    return root() / "job_search_tracker.csv"


def seen_jobs_path() -> Path:
    return root() / "job_scraper" / "seen_jobs.json"


def skills_dir() -> Path:
    return root() / ".agents" / "skills"


def assistant_dir() -> Path:
    return root() / ".claude" / "skills" / "job-application-assistant"


def search_queries_path() -> Path:
    return root() / ".claude" / "skills" / "job-scraper" / "search-queries.md"


def resolve_inside(relative: str) -> Path:
    """A workspace-relative path that cannot escape the workspace (for file downloads)."""
    base = root().resolve()
    target = (base / relative).resolve()
    if base != target and base not in target.parents:
        raise AppError("Ruta fuera del workspace", 400)
    return target


def write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        # newline="" keeps the line endings exactly as given
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise

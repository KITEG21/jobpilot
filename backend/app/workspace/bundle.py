"""Create, import and export JobPilot's data: the workspace folder plus the app database.

A new workspace starts as a copy of engine/. An export is a .zip holding `workspace/` and
`jobpilot.db`; an import accepts that zip, or a plain ai-job-search workspace (folder or zip).
"""

import logging
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import zipfile
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

from app.core.config import settings
from app.core.errors import AppError

log = logging.getLogger(__name__)

# Never copied: version control, installed dependencies, caches, LaTeX build leftovers
EXCLUDE_DIRS = {".git", ".github", "node_modules", "__pycache__", ".pytest_cache", ".venv", "venv", "tests"}
EXCLUDE_FILES = ["*.stackdump", "*.pyc", "*.aux", "*.log", "*.out", "*.fls", "*.fdb_latexmk", "*.synctex.gz", "seen_jobs.json.bak-*"]
DB_NAME = "jobpilot.db"


def _is_workspace(path: Path) -> bool:
    return (path / "CLAUDE.md").is_file() and (path / ".claude").is_dir()


def _skip(rel: Path) -> bool:
    return any(part in EXCLUDE_DIRS for part in rel.parts[:-1]) or rel.name in EXCLUDE_DIRS or any(fnmatch(rel.name, p) for p in EXCLUDE_FILES)


def _files(root: Path):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_file() and not _skip(rel):
            yield path, rel


def _copy_tree(src: Path, dst: Path) -> int:
    count = 0
    for path, rel in _files(src):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        count += 1
    return count


def db_path() -> Path | None:
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        return None
    return Path(url.removeprefix("sqlite:///")).resolve()


def install_portal_clis(workspace: Path) -> None:
    """Install the portal CLIs' dependencies (bun). Best effort: portals report a clear error otherwise."""
    try:
        proc = subprocess.run(
            [settings.python_cmd, "tools/install_portal_clis.py"],
            cwd=workspace, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
        )
        if proc.returncode != 0:
            log.warning("install_portal_clis: %s", (proc.stdout + proc.stderr).strip()[-600:])
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("could not install portal CLIs: %s", e)


def bootstrap(background: bool = True) -> bool:
    """Create the workspace from engine/ when it does not exist yet. Returns True when it did."""
    ws = settings.workspace_path
    if _is_workspace(ws):
        return False
    if ws.exists() and any(ws.iterdir()):
        log.warning("%s exists but is not a workspace; leaving it alone", ws)
        return False
    if not _is_workspace(settings.engine_path):
        log.warning("engine not found at %s; cannot create the workspace", settings.engine_path)
        return False
    n = _copy_tree(settings.engine_path, ws)
    log.info("created workspace %s from engine (%d files)", ws, n)
    if background:
        # At app startup: install in the background instead of delaying it
        threading.Thread(target=install_portal_clis, args=(ws,), name="portal-install", daemon=True).start()
    else:
        install_portal_clis(ws)
    return True


# Engine files JobPilot itself owns: kept in sync from engine/ into the workspace on every start, so an
# existing workspace gets new JobPilot workflows. The rest of the workspace is the candidate's.
OWNED_FILES = [".claude/commands/redraft.md"]


def sync_owned() -> list[str]:
    ws = settings.workspace_path
    if not _is_workspace(ws):
        return []
    synced = []
    for rel in OWNED_FILES:
        src, dst = settings.engine_path / rel, ws / rel
        if src.is_file() and (not dst.is_file() or dst.read_bytes() != src.read_bytes()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            synced.append(rel)
    return synced


def _backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.bak-{stamp}")
    path.rename(target)
    return target


def import_data(source: Path, force: bool = False) -> dict:
    """Replace the workspace (and the database, if the source has one) with `source`.

    Run with the backend stopped: the database file is swapped in place.
    """
    source = source.resolve()
    if not source.exists():
        raise AppError(f"No existe {source}", 404)
    ws = settings.workspace_path
    if _is_workspace(ws) and not force:
        raise AppError(f"There is already a workspace at {ws}. Use --force: the current one is renamed to .bak-<date>.", 409)

    with tempfile.TemporaryDirectory() as tmp:
        root = source
        if source.is_file():
            if not zipfile.is_zipfile(source):
                raise AppError(f"{source} is neither a folder nor a .zip", 400)
            with zipfile.ZipFile(source) as zf:
                zf.extractall(tmp)
            root = Path(tmp)
        # An export package holds workspace/ + jobpilot.db; otherwise the root itself is the workspace
        ws_src = root / "workspace" if _is_workspace(root / "workspace") else root
        if not _is_workspace(ws_src):
            raise AppError(f"{source} does not contain a workspace (CLAUDE.md or .claude/ is missing)", 400)

        result: dict = {"workspace": str(ws)}
        if ws.exists():
            result["workspace_backup"] = str(_backup(ws))
        result["files"] = _copy_tree(ws_src, ws)

        db_src = root / DB_NAME
        target_db = db_path()
        if db_src.is_file() and target_db:
            if target_db.exists():
                result["db_backup"] = str(_backup(target_db))
            shutil.copy2(db_src, target_db)
            result["database"] = str(target_db)

    install_portal_clis(ws)
    return result


def export_data(dest: Path) -> Path:
    """Write workspace/ + a consistent snapshot of the database to a .zip at `dest`."""
    ws = settings.workspace_path
    if not _is_workspace(ws):
        raise AppError(f"No workspace at {ws}", 503)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, rel in _files(ws):
            zf.write(path, Path("workspace") / rel)
        db = db_path()
        if db and db.exists():
            # The backup API gives a consistent copy even while the app is writing
            with tempfile.TemporaryDirectory() as tmp:
                snap = Path(tmp) / DB_NAME
                src, out = sqlite3.connect(db), sqlite3.connect(snap)
                try:
                    src.backup(out)
                finally:
                    src.close()
                    out.close()
                zf.write(snap, DB_NAME)
    return dest

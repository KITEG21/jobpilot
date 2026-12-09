"""job_scraper/seen_jobs.json: read with an mtime cache; writes go through the workspace's own
tools (scrape_state.py store, rank_state.py apply/sweep) except simple status edits made in the UI."""

import json
import threading
from pathlib import Path

from app.core.errors import AppError, NotFound
from app.workspace import files

# Statuses JobPilot may set by hand; ranked/unreachable come only from rank_state.py
MANUAL_STATUSES = ("new", "skipped", "expired")

_cache: dict = {"mtime": None, "path": None, "doc": None}
_cache_lock = threading.Lock()


def _load(path: Path) -> dict:
    if not path.is_file():
        return {"seen": {}}
    mtime = path.stat().st_mtime_ns
    with _cache_lock:
        if _cache["path"] == path and _cache["mtime"] == mtime:
            return _cache["doc"]
        doc = json.loads(path.read_text(encoding="utf-8"))
        _cache.update(mtime=mtime, path=path, doc=doc)
        return doc


def _seen(doc: dict) -> dict:
    return doc.get("seen") if isinstance(doc, dict) and "seen" in doc else doc


def all_jobs() -> dict[str, dict]:
    return _seen(_load(files.seen_jobs_path()))


def get(key: str) -> dict:
    job = all_jobs().get(key)
    if job is None:
        raise NotFound("Oferta no encontrada")
    return {"key": key, **job}


def query(
    status: list[str] | None = None,
    portal: str | None = None,
    text: str | None = None,
    min_score: int | None = None,
    keys: set[str] | None = None,
) -> list[dict]:
    text = (text or "").casefold().strip()
    out = []
    for key, job in all_jobs().items():
        if not isinstance(job, dict):
            continue
        if keys is not None and key not in keys:
            continue
        if status and job.get("status") not in status:
            continue
        if portal and job.get("portal") != portal:
            continue
        if min_score is not None and (job.get("rank_score") or 0) < min_score:
            continue
        if text and text not in f"{job.get('title', '')} {job.get('company', '')} {job.get('location', '')}".casefold():
            continue
        out.append({"key": key, **job})
    # Ranked first by score, then the newest
    out.sort(key=lambda j: (-(j.get("rank_score") or -1), j.get("first_seen") or ""), reverse=False)
    return out


def set_status(key: str, status: str, reason: str | None = None) -> dict:
    if status not in MANUAL_STATUSES:
        raise AppError(f"Estado no válido: {status}", 422)
    path = files.seen_jobs_path()
    with files.workspace_lock():
        doc = json.loads(path.read_text(encoding="utf-8"))
        seen = _seen(doc)
        if key not in seen:
            raise NotFound("Oferta no encontrada")
        seen[key]["status"] = status
        if status == "skipped" and reason:
            seen[key]["skip_reason"] = reason
        # Same serialization as rank_state.save_state, so diffs stay minimal
        files.write_atomic(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        return {"key": key, **seen[key]}


def set_posting_file(key: str, relative: str) -> dict:
    """Link the posting text the candidate pasted (documents/postings/) to the entry."""
    path = files.seen_jobs_path()
    with files.workspace_lock():
        doc = json.loads(path.read_text(encoding="utf-8"))
        seen = _seen(doc)
        if key not in seen:
            raise NotFound("Oferta no encontrada")
        seen[key]["posting_file"] = relative
        files.write_atomic(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        return {"key": key, **seen[key]}


def stats() -> dict:
    counts: dict[str, int] = {}
    portals: dict[str, int] = {}
    for job in all_jobs().values():
        if isinstance(job, dict):
            counts[job.get("status", "?")] = counts.get(job.get("status", "?"), 0) + 1
            if job.get("status") in ("new", "ranked"):
                portals[job.get("portal") or "?"] = portals.get(job.get("portal") or "?", 0) + 1
    return {"by_status": counts, "open_by_portal": portals}

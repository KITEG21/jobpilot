"""Moving a posting through the pipeline from the Jobs page (or the chat): it gets a tracker row on demand, so the
candidate can set its status or prepare the interview without going through /apply first."""

from datetime import date

from app.core.errors import AppError
from app.workspace import seen_jobs, tools, tracker


def find_row(job: dict) -> dict | None:
    """The tracker row of this posting (company + role, as rank_state.tracker_pairs compares)."""
    pair = (tools.norm(job.get("company")), tools.norm(job.get("title")))
    return next((r for r in tracker.read_rows() if (tools.norm(r.get("company")), tools.norm(r.get("role"))) == pair), None)


def ensure_row(job_key: str) -> dict:
    """The posting's tracker row; a `drafted` one is created when it has none."""
    job = seen_jobs.get(job_key)
    if row := find_row(job):
        return row
    tracker.append_row({
        "date": date.today().isoformat(), "company": job["company"], "role": job["title"], "channel": "portal",
        "status": "drafted", "fit_rating": str(job.get("rank_score") or ""), "source": job["url"],
        "deadline": job.get("deadline") or "", "notes": "added from JobPilot",
    })
    return tracker.read_rows()[-1]


def set_stage(job_key: str, status: str | None, note: str | None = None) -> dict:
    """Set the tracker status (and/or add a note) of a posting, creating its row if needed."""
    if status is None and not (note or "").strip():
        raise AppError("Give a status or a note", 422)
    row = ensure_row(job_key)
    return tracker.update_row(row["id"], status if status != row["status"] else None, (note or "").strip() or None)

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.errors import AppError
from app.features.interview import service as interview
from app.features.jobs import intake, pipeline
from app.features.runs import manager
from app.features.search_profiles.service import profile_job_keys
from app.workspace import seen_jobs, tools, tracker

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

# The Jobs list's orders; postings without the value go last in every one
SORTS = {
    "score": (lambda j: j.get("rank_score"), True),
    "posted": (lambda j: j.get("posted_date"), True),
    "added": (lambda j: j.get("first_seen"), True),
    "deadline": (lambda j: j.get("deadline"), False),
    "company": (lambda j: (j.get("company") or "").casefold() or None, False),
}


def sort_jobs(jobs: list[dict], sort: str) -> list[dict]:
    if sort not in SORTS:
        raise AppError(f"Invalid sort: {sort}", 422)
    value, descending = SORTS[sort]
    known = sorted((j for j in jobs if value(j) is not None), key=value, reverse=descending)
    return known + [j for j in jobs if value(j) is None]


@router.get("")
def list_jobs(
    status: list[str] = Query(default=["new", "ranked"]),
    portal: str | None = None,
    q: str | None = None,
    min_score: int | None = None,
    profile_id: int | None = None,
    application: str | None = None,
    sort: str = "score",
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    """`application`: the posting's row in the tracker. "not_applied" (no row, or only drafted), "untracked", "sent"
    (any status after drafted), or one tracker status. Every item carries its tracker status as `application`.
    `sort`: score (best first), posted / added (newest first), deadline (soonest first) or company (A-Z)."""
    keys = profile_job_keys(db, profile_id) if profile_id else None
    jobs = seen_jobs.query(status=status or None, portal=portal, text=q, min_score=min_score, keys=keys)
    lookup = tracker.application_lookup()
    for job in jobs:
        job["application"] = lookup(job)
    if application:
        jobs = [j for j in jobs if tracker.matches_application(j["application"], application)]
    jobs = sort_jobs(jobs, sort)
    return {"total": len(jobs), "items": jobs[offset : offset + limit]}


class IntakeIn(BaseModel):
    url: str = ""
    title: str = ""
    company: str = ""
    text: str = ""
    rank: bool = True


@router.post("/intake")
def add_by_link(body: IntakeIn):
    """Add a posting from its link or its pasted text; the run summary carries its key, for the next step of the flow."""
    def fn(lr):
        with SessionLocal() as db:
            return intake.add(db, lr, body.url, body.title, body.company, body.text, body.rank)

    title = "Add job by link" if body.url.strip() else "Add job by text"
    return {"run_id": manager.start_task("intake", title, fn)}


@router.get("/stats")
def stats():
    return seen_jobs.stats()


@router.get("/{key}")
def get_job(key: str):
    job = seen_jobs.get(key)
    # Is it already in the tracker? (company+role, as rank_state.tracker_pairs compares)
    pair = (tools.norm(job.get("company")), tools.norm(job.get("title")))
    job["tracker"] = next(
        (r for r in tracker.read_rows() if (tools.norm(r.get("company")), tools.norm(r.get("role"))) == pair), None
    )
    return job


class StatusIn(BaseModel):
    status: str
    reason: str | None = None


@router.put("/{key}/status")
def set_status(key: str, body: StatusIn):
    return seen_jobs.set_status(key, body.status, body.reason)


class StageIn(BaseModel):
    status: str | None = None
    note: str | None = None


@router.post("/{key}/stage")
def set_stage(key: str, body: StageIn):
    """Tracker status / note of a posting; its tracker row is created (as `drafted`) when it has none."""
    return pipeline.set_stage(key, body.status, body.note)


@router.post("/{key}/interview")
def prepare_interview(key: str, db: Session = Depends(get_db)):
    """The interview preparation chat of this posting (its first turn starts when it is new)."""
    return interview.open_chat(db, "", "", key)

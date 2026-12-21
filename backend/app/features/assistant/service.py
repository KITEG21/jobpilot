"""The chat assistant: the candidate says what they want ("descarta las de menos de 50", "prepara la candidatura de
Acme", "pasa la oferta de Beta a entrevista") and JobPilot does it.

Each message becomes a reply plus a list of actions chosen by the AI; the code validates every action against the real
data (job keys, tracker rows, statuses) and runs only the ones in ACTIONS. Nothing here submits an application: applying only
opens the form for review, exactly like the Apply page. Profile edits are small structured changes (profile_edits.py)
saved to profile.json with a backup; regenerating the CV and engine files stays a separate, explicit action.
"""

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai import registry
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import AppError
from app.features.applications import service as applications
from app.features.assistant import profile_edits
from app.features.assistant.profile_edits import ProfileEdit
from app.features.candidate import service as candidate
from app.features.interview import service as interview
from app.features.jobs import intake, pipeline
from app.features.ranking import service as ranking
from app.features.runs import manager
from app.features.runs.manager import LiveRun
from app.features.search_profiles.models import SearchProfile
from app.features.search_profiles.service import start_run
from app.workspace import seen_jobs, tracker

HISTORY = 12
MAX_KEYS = 50
PAGES = {
    "dashboard": "/", "jobs": "/jobs", "search-profiles": "/search-profiles", "profile": "/profile", "pipeline": "/pipeline",
    "apply": "/apply", "portals": "/portals", "agents": "/agents", "settings": "/settings",
}

ActionType = Literal["set_job_status", "set_stage", "start_apply", "prepare_interview", "rank_jobs", "run_search_profile",
                     "add_job_by_link", "open_page", "edit_profile", "apply_profile"]


class Action(BaseModel):
    type: ActionType = Field(description=(
        "set_job_status: discard ('skipped'), reopen ('new') or mark 'expired' the postings in job_keys. "
        "set_stage: tracker status and/or note of job_key (created as a draft when it is not in the tracker yet). "
        "start_apply: open the application form of job_key for review (never submits). "
        "prepare_interview: run /interview for job_key. "
        "rank_jobs: score the postings in job_keys with AI. "
        "run_search_profile: run the saved search profile_id now. "
        "add_job_by_link: add the posting at url. "
        "open_page: take the candidate to a page of the app. "
        "edit_profile: change the candidate's profile with `edits` (new skills, a bullet, a project, a certification...). "
        "apply_profile: regenerate the CV and engine files from the saved profile."))
    job_key: str | None = Field(None, description="A key copied exactly from the jobs list; for single-job actions")
    job_keys: list[str] | None = Field(None, description="Keys copied exactly from the jobs list; for set_job_status and rank_jobs")
    status: str | None = Field(None, description=(
        "set_job_status: new | skipped | expired. set_stage: drafted | applied | interview | offer | hired | rejected | "
        "no_response | offer_declined | withdrawn"))
    note: str | None = Field(None, description="set_stage: a short note for the tracker (no commas or quotes)")
    profile_id: int | None = Field(None, description="run_search_profile: id from the search profiles list")
    url: str | None = Field(None, description="add_job_by_link: the full posting URL")
    page: str | None = Field(None, description="open_page: " + " | ".join(PAGES))
    edits: list[ProfileEdit] | None = Field(None, description="edit_profile: the changes, in order")


class AssistantReply(BaseModel):
    reply: str = Field(description="Your answer: what you did or will do, or the question you need answered. Short, plain, "
                                   "no Markdown headings")
    actions: list[Action] = Field(description="What to run now; empty when you only answer or need to ask something first")
    suggestions: list[str] = Field(description="2-4 next requests the candidate could make, in their voice and language, short")


SYSTEM = """You are JobPilot's assistant: the candidate chats with you to run their job search. You change things ONLY by
returning actions; the app runs them and shows the candidate the outcome.

Rules:
- Use job keys, tracker row ids and search profile ids exactly as listed below; never invent one. A posting that is not
  listed can only be added with add_job_by_link (needs its URL).
- Act when the request is clear. When it is ambiguous (several postings match, no status named), ask in `reply` and
  return no actions. Never act on a posting the candidate did not clearly refer to.
- You cannot submit an application: start_apply only opens the form so the candidate reviews it.
- PROFILE: when the candidate tells you something about themselves ("I have these skills X from company Y", "I got
  certified in Z", "at Acme I cut costs by 30%"), record it with edit_profile. Only what they stated: never invent a
  skill, metric, tool or date, and never fill gaps yourself. Keep the profile optimized: put skills in the existing
  category that fits (a new one only when none does), use the standard name of each technology, do not repeat what the
  profile already has, write bullets as achievements (verb + what + stated result), and add the evidence to the right
  role when the candidate said where they used the skills. If the role they mention is not in the profile, or the
  request is vague, ask. After editing, say what changed and that the CV is regenerated with apply_profile (or 'My
  profile → Apply'); run apply_profile only when the candidate asks. You cannot edit the CV's design: point to 'My profile'.
- Moving to 'interview', 'offer' or a closed status is the candidate's decision: do it only when they say so.
- Do not repeat an action the conversation shows already done. For questions about the data (what is best ranked, what
  closes soon) answer from the lists, with no actions.
- Describe what you are doing in the past or present tense, in the candidate's language ({language} by default)."""


def _path():
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings.data_dir / "assistant_chat.json"


def _messages() -> list[dict]:
    path = _path()
    return json.loads(path.read_text(encoding="utf-8")).get("messages", []) if path.is_file() else []


def _save(messages: list[dict]) -> None:
    _path().write_text(json.dumps({"messages": messages[-200:]}, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# --- the data the model sees ---


def _context(db: Session) -> str:
    jobs = seen_jobs.query(status=["new", "ranked"])[:30]
    lines = ["OPEN JOBS (key | title | company | status | score | deadline):"]
    lines += [f"{j['key']} | {j['title']} | {j['company']} | {j.get('status')} | {j.get('rank_score', '-')} | {j.get('deadline') or '-'}"
              for j in jobs]
    lines.append(f"({len(seen_jobs.query(status=['new', 'ranked']))} open jobs in total; the best-ranked are listed)")
    lines.append("\nTRACKER, not closed (id | company | role | status):")
    lines += [f"{r['id']} | {r['company']} | {r['role']} | {r['status']}" for r in tracker.read_rows() if not r["is_final"]][-30:]
    lines.append("\nSEARCH PROFILES (id | name):")
    lines += [f"{p.id} | {p.name}" for p in db.query(SearchProfile).filter(SearchProfile.active.is_(True))]
    profile = candidate.load()
    lines.append("\nCANDIDATE PROFILE:\n" + (profile_edits.view(profile) if profile else "(none yet: edit_profile is not possible)"))
    return "\n".join(lines)


# --- actions ---


def _keys(action: Action, limit: int = MAX_KEYS) -> list[str]:
    keys = list(dict.fromkeys([*(action.job_keys or []), *([action.job_key] if action.job_key else [])]))
    known = seen_jobs.all_jobs()
    missing = [k for k in keys if k not in known]
    if missing or not keys:
        raise AppError("I could not find that posting in your list" if missing else "No posting was given", 422)
    return keys[:limit]


def _one(action: Action) -> str:
    keys = _keys(action, 1)
    return keys[0]


def _label(key: str) -> str:
    job = seen_jobs.get(key)
    return f"{job['title']} · {job['company']}"


def _set_job_status(db: Session, a: Action) -> dict:
    if a.status not in seen_jobs.MANUAL_STATUSES:
        raise AppError(f"Invalid posting status: {a.status}", 422)
    keys = _keys(a)
    for key in keys:
        seen_jobs.set_status(key, a.status, "discarded from the chat" if a.status == "skipped" else None)
    verb = {"skipped": "Discarded", "new": "Reopened", "expired": "Marked as expired"}[a.status]
    return {"label": f"{verb} {len(keys)} posting{'s' if len(keys) != 1 else ''}" + (f": {_label(keys[0])}" if len(keys) == 1 else "")}


def _set_stage(db: Session, a: Action) -> dict:
    if a.status is not None and a.status not in tracker.STATUSES:
        raise AppError(f"Invalid status: {a.status}", 422)
    key = _one(a)
    row = pipeline.set_stage(key, a.status, a.note)
    return {"label": f"{_label(key)}: {row['status']}" + (f" (note: {a.note})" if a.note else ""), "link": "/pipeline"}


def _start_apply(db: Session, a: Action) -> dict:
    key = _one(a)
    session = applications.create(db, key, None, None, None, None)
    run_id = applications.start(session.id)
    return {"label": f"Opening the application form: {_label(key)}", "link": f"/apply?session={session.id}", "run_id": run_id}


def _prepare_interview(db: Session, a: Action) -> dict:
    key = _one(a)
    chat = interview.open_chat(db, "", "", key)
    return {"label": f"Preparing the interview: {_label(key)}", "link": f"/interview?chat={chat['id']}"}


def _rank_jobs(db: Session, a: Action) -> dict:
    keys = _keys(a)

    def fn(lr: LiveRun):
        with SessionLocal() as session:
            return ranking.triage(session, keys, len(keys), lr, None)

    return {"label": f"Ranking {len(keys)} posting{'s' if len(keys) != 1 else ''} with AI",
            "run_id": manager.start_task("rank", f"Triage of {len(keys)} jobs (chat)", fn)}


def _run_search_profile(db: Session, a: Action) -> dict:
    profile = db.get(SearchProfile, a.profile_id) if a.profile_id is not None else None
    if not profile:
        raise AppError("I could not find that search profile", 422)
    return {"label": f"Running the search profile “{profile.name}”", "run_id": start_run(profile)}


def _add_job_by_link(db: Session, a: Action) -> dict:
    url = (a.url or "").strip()
    if not url.startswith("http"):
        raise AppError("The posting link is missing", 422)

    def fn(lr: LiveRun):
        with SessionLocal() as session:
            return intake.add(session, lr, url, rank=True)

    return {"label": f"Adding the posting: {url}", "run_id": manager.start_task("intake", "Add job by link (chat)", fn), "link": "/jobs"}


def _open_page(db: Session, a: Action) -> dict:
    if a.page not in PAGES:
        raise AppError(f"Unknown page: {a.page}", 422)
    return {"label": f"Open {a.page}", "link": PAGES[a.page]}


def _edit_profile(db: Session, a: Action) -> dict:
    if not a.edits:
        raise AppError("There was no profile change to make", 422)
    result = profile_edits.apply(a.edits[:12])
    if not result["done"]:
        raise AppError("; ".join(result["failed"]) or "Nothing changed in the profile", 422)
    label = "Profile updated: " + "; ".join(result["done"])
    return {"label": label + (f" (skipped: {'; '.join(result['failed'])})" if result["failed"] else ""), "link": "/profile"}


def _apply_profile(db: Session, a: Action) -> dict:
    status = candidate.status()
    if not status["exists"]:
        raise AppError("There is no profile yet", 422)
    if status["drift"]:
        raise AppError("The engine files changed since JobPilot last wrote them: review them in 'My profile' before applying", 422)
    return {"label": "Applying the profile to the engine and recompiling the CV",
            "run_id": manager.start_task("profile", "Apply profile (chat)", candidate.apply), "link": "/profile"}


ACTIONS = {
    "set_job_status": _set_job_status, "set_stage": _set_stage, "start_apply": _start_apply,
    "prepare_interview": _prepare_interview, "rank_jobs": _rank_jobs, "run_search_profile": _run_search_profile,
    "add_job_by_link": _add_job_by_link, "open_page": _open_page, "edit_profile": _edit_profile, "apply_profile": _apply_profile,
}


def execute(db: Session, action: Action) -> dict:
    """Run one action; a failure is reported to the candidate and never stops the others."""
    try:
        return {"type": action.type, "ok": True, **ACTIONS[action.type](db, action)}
    except AppError as e:
        return {"type": action.type, "ok": False, "label": e.message}
    except Exception as e:  # noqa: BLE001 - e.g. a workflow agent that is not installed
        return {"type": action.type, "ok": False, "label": getattr(e, "message", None) or str(e)}


# --- chat ---


def chat(message: str, lr: LiveRun, provider: str | None = None) -> dict:
    messages = _messages()
    history = "\n".join(f"{m['role']}: {m['text']}" for m in messages[-HISTORY:])
    with SessionLocal() as db:
        prompt = f"<data>\n{_context(db)}\n</data>\n\nCONVERSATION SO FAR:\n{history or '(none)'}\n\nCANDIDATE: {message}"
        lr.emit("info", "Thinking…")
        reply, model = registry.complete_json(db, "assistant", SYSTEM.replace("{language}", settings.report_language),
                                              prompt, AssistantReply, provider)
        results = []
        for action in reply.actions[:8]:
            lr.emit("info", f"Running {action.type}…")
            results.append(execute(db, action))
    messages.append({"role": "user", "text": message, "at": _now()})
    messages.append({"role": "assistant", "text": reply.reply, "actions": results, "suggestions": reply.suggestions,
                     "model": model, "at": _now()})
    _save(messages)
    lr.emit("result", reply.reply)
    return {"actions": len(results)}


def state() -> dict:
    messages = _messages()
    last = next((m.get("suggestions") or [] for m in reversed(messages) if m["role"] == "assistant"), [])
    return {"messages": messages[-60:], "suggestions": last}


def clear() -> None:
    _save([])

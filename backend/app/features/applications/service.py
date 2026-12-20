"""Assisted applying: open the form in the visible browser, fill what can be grounded, stop for review.

The engine per site comes from the automation settings (browser_agent.config): JobPilot's Playwright code first,
and Claude Code in the browser only for what the code cannot do (browser_agent.agent), so agent tokens go to the
hard steps only. By default nothing is submitted without the candidate; with `auto_submit` on (the candidate's
standing choice in the UI), JobPilot and the agent submit forms whose required fields are all grounded.
JobPilot never solves CAPTCHAs and never answers demographic questions beyond an explicit "prefer not to say".
"""

import re
import time
import webbrowser
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import AppError, NotFound
from app.features.applications import browser, forms, navigate
from app.features.applications.answers import answer_fields
from app.features.applications.models import ApplySession
from app.features.browser_agent import agent, briefs
from app.features.browser_agent import config as automation
from app.features.jobs.intake import is_manual_url
from app.features.profile_audit.importers import read_document
from app.features.ranking.service import fetch_posting
from app.features.runs import manager
from app.features.runs.manager import LiveRun
from app.workspace import files, seen_jobs, tools, tracker

SCREENS = settings.data_dir / "screens"
# How long to wait for the candidate to pass a verification page or sign in
HUMAN_WAIT_SECONDS = 600
MAX_APPLY_CLICKS = 3


# --- documents ---


def pdf_for(relative: str | None) -> str | None:
    """The tracker names the .tex the framework wrote; the PDF it compiled sits next to it."""
    if not relative:
        return None
    path = files.resolve_inside(relative)
    for candidate in (path, path.with_suffix(".pdf")):
        if candidate.is_file() and candidate.suffix.lower() == ".pdf":
            return str(candidate.relative_to(files.root())).replace("\\", "/")
    return None


def list_documents() -> dict[str, list[str]]:
    root = files.root()

    def pdfs(folder: str) -> list[str]:
        base = root / folder
        if not base.is_dir():
            return []
        found = sorted(base.rglob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [str(p.relative_to(root)).replace("\\", "/") for p in found[:200]]

    return {"cv": pdfs("cv") + pdfs("documents/cv"), "cover": pdfs("cover_letters")}


# --- sessions ---


def create(db: Session, job_key: str | None, tracker_row: int | None, url: str | None,
           cv_file: str | None, cover_file: str | None) -> ApplySession:
    company = role = ""
    row = None
    if tracker_row is not None:
        rows = tracker.read_rows()
        if not 0 <= tracker_row < len(rows):
            raise NotFound("Tracker row not found")
        row = rows[tracker_row]
        company, role, url = row["company"], row["role"], url or row.get("source")
    if job_key:
        job = seen_jobs.get(job_key)
        company, role, url = company or job["company"], role or job["title"], url or job["url"]
        if row is None:
            pair = (tools.norm(job["company"]), tools.norm(job["title"]))
            row = next((r for r in tracker.read_rows() if (tools.norm(r["company"]), tools.norm(r["role"])) == pair), None)
            tracker_row = row["id"] if row else None
    if not url or not url.startswith("http"):
        raise AppError("The posting URL is missing", 422)
    if is_manual_url(url):
        raise AppError("This job was added from its text, so there is no form to open: paste the link of its application "
                       "page in Apply → “Start an application”", 422)
    session = ApplySession(
        job_key=job_key, tracker_row=tracker_row, company=company or "?", role=role or "?",
        url=url, form_url=forms.apply_url(url), ats=forms.detect_ats(url), status="opening",
        cv_file=cv_file or pdf_for(row.get("cv_file") if row else None),
        cover_file=cover_file or pdf_for(row.get("cover_letter_file") if row else None),
        fields=[],
    )
    db.add(session)
    db.commit()
    return session


def _get(db: Session, session_id: int) -> ApplySession:
    s = db.get(ApplySession, session_id)
    if not s:
        raise NotFound("Application session not found")
    return s


def _abs(relative: str | None) -> Path | None:
    return files.resolve_inside(relative) if relative else None


def _screenshot(session_id: int):
    def shoot(w: browser.BrowserWorker) -> bool:
        page = w.pages.get(session_id)
        if not page or page.is_closed():
            return False
        SCREENS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SCREENS / f"{session_id}.png"), full_page=True, timeout=30000)
        return True

    return shoot


def _reach_form(db: Session, s: ApplySession, lr: LiveRun, human_wait: int = HUMAN_WAIT_SECONDS) -> str | None:
    """Walk from the posting to its form: reject cookie banners, click «Apply», follow new tabs, and wait
    for the candidate on verification pages and sign-ins (up to `human_wait` seconds). Returns the blocker it
    gave up waiting on, or None when a form is in view or nothing more can be done automatically."""
    clicks = cookie_clicks = 0
    visited: set[str] = set()
    waiting: str | None = None
    deadline = 0.0
    s.message = None
    db.commit()

    def look(w: browser.BrowserWorker):
        page = w.page_for(s.id, s.form_url)
        state = navigate.inspect(page)
        # A banner that does not go away after two tries is left to the candidate
        rejected = navigate.reject_cookies(page) if not state.blocker and cookie_clicks < 2 else None
        return state, rejected

    while not lr.cancel.is_set():
        state, rejected = browser.run(look)
        if rejected:
            cookie_clicks += 1
            lr.emit("text", f"Cookie banner: clicked '{rejected}' (necessary only)")
            continue
        if state.blocker:
            if waiting != state.blocker:
                waiting, deadline = state.blocker, time.time() + human_wait
                s.message, s.captcha = navigate.BLOCKER_MESSAGE[state.blocker], state.blocker == "challenge"
                db.commit()
                lr.emit("info", s.message)
                browser.run(lambda w: w.page_for(s.id).bring_to_front())
            if time.time() > deadline:
                if human_wait:
                    lr.emit("info", "Still waiting in the window. When you are done, click 'Re-read form'.")
                return state.blocker
            time.sleep(3)
            continue
        if waiting:
            lr.emit("text", "Done, continuing." if waiting == "login" else "Verification passed, continuing.")
            waiting, s.message, s.captcha = None, None, False
            db.commit()
        if state.has_form or clicks >= MAX_APPLY_CLICKS:
            return None

        def to_ats(w: browser.BrowserWorker):
            page = w.page_for(s.id, s.form_url)
            url = navigate.find_ats_link(page)
            if not url or url in visited:
                return None
            url = forms.apply_url(url)
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            return url

        # The real form usually lives on an ATS (Greenhouse, Lever…): go there directly when the page links it
        if ats_url := browser.run(to_ats, timeout=90):
            visited.add(ats_url)
            clicks += 1
            s.form_url, s.ats = ats_url, forms.detect_ats(ats_url)
            db.commit()
            lr.emit("text", f"The form is on {s.ats}: going straight there → {ats_url}")
            continue

        def apply(w: browser.BrowserWorker):
            result = navigate.click_apply(w.page_for(s.id, s.form_url))
            if result is None:
                return None
            label, page = result
            w.pages[s.id] = page  # «Apply» may open the form in a new tab
            return label, page.url

        clicked = browser.run(apply, timeout=90)
        if clicked is None:
            return None
        clicks += 1
        lr.emit("text", f"Clicked '{clicked[0]}' to open the application → {clicked[1]}")
    return None


def _scan_and_fill(db: Session, s: ApplySession, lr: LiveRun, keep: dict[tuple[str, str], dict] | None = None,
                   cfg: automation.AutomationSettings | None = None, human_wait: int = HUMAN_WAIT_SECONDS) -> str | None:
    """Reach the form, read it, plan values, ask the AI for the rest, fill, screenshot. Returns the blocker the
    form was stuck behind, if any."""
    blocker = _reach_form(db, s, lr, human_wait)
    if lr.cancel.is_set() or blocker:  # e.g. the candidate moved on to their own browser
        return blocker

    def scan(w: browser.BrowserWorker):
        page = w.page_for(s.id, s.form_url)
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:  # noqa: BLE001 - busy pages never go idle; the DOM is enough
            pass
        fields, captcha = forms.extract_fields(page)
        body = page.inner_text("body", timeout=10000) if page.locator("body").count() else ""
        return fields, captcha, body, page.url, page.title()

    fields, captcha, body, current_url, title = browser.run(scan)
    if (s.company == "?" or s.role == "?") and title:
        role, company = forms.title_parts(title)
        s.role = role if s.role == "?" else s.role
        s.company = company or s.company
    lr.emit("text", f"{len(fields)} fields on {current_url}" + (" · CAPTCHA detected" if captcha else ""))
    if not fields:
        s.message = ("No form found. If another step is needed (signing in, choosing a CV, clicking a "
                     "button), do it in the browser window and then click 'Re-read form'.")
        lr.emit("info", s.message)

    cand = forms.candidate()
    forms.plan_fields(fields, cand, _abs(s.cv_file), _abs(s.cover_file))
    if cfg:
        apply_policy(fields, cfg)
    if keep:
        # A re-scan keeps what the candidate (or an earlier pass) already decided for the same question
        for f in fields:
            old = keep.get((f.kind, f.label))
            if old and old.get("value") and old.get("source") in ("edited", "ai"):
                f.value, f.source, f.note = old["value"], old["source"], old.get("note", "")

    pending = [f for f in fields if f.source == "unknown" and not f.value and not f.current]
    if pending:
        lr.emit("info", f"Asking the AI about {len(pending)} fields…")
        cover_text = ""
        if s.cover_file:
            try:
                cover_text = read_document(_abs(s.cover_file))
            except Exception:  # noqa: BLE001
                cover_text = ""
        answers, model, guard = answer_fields(db, s.company, s.role, body, cover_text, pending)
        if guard != "clean":
            lr.emit("info", f"posting_guard: {guard}")
        for f in pending:
            a = answers.get(f.id)
            if a and a.value.strip():
                f.value, f.source, f.note = a.value.strip(), "ai", a.note if a.confidence != "high" else ""
            else:
                f.source, f.note = "manual", (a.note if a else "No answer: fill it in yourself")
        lr.emit("text", f"Respuestas de {model}")

    def fill(w: browser.BrowserWorker):
        page = w.page_for(s.id, s.form_url)
        errors = {}
        for f in fields:
            if f.current and not f.value:
                continue
            error = forms.fill_field(page, f)
            if error:
                errors[f.id] = error
        _screenshot(s.id)(w)
        return errors

    errors = browser.run(fill)
    for f in fields:
        if f.id in errors:
            f.note = f"Could not fill in: {errors[f.id]}"
    s.fields = [f.to_dict() for f in fields]
    s.captcha = captcha
    s.has_screenshot = (SCREENS / f"{s.id}.png").is_file()
    s.status = "review"
    db.commit()
    todo = [f for f in fields if f.source in ("sensitive", "consent", "manual") and f.required]
    lr.emit("text" if cfg else "result", f"Filled {sum(f.filled for f in fields)} of {len(fields)} fields. "
            f"{len(todo)} required ones are waiting for you in the browser window. Nothing has been submitted.")
    return None


DECLINE = re.compile(r"prefer not|decline|don.t wish|do not wish|not to (say|disclose|answer)|prefiero no|no deseo|"
                     r"prefiro n[aã]o|n[aã]o desejo", re.I)


def apply_policy(fields: list[forms.Field], cfg: automation.AutomationSettings) -> None:
    """What the candidate's standing settings allow beyond the default rules: tick required consent boxes, and
    answer required demographic selects with their explicit "prefer not to say" option."""
    for f in fields:
        if not f.required:
            continue
        if f.source == "consent" and cfg.accept_required_consent and f.kind == "checkbox":
            f.value, f.source, f.note = "true", "policy", "Accepted by your automation setting"
        elif f.source == "sensitive" and f.kind in ("select", "radio"):
            decline = next((o for o in f.options if DECLINE.search(o)), None)
            if decline:
                f.value, f.source, f.note = decline, "policy", "'Prefer not to say'"


def stuck_reason(s: ApplySession) -> str | None:
    """Why the code cannot finish this form by itself (None: it can)."""
    fields = s.fields or []
    if not fields:
        return "the code did not find the form (another step, a custom widget or an account)"
    if s.captcha:
        return "the page shows a CAPTCHA"
    errors = [f["label"] for f in fields if (f.get("note") or "").startswith("Could not fill in")]
    if errors:
        return f"{len(errors)} fields the code could not fill in ({'; '.join(errors[:4])})"

    def unresolved(f: dict) -> bool:
        if not f.get("required"):
            return False
        if f.get("kind") == "file":
            return not f.get("value") and not f.get("current")
        return not f.get("filled") and not f.get("current")

    open_required = [f["label"] for f in fields if unresolved(f)]
    if open_required:
        return f"{len(open_required)} required fields unresolved ({'; '.join(x[:60] for x in open_required[:4])})"
    return None


def _ensure_kit(db: Session, s: ApplySession) -> list[dict]:
    """Prepared answers to common questions (cheap one-shot model), so the agent never drafts them itself."""
    if not (s.kit or {}).get("answers"):
        try:
            prepare_kit(db, s.id)
            db.refresh(s)
        except Exception:  # noqa: BLE001 - the agent can still work from the facts
            return []
    return (s.kit or {}).get("answers") or []


AGENT_MESSAGES = {
    "ready": "The agent left everything ready and stopped before submitting: review it in the window and submit it.",
    "submitted": "The agent says it submitted, but saw no confirmation: check it and click 'Already submitted'.",
    "needs_human": "Needs your intervention: ",
    "failed": "The agent could not finish: ",
}


def agent_pass(db: Session, s: ApplySession, lr: LiveRun, cfg: automation.AutomationSettings, backend: agent.Backend,
               reason: str) -> agent.AgentReport:
    """Hand the application to Claude Code in the browser, with a brief of everything already decided."""
    kit = _ensure_kit(db, s)
    cdp = None
    url = s.form_url or s.url
    if backend == "agent":
        cdp, url = browser.run(lambda w: w.cdp_url_for(s.id, s.form_url), timeout=90)
    brief = briefs.application(
        s.company, s.role, url, s.fields or [], kit,
        str(_abs(s.cv_file)) if s.cv_file else None, str(_abs(s.cover_file)) if s.cover_file else None,
        backend, cfg.auto_submit, cfg.accept_required_consent, reason,
    )
    lr.emit("info", f"Paso al agente: {reason}")
    report, cost = agent.run(backend, brief, lr, cfg.agent_model, cfg.max_budget_usd, cdp)
    s.mode = backend
    s.agent_cost = round((s.agent_cost or 0) + (cost or 0), 4)
    s.agent_log = [*(s.agent_log or []), {**report.model_dump(), "backend": backend, "cost": cost, "reason": reason,
                                          "at": datetime.now().isoformat(timespec="seconds")}]
    if backend == "agent":
        try:
            browser.run(_screenshot(s.id), timeout=60)
            s.has_screenshot = (SCREENS / f"{s.id}.png").is_file()
        except Exception:  # noqa: BLE001
            pass
    db.commit()
    if report.status == "submitted" and report.confirmation:
        mark_submitted(db, s.id, note=f"applied via JobPilot browser agent ({backend})")
    elif report.status != "external":
        pending = "; ".join(report.pending[:6])
        message = AGENT_MESSAGES.get(report.status, "")
        if report.status in ("needs_human", "failed"):
            message += pending or report.summary
        elif pending:
            message += f" Pendiente: {pending}"
        s.status, s.message = "review", message or report.summary
        db.commit()
    return report


def run_pipeline(db: Session, s: ApplySession, lr: LiveRun, cfg: automation.AutomationSettings,
                 human_wait: int = HUMAN_WAIT_SECONDS) -> str:
    """The whole application with the engine the site calls for. Returns the session's final status."""
    for _hop in range(2):  # an external apply (LinkedIn -> company ATS) gets one more pass on the new site
        mode, why = automation.mode_for(s.form_url or s.url, cfg.rules)
        s.mode = mode
        db.commit()
        if mode == "chrome":
            report = agent_pass(db, s, lr, cfg, "chrome", why or "this site works better in your real browser")
            if report.status == "external" and report.external_url.startswith("http"):
                s.form_url, s.ats = forms.apply_url(report.external_url), forms.detect_ats(report.external_url)
                db.commit()
                lr.emit("text", f"The application continues on {s.ats}: continuing there → {s.form_url}")
                continue
            return s.status
        blocker = _scan_and_fill(db, s, lr, cfg=cfg, human_wait=human_wait)
        if lr.cancel.is_set():
            return s.status
        if blocker:
            if cfg.escalate:
                # The automated window is being challenged: the candidate's real browser usually is not
                lr.emit("info", "The automated window is blocked: trying in your Chrome with Claude in Chrome.")
                agent_pass(db, s, lr, cfg, "chrome",
                           "JobPilot's automated Chrome got an anti-bot check or a sign-in")
            else:
                s.status = "review"
                db.commit()
            return s.status
        reason = stuck_reason(s)
        if mode == "agent" or (reason and cfg.escalate):
            agent_pass(db, s, lr, cfg, "agent", reason or why)
            return s.status
        if cfg.auto_submit and not reason:
            try:
                result = submit(db, s.id)
            except AppError as e:
                result = {"confirmed": False}
                lr.emit("info", e.message)
            if result["confirmed"]:
                return "submitted"
            if cfg.escalate:
                db.refresh(s)
                agent_pass(db, s, lr, cfg, "agent",
                           "clicked submit but saw no confirmation: there may be another step or an error in the form")
        return s.status
    return s.status


def start(session_id: int) -> int:
    def fn(lr: LiveRun):
        with SessionLocal() as db:
            s = _get(db, session_id)
            try:
                lr.emit("info", f"Abriendo {s.form_url} ({s.ats})")
                status = run_pipeline(db, s, lr, automation.load(db))
                lr.emit("result", "Submitted and recorded in the tracker." if status == "submitted"
                        else s.message or "Ready for review. Nothing has been submitted.")
            except Exception as e:
                s.status, s.message = "failed", getattr(e, "message", str(e))[:500]
                db.commit()
                raise
            return {"session_id": s.id}

    run_id = manager.start_task("apply", f"Aplicar: {_title(session_id)}", fn)
    with SessionLocal() as db:
        _get(db, session_id).run_id = run_id
        db.commit()
    return run_id


def rescan(session_id: int) -> int:
    """After the candidate moves to the next step (multi-page forms, Easy Apply) or signs in."""

    def fn(lr: LiveRun):
        with SessionLocal() as db:
            s = _get(db, session_id)
            keep = {(f["kind"], f["label"]): f for f in s.fields or []}
            _scan_and_fill(db, s, lr, keep)
            return {"session_id": s.id}

    return manager.start_task("apply", f"Releer formulario: {_title(session_id)}", fn)


def continue_with_agent(session_id: int, backend: agent.Backend) -> int:
    """The candidate asks Claude to take over from where the session is."""

    def fn(lr: LiveRun):
        with SessionLocal() as db:
            s = _get(db, session_id)
            cfg = automation.load(db)
            why = stuck_reason(s)
            report = agent_pass(db, s, lr, cfg, backend, "the candidate asked the agent to continue" + (f" ({why})" if why else ""))
            if report.status == "external" and report.external_url.startswith("http"):
                s.form_url, s.ats = forms.apply_url(report.external_url), forms.detect_ats(report.external_url)
                db.commit()
                run_pipeline(db, s, lr, cfg)
            return {"session_id": s.id, "status": s.status}

    run_id = manager.start_task("apply", f"Agente: {_title(session_id)}", fn)
    with SessionLocal() as db:
        _get(db, session_id).run_id = run_id
        db.commit()
    return run_id


def _title(session_id: int) -> str:
    with SessionLocal() as db:
        s = _get(db, session_id)
        return f"{s.role} · {s.company}"


def update_fields(db: Session, session_id: int, edits: dict[str, str]) -> ApplySession:
    s = _get(db, session_id)
    fields = [forms.Field(**f) for f in s.fields]
    changed = []
    for f in fields:
        if f.id in edits:
            f.value, f.source, f.note, f.filled = edits[f.id], "edited", "", False
            changed.append(f)

    def fill(w: browser.BrowserWorker):
        page = w.page_for(s.id, s.form_url)
        out = {f.id: forms.fill_field(page, f) for f in changed}
        _screenshot(s.id)(w)
        return out

    errors = browser.run(fill)
    for f in changed:
        if errors.get(f.id):
            f.note = f"Could not fill in: {errors[f.id]}"
    s.fields = [f.to_dict() for f in fields]
    db.commit()
    return s


def submit(db: Session, session_id: int) -> dict:
    """Click the form's submit button. Only on the candidate's explicit request from the UI."""
    s = _get(db, session_id)
    if s.status != "review":
        raise AppError("The application is not ready to submit", 409)

    def click(w: browser.BrowserWorker):
        page = w.pages.get(s.id)
        if not page or page.is_closed():
            raise AppError("The application tab is closed", 409)
        label = None
        for frame in [page.main_frame, *page.frames]:
            try:
                label = frame.evaluate(forms.SUBMIT_JS)
            except Exception:  # noqa: BLE001
                continue
            if label:
                frame.locator('[data-jobpilot-submit="1"]').first.click(timeout=10000)
                break
        if not label:
            raise AppError("Could not find the submit button: submit it yourself in the browser window", 422)
        page.wait_for_timeout(6000)
        text = page.inner_text("body", timeout=10000)
        _screenshot(s.id)(w)
        return label, bool(forms.CONFIRMATION.search(text)), page.url

    label, confirmed, url = browser.run(click, timeout=90)
    if confirmed:
        mark_submitted(db, session_id, note=f"applied via JobPilot assisted ({s.ats})")
    else:
        s.message = f"Clicked '{label}'. Saw no confirmation message: check the window and mark 'Already submitted' if it went through."
        db.commit()
    return {"clicked": label, "confirmed": confirmed, "url": url}


def mark_submitted(db: Session, session_id: int, note: str | None = None) -> ApplySession:
    """Record the submission in the tracker, with /outcome's rules (tracker.update_row / append_row)."""
    s = _get(db, session_id)
    note = note or f"applied via JobPilot assisted ({s.ats})"
    if s.tracker_row is not None:
        tracker.update_row(s.tracker_row, status="applied", note=note)
    else:
        job = seen_jobs.all_jobs().get(s.job_key or "", {})
        tracker.append_row({
            "date": date.today().isoformat(), "company": s.company, "role": s.role, "channel": "portal",
            "status": "applied", "fit_rating": str(job.get("rank_score") or ""), "notes": note,
            "cv_file": s.cv_file or "", "cover_letter_file": s.cover_file or "", "source": s.url,
            "deadline": job.get("deadline") or "",
        })
        s.tracker_row = len(tracker.read_rows()) - 1
    s.status, s.submitted_at = "submitted", datetime.now()
    s.message = "Recorded as submitted in the tracker. Run /outcome to archive the posting and the documents."
    db.commit()
    return s


def cancel(db: Session, session_id: int) -> ApplySession:
    s = _get(db, session_id)
    try:
        browser.run(lambda w: w.close_page(s.id), timeout=20)
    except AppError:
        pass
    if s.status != "submitted":
        s.status = "cancelled"
    db.commit()
    return s


# --- applying by hand in the candidate's own browser ---

# Common questions answered ahead of time: (id, label shown in the UI, question for the AI)
KIT_QUESTIONS = [
    ("summary", "Professional summary / 'Tell us about yourself'", "Tell us about yourself: a professional summary (3-4 sentences)"),
    ("why_company", "Why this company?", "Why do you want to work at {company}?"),
    ("why_role", "Why are you a fit for the role?", "Why are you a good fit for the {role} role?"),
    ("experience", "Most relevant experience", "Describe your most relevant experience for this role"),
    ("salary", "Salary expectations", "What are your salary expectations?"),
    ("availability", "Availability / notice period", "When can you start? What is your notice period?"),
    ("authorization", "Work permit / visa", "Are you authorized to work for this job? Do you need visa sponsorship?"),
    ("relocation", "Relocation / on-site work", "Are you willing to relocate or work on-site / hybrid?"),
]
CONTACT_LABELS = [
    ("full_name", "Full name"), ("first_name", "First name"), ("last_name", "Last name"), ("email", "Email"),
    ("phone", "Phone"), ("location", "Location"), ("linkedin", "LinkedIn"), ("github", "GitHub"), ("website", "Website / portfolio"),
]


def kit(db: Session, session_id: int) -> dict:
    """What the candidate needs to fill the form by hand: contact data, documents and the prepared answers."""
    s = _get(db, session_id)
    cand = forms.candidate()
    contact = [{"label": label, "value": getattr(cand, key)} for key, label in CONTACT_LABELS if getattr(cand, key)]
    documents = []
    for label, rel in (("CV", s.cv_file), ("Cover letter", s.cover_file)):
        if rel and (path := _abs(rel)) and path.is_file():
            documents.append({"label": label, "path": str(path), "rel": rel})
    # Values already decided on the read form are worth copying too
    filled = [{"label": f["label"], "value": f["value"], "note": f.get("note", "")}
              for f in s.fields or [] if f.get("value") and f.get("kind") != "file" and f.get("source") in ("ai", "edited")]
    return {"contact": contact, "documents": documents, "form_answers": filled, **(s.kit or {"answers": []})}


def prepare_kit(db: Session, session_id: int) -> dict:
    """Ask the AI to answer the common questions for this posting, and keep the answers on the session."""
    s = _get(db, session_id)
    job: dict = {"url": s.url}
    if s.job_key:
        try:
            job = seen_jobs.get(s.job_key)
        except AppError:
            pass
    posting, _ = fetch_posting(job)
    context = "\n".join(f"- {x}" for x in (job.get("strengths") or []) + (job.get("gaps") or []))
    cover_text = ""
    if s.cover_file and (path := _abs(s.cover_file)) and path.is_file():
        try:
            cover_text = read_document(path)
        except Exception:  # noqa: BLE001
            cover_text = ""
    questions = [
        forms.Field(id=qid, frame=0, kind="textarea", label=q.format(company=s.company, role=s.role))
        for qid, _, q in KIT_QUESTIONS
    ]
    note = (
        "These are common application questions prepared ahead of time, not fields read from a form: the candidate "
        "will paste them by hand. Write each answer in the language of the posting (if it is unknown, in the CV "
        "language stated in CLAUDE.md)."
        + (f"\nThe earlier fit review of this posting noted:\n{context}" if context else "")
    )
    answers, model, _ = answer_fields(db, s.company, s.role, posting or f"{s.role} at {s.company}", cover_text, questions, note)
    labels = {qid: label for qid, label, _ in KIT_QUESTIONS}
    s.kit = {
        "answers": [
            {"label": labels[q.id], "value": (a.value.strip() if (a := answers.get(q.id)) else ""),
             "note": a.note if a else "Sin respuesta"}
            for q in questions
        ],
        "model": model,
        "created_at": datetime.now().isoformat(timespec="minutes"),
    }
    db.commit()
    return kit(db, session_id)


def _without_challenge_tokens(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith("__cf_chl")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def handoff(db: Session, session_id: int) -> ApplySession:
    """Open the application in the candidate's default browser, for sites that refuse automated browsers."""
    s = _get(db, session_id)

    def current(w: browser.BrowserWorker) -> str | None:
        page = w.pages.get(s.id)
        return page.url if page and not page.is_closed() and page.url.startswith("http") else None

    url = s.form_url
    try:
        url = browser.run(current, timeout=10) or url
    except AppError:
        pass
    # Cloudflare's one-time challenge tokens do not belong in a fresh visit
    url = _without_challenge_tokens(url)
    if s.run_id:
        manager.cancel(s.run_id)
    webbrowser.open(url)
    if s.status == "opening":
        s.status = "review"
    s.captcha = False
    s.message = ("Opened in your browser. Fill it in with the kit below (copy buttons) and click 'Already submitted' "
                 "when you submit it.")
    db.commit()
    return s

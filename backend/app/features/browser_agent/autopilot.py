"""Autopilot: apply to the best-ranked postings without the candidate, within their limits.

For each posting (score >= min_score, not applied yet, not attempted in the last week), best first:
1. Documents: the /apply draft in the tracker (tailored CV and letter); without one, run /apply first if the settings
   say so, otherwise use the master CV.
2. The application pipeline (applications.service.run_pipeline) with no waiting for the candidate: the cheap code
   path first, the browser agent only where the site or the form needs it. With auto_submit off, everything is left
   filled for one-click review.
3. A pause between applications, and a daily cap.
Postings that need the candidate (CAPTCHA, sign-in, an unanswerable question) are left in «Aplicar» for review.
"""

import subprocess
import time
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.ai import registry
from app.core.database import SessionLocal
from app.features.applications import service as applying
from app.features.applications.models import ApplySession
from app.features.browser_agent import config as automation
from app.features.candidate import service as candidate
from app.features.runs.manager import LiveRun
from app.workspace import files, postings, seen_jobs, tools, tracker

RETRY_AFTER = timedelta(days=7)


def submitted_today(db: Session) -> int:
    start = datetime.combine(date.today(), datetime.min.time())
    return db.query(ApplySession).filter(ApplySession.submitted_at >= start).count()


def candidates(db: Session, cfg: automation.AutomationSettings) -> list[dict]:
    """Ranked postings worth applying to, best first."""
    rows = tracker.read_rows()
    done_pairs = {(tools.norm(r["company"]), tools.norm(r["role"])) for r in rows if r["status"] != "drafted"}
    recent = datetime.now() - RETRY_AFTER
    attempted = {s.job_key for s in db.query(ApplySession).filter(ApplySession.job_key.isnot(None))
                 if s.status == "submitted" or s.created_at >= recent}
    out = []
    for job in seen_jobs.query(status=["ranked"]):
        if (job.get("rank_score") or 0) < cfg.min_score or job["key"] in attempted:
            continue
        if (tools.norm(job.get("company")), tools.norm(job.get("title"))) in done_pairs:
            continue
        if job.get("location_verdict") == "FAIL" or job.get("language_gate") == "FAIL":
            continue
        out.append(job)
    return sorted(out, key=lambda j: -(j.get("rank_score") or 0))


def _has_draft(job: dict) -> bool:
    pair = (tools.norm(job.get("company")), tools.norm(job.get("title")))
    return any((tools.norm(r["company"]), tools.norm(r["role"])) == pair for r in tracker.read_rows())


def _run_apply_workflow(db: Session, url: str, lr: LiveRun) -> bool:
    """/apply <url> with the workflow agent, waited for: it drafts the tailored CV and letter into the tracker."""
    agent = registry.agent_for_workflows(db)
    lr.emit("info", f"Preparando CV y carta con /apply ({agent.label})…")
    proc = subprocess.Popen(agent.agent_command("apply", postings.workflow_arguments("apply", url)), cwd=files.root(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lr.process = proc
    assert proc.stdout is not None
    for line in proc.stdout:
        event = agent.format_line(line)
        if event and event.get("kind") in ("result", "error"):
            lr.emit(event["kind"] if event["kind"] == "error" else "text", f"/apply: {event.get('text', '')[:300]}")
        if lr.cancel.is_set():
            proc.kill()
            break
    lr.process = None
    return proc.wait() == 0


def run(lr: LiveRun) -> dict:
    tally = {"submitted": 0, "review": 0, "failed": 0, "cost_usd": 0.0}
    with SessionLocal() as db:
        cfg = automation.load(db)
        left = min(cfg.per_run, cfg.daily_limit - submitted_today(db))
        if left <= 0:
            lr.emit("result", f"Límite diario alcanzado ({cfg.daily_limit} enviadas hoy).")
            return tally
        queue = candidates(db, cfg)[:left]
        if not queue:
            lr.emit("result", f"No hay ofertas nuevas con puntuación ≥ {cfg.min_score} pendientes de aplicar.")
            return tally
        lr.emit("info", f"Piloto automático: {len(queue)} ofertas · envío automático {'activado' if cfg.auto_submit else 'desactivado'}")
        master_cv = candidate.status().get("cv_pdf")
        for n, job in enumerate(queue, 1):
            if lr.cancel.is_set():
                break
            lr.emit("info", f"[{n}/{len(queue)}] {job['title']} · {job['company']} ({job.get('rank_score')})")
            try:
                if not _has_draft(job) and cfg.prepare_with_apply:
                    _run_apply_workflow(db, job["url"], lr)
                s = applying.create(db, job["key"], None, None, None, None)
                if not s.cv_file and master_cv:
                    s.cv_file = master_cv
                s.autopilot = True
                db.commit()
                status = applying.run_pipeline(db, s, lr, cfg, human_wait=0)
                db.refresh(s)
                tally["cost_usd"] += s.agent_cost or 0
                tally["submitted" if status == "submitted" else "review"] += 1
                lr.emit("text", f"→ {'enviada' if status == 'submitted' else s.message or 'lista para revisar'}")
            except Exception as e:  # noqa: BLE001 - one broken posting must not stop the run
                tally["failed"] += 1
                lr.emit("error", f"{job['company']}: {getattr(e, 'message', None) or e}")
            if n < len(queue) and not lr.cancel.is_set():
                for _ in range(cfg.pause_seconds):
                    if lr.cancel.is_set():
                        break
                    time.sleep(1)
    tally["cost_usd"] = round(tally["cost_usd"], 3)
    lr.emit("result", f"Enviadas {tally['submitted']} · para revisar {tally['review']} · fallidas {tally['failed']}"
                      + (f" · agente ${tally['cost_usd']:.2f}" if tally["cost_usd"] else ""))
    return tally

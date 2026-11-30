import shutil
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.providers.cli import resolve_exe
from app.core import scheduler
from app.core.config import settings
from app.core.database import get_db
from app.core.errors import AppError
from app.features.browser_agent import autopilot, linkedin
from app.features.browser_agent import config as automation
from app.features.runs import manager
from app.features.runs.models import Run

router = APIRouter(prefix="/api/automation", tags=["automation"])


@router.get("")
def status(db: Session = Depends(get_db)):
    cfg = automation.load(db)
    queue = autopilot.candidates(db, cfg)
    last = db.query(Run).filter(Run.kind == "autopilot").order_by(Run.id.desc()).first()
    return {
        "settings": cfg.model_dump(),
        "defaults": [r.model_dump() for r in automation.DEFAULT_RULES],
        "claude": bool(resolve_exe(settings.claude_cli)),
        "npx": bool(shutil.which("npx")),
        "submitted_today": autopilot.submitted_today(db),
        "queue": [{"key": j["key"], "title": j["title"], "company": j["company"], "score": j.get("rank_score"), "url": j["url"],
                   "mode": automation.mode_for(j["url"], cfg.rules)[0]} for j in queue[:20]],
        "queue_total": len(queue),
        "next_run": scheduler.next_autopilot(),
        "last_run": {"id": last.id, "status": last.status, "started_at": last.started_at.isoformat(), "summary": last.summary} if last else None,
    }


@router.put("")
def save(body: automation.AutomationSettings, db: Session = Depends(get_db)):
    if body.max_budget_usd <= 0 or body.daily_limit < 0 or body.per_run < 1:
        raise AppError("Revisa los límites: presupuesto > 0, al menos 1 oferta por ejecución", 422)
    saved = automation.save(db, body)
    scheduler.reschedule_autopilot()
    return saved


@router.post("/autopilot/run")
def run_autopilot():
    return {"run_id": manager.start_task("autopilot", "Piloto automático de candidaturas", autopilot.run)}


@router.get("/linkedin")
def linkedin_state():
    return linkedin.state()


class LinkedInIn(BaseModel):
    backend: Literal["chrome", "agent"] = "chrome"
    indexes: list[int] | None = None


@router.post("/linkedin")
def apply_linkedin(body: LinkedInIn):
    return {"run_id": manager.start_task("profile", "Aplicar el plan en LinkedIn",
                                         lambda lr: linkedin.apply_plan(lr, body.backend, body.indexes))}

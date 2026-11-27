from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, NotFound
from app.features.applications import browser, service
from app.features.applications.models import ApplySession

router = APIRouter(prefix="/api/applications", tags=["applications"])


def _out(s: ApplySession) -> dict:
    return {
        "id": s.id, "job_key": s.job_key, "tracker_row": s.tracker_row, "company": s.company, "role": s.role,
        "url": s.url, "form_url": s.form_url, "ats": s.ats, "status": s.status, "cv_file": s.cv_file,
        "cover_file": s.cover_file, "fields": s.fields, "captcha": s.captcha, "message": s.message,
        "has_screenshot": s.has_screenshot, "run_id": s.run_id, "created_at": s.created_at.isoformat(),
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "mode": s.mode, "agent_cost": s.agent_cost, "agent_log": s.agent_log or [], "autopilot": bool(s.autopilot),
    }


class CreateIn(BaseModel):
    job_key: str | None = None
    tracker_row: int | None = None
    url: str | None = None
    cv_file: str | None = None
    cover_file: str | None = None


@router.get("/browser")
def browser_status():
    return browser.setup_status()


@router.post("/browser/open")
def browser_open():
    """A normal Chrome window on JobPilot's profile, to sign in to Google (sync) and job sites."""
    return browser.open_setup()


@router.get("/documents")
def documents():
    return service.list_documents()


@router.get("")
def list_sessions(db: Session = Depends(get_db)):
    return [_out(s) for s in db.query(ApplySession).order_by(ApplySession.id.desc()).limit(50)]


@router.post("", status_code=201)
def create_session(body: CreateIn, db: Session = Depends(get_db)):
    s = service.create(db, body.job_key, body.tracker_row, body.url, body.cv_file, body.cover_file)
    run_id = service.start(s.id)
    return {**_out(s), "run_id": run_id}


@router.get("/{session_id}")
def get_session(session_id: int, db: Session = Depends(get_db)):
    s = db.get(ApplySession, session_id)
    if not s:
        raise NotFound("Sesión no encontrada")
    return _out(s)


@router.get("/{session_id}/screenshot")
def screenshot(session_id: int):
    path = service.SCREENS / f"{session_id}.png"
    if not path.is_file():
        raise NotFound("Sin captura")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/{session_id}/rescan")
def rescan(session_id: int):
    return {"run_id": service.rescan(session_id)}


class FieldsIn(BaseModel):
    edits: dict[str, str]


@router.put("/{session_id}/fields")
def update_fields(session_id: int, body: FieldsIn, db: Session = Depends(get_db)):
    return _out(service.update_fields(db, session_id, body.edits))


class SubmitIn(BaseModel):
    confirm: bool = False


@router.post("/{session_id}/submit")
def submit(session_id: int, body: SubmitIn, db: Session = Depends(get_db)):
    if not body.confirm:
        raise AppError("Falta la confirmación explícita para enviar", 422)
    return service.submit(db, session_id)


class AgentIn(BaseModel):
    backend: Literal["agent", "chrome"] = "agent"


@router.post("/{session_id}/agent")
def continue_with_agent(session_id: int, body: AgentIn, db: Session = Depends(get_db)):
    """Claude Code takes over in the browser: in JobPilot's window (agent) or in the candidate's Chrome (chrome)."""
    if not db.get(ApplySession, session_id):
        raise NotFound("Sesión no encontrada")
    return {"run_id": service.continue_with_agent(session_id, body.backend)}


@router.post("/{session_id}/handoff")
def handoff(session_id: int, db: Session = Depends(get_db)):
    """Continue in the candidate's own browser (sites that block automated browsers)."""
    return _out(service.handoff(db, session_id))


@router.get("/{session_id}/kit")
def kit(session_id: int, db: Session = Depends(get_db)):
    return service.kit(db, session_id)


@router.post("/{session_id}/kit")
def prepare_kit(session_id: int, db: Session = Depends(get_db)):
    return service.prepare_kit(db, session_id)


@router.post("/{session_id}/mark-submitted")
def mark_submitted(session_id: int, db: Session = Depends(get_db)):
    return _out(service.mark_submitted(db, session_id))


@router.post("/{session_id}/cancel")
def cancel(session_id: int, db: Session = Depends(get_db)):
    return _out(service.cancel(db, session_id))

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.errors import NotFound
from app.features.profile_audit import importers, service
from app.features.profile_audit.models import ProfileAudit
from app.features.profile_audit.schemas import AuditInputs, NewFact
from app.features.runs import manager
from app.workspace import files

router = APIRouter(prefix="/api/profile", tags=["profile"])

ADDON = Path(__file__).resolve().parents[4] / "workspace-addons" / "audit-profile.md"


@router.get("/inputs")
def get_inputs(db: Session = Depends(get_db)):
    return {"inputs": service.get_inputs(db), "documents": importers.list_documents(), "detected": importers.detect_links()}


@router.put("/inputs")
def put_inputs(body: AuditInputs, db: Session = Depends(get_db)):
    return service.save_inputs(db, body)


@router.post("/linkedin")
async def upload_linkedin(file: UploadFile = File(...), db: Session = Depends(get_db)):
    relative = importers.save_linkedin_pdf(file.filename or "linkedin.pdf", await file.read())
    inputs = service.get_inputs(db)
    inputs.linkedin_file = relative
    service.save_inputs(db, inputs)
    return {"path": relative}


@router.post("/preview")
def preview(body: AuditInputs):
    """What each channel contributes, without calling any AI."""
    return [c.preview() for c in service.gather(body)]


@router.post("/audit")
def start_audit(body: AuditInputs, db: Session = Depends(get_db)):
    service.save_inputs(db, body)

    def fn(lr):
        with SessionLocal() as session:
            return service.run_audit(session, body, lr)

    return {"id": manager.start_task("audit", "Auditoría del perfil", fn, provider=body.provider)}


def _summary(a: ProfileAudit) -> dict:
    return {"id": a.id, "created_at": a.created_at.isoformat(), "model": a.model, "overall_score": a.overall_score,
            "channels": {c["channel"]: c["score"] for c in a.report.get("channels", [])}}


@router.get("/audits")
def list_audits(db: Session = Depends(get_db)):
    return [_summary(a) for a in db.query(ProfileAudit).order_by(ProfileAudit.id.desc()).limit(30)]


@router.get("/audits/{audit_id}")
def get_audit(audit_id: int, db: Session = Depends(get_db)):
    a = db.get(ProfileAudit, audit_id)
    if not a:
        raise NotFound("Auditoría no encontrada")
    return {**_summary(a), "inputs": a.inputs, "report": a.report, "applied_facts": a.applied_facts}


class FactsIn(BaseModel):
    facts: list[NewFact]


@router.post("/audits/{audit_id}/facts")
def append_facts(audit_id: int, body: FactsIn, db: Session = Depends(get_db)):
    """Append user-confirmed facts to 01-candidate-profile.md (additive only, like /expand)."""
    return service.append_facts(db, audit_id, body.facts)


@router.get("/command")
def command_status():
    target = files.root() / ".claude" / "commands" / "audit-profile.md"
    return {"installed": target.is_file(), "available": ADDON.is_file()}


@router.post("/command")
def install_command():
    """Copy the /audit-profile command into the workspace, so terminal agents can run the audit too."""
    target = files.root() / ".claude" / "commands" / "audit-profile.md"
    with files.workspace_lock():
        shutil.copyfile(ADDON, target)
    return {"installed": True, "path": ".claude/commands/audit-profile.md"}

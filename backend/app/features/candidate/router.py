from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.errors import AppError, NotFound
from app.features.candidate import cv_chat, service
from app.features.candidate.cvspec import CvSpec
from app.features.candidate.schemas import Profile
from app.features.runs import manager

router = APIRouter(prefix="/api/candidate", tags=["candidate"])


@router.get("")
def get_profile():
    profile = service.load()
    return {"profile": profile.model_dump() if profile else None, "status": service.status()}


@router.put("")
def put_profile(body: Profile):
    service.save(body)
    return {"profile": body.model_dump(), "status": service.status()}


class GenerateIn(BaseModel):
    # False: only fold the engine's profile files back in (after agents added facts to them)
    use_channels: bool = True


@router.post("/generate")
def generate(body: GenerateIn):
    def fn(lr):
        with SessionLocal() as db:
            return service.generate(db, lr, body.use_channels)

    title = "Generar perfil desde CV, LinkedIn y portafolio" if body.use_channels else "Incorporar cambios del motor al perfil"
    return {"run_id": manager.start_task("profile", title, fn)}


@router.post("/apply")
def apply():
    return {"run_id": manager.start_task("profile", "Aplicar perfil al motor y compilar el CV", service.apply)}


# --- CV chat ---


@router.get("/cv/chat")
def cv_chat_state():
    return cv_chat.state()


class ChatIn(BaseModel):
    message: str
    provider: str | None = None


@router.post("/cv/chat")
def cv_chat_message(body: ChatIn):
    message = body.message.strip()
    if not message:
        raise AppError("Escribe qué quieres cambiar del CV", 422)
    return {"run_id": manager.start_task("cv", f"CV: {message[:60]}", lambda lr: cv_chat.chat(message[:2000], lr, body.provider))}


@router.post("/cv/undo")
def cv_undo():
    return {"run_id": manager.start_task("cv", "CV: deshacer el último cambio", cv_chat.undo)}


@router.post("/cv/reset")
def cv_reset():
    return {"run_id": manager.start_task("cv", "CV: restablecer el diseño", cv_chat.reset)}


@router.put("/cv/spec")
def cv_spec(body: CvSpec):
    """Direct edits from the design panel (no AI): save and recompile."""
    profile = service.load()
    if not profile:
        raise AppError("Genera o rellena primero tu perfil", 409)
    spec = cv_chat.sanitize(body, profile)
    service.save_cv_spec(spec)
    return {"run_id": manager.start_task("cv", "CV: aplicar diseño", lambda lr: service.render_cv(lr, spec))}


@router.get("/plans/{channel}")
def get_plan(channel: str):
    plan = service.saved_plan(channel)
    if plan is None:
        raise NotFound("Sin plan todavía")
    return plan


@router.post("/plans/linkedin")
def linkedin_plan(db: Session = Depends(get_db)):
    return service.linkedin_plan(db)


@router.post("/plans/portfolio")
def portfolio_plan(db: Session = Depends(get_db)):
    return service.portfolio_plan(db)

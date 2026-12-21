from fastapi import APIRouter
from pydantic import BaseModel

from app.core.errors import AppError
from app.features.runs import manager
from app.features.tutor import service

router = APIRouter(prefix="/api/tutor", tags=["tutor"])


@router.post("/plan")
def generate_plan():
    """Build the growth plan from the profile and the market evidence of the job search."""
    return {"id": manager.start_task("tutor_plan", "Build growth plan", service.generate)}


@router.get("/plan")
def get_plan():
    return service.load()


class StatusIn(BaseModel):
    status: str


@router.put("/items/{item_id}")
def set_item_status(item_id: str, body: StatusIn):
    return service.set_status(item_id, body.status)


@router.get("/chat")
def chat_state():
    return service.chat_state()


class ChatIn(BaseModel):
    message: str
    provider: str | None = None


@router.post("/chat")
def send(body: ChatIn):
    message = body.message.strip()
    if not message:
        raise AppError("Write your question", 422)
    return {"run_id": manager.start_task("tutor", f"Tutor: {message[:60]}", lambda lr: service.chat(message[:2000], lr, body.provider))}


@router.delete("/chat")
def clear():
    service.clear_chat()
    return {"ok": True}

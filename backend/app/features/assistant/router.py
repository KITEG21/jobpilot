from fastapi import APIRouter
from pydantic import BaseModel

from app.core.errors import AppError
from app.features.assistant import service
from app.features.runs import manager

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.get("")
def state():
    return service.state()


class ChatIn(BaseModel):
    message: str
    provider: str | None = None


@router.post("")
def send(body: ChatIn):
    message = body.message.strip()
    if not message:
        raise AppError("Write what you want to do", 422)
    return {"run_id": manager.start_task("assistant", f"Chat: {message[:60]}", lambda lr: service.chat(message[:2000], lr, body.provider))}


@router.delete("")
def clear():
    service.clear()
    return {"ok": True}

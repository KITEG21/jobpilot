from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.features.interview import service

router = APIRouter(prefix="/api/interview", tags=["interview"])


@router.get("")
def list_chats():
    return service.list_chats()


class OpenIn(BaseModel):
    company: str = ""
    role: str = ""
    job_key: str | None = None


@router.post("")
def open_chat(body: OpenIn, db: Session = Depends(get_db)):
    return service.open_chat(db, body.company, body.role, body.job_key)


@router.get("/{chat_id}")
def get_chat(chat_id: str):
    return service.state(chat_id)


class MessageIn(BaseModel):
    message: str


@router.post("/{chat_id}/message")
def send(chat_id: str, body: MessageIn, db: Session = Depends(get_db)):
    message = body.message.strip()
    if not message:
        raise AppError("Write a message", 422)
    return service.send(db, chat_id, message[:4000])


@router.post("/{chat_id}/retry")
def retry(chat_id: str, db: Session = Depends(get_db)):
    return service.retry(db, chat_id)


@router.post("/{chat_id}/cancel")
def cancel(chat_id: str):
    service.cancel(chat_id)
    return {"ok": True}


@router.delete("/{chat_id}")
def delete(chat_id: str):
    service.delete(chat_id)
    return {"ok": True}

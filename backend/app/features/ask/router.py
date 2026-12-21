from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.features.ask import service

router = APIRouter(prefix="/api/ask", tags=["ask"])


class AskIn(BaseModel):
    selection: str
    question: str
    context: str = ""
    page: str = ""
    history: list[service.Turn] = []
    provider: str | None = None


@router.post("")
def ask(body: AskIn, db: Session = Depends(get_db)):
    if not body.selection.strip():
        raise AppError("Select some text first", 422)
    if not body.question.strip():
        raise AppError("Write your question", 422)
    reply, model = service.ask(db, body.selection, body.question, body.context, body.page, body.history, body.provider)
    return {"reply": reply, "model": model}

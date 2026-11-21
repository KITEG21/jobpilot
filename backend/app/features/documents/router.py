from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.features.documents import service

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.get("/{row_id}")
def documents(row_id: int):
    """The application's CV and cover letter (PDF + source), their earlier versions and a running redraft."""
    return service.documents(row_id)


class RedraftIn(BaseModel):
    docs: str = "both"  # cv | cover | both
    instructions: str = ""
    review: bool = False
    provider: str | None = None


@router.post("/{row_id}/redraft")
def redraft(row_id: int, body: RedraftIn, db: Session = Depends(get_db)):
    return service.redraft(db, row_id, body.docs, body.instructions, body.review, body.provider)


class RestoreIn(BaseModel):
    doc: str
    version: str


@router.post("/{row_id}/restore")
def restore(row_id: int, body: RestoreIn):
    return service.restore(row_id, body.doc, body.version)

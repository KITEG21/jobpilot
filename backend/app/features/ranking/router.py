from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.database import SessionLocal
from app.features.ranking import service
from app.features.runs import manager

router = APIRouter(prefix="/api/ranking", tags=["ranking"])


class TriageIn(BaseModel):
    keys: list[str] | None = None  # None = the next candidates rank_state.py picks
    limit: int = Field(10, ge=1, le=50)
    provider: str | None = None


@router.post("/triage")
def start_triage(body: TriageIn):
    def fn(lr):
        with SessionLocal() as db:
            return service.triage(db, body.keys, body.limit, lr, body.provider)

    title = f"Triaje de {len(body.keys)} ofertas" if body.keys else f"Triaje de hasta {body.limit} ofertas"
    return {"id": manager.start_task("rank", title, fn, provider=body.provider)}

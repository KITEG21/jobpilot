import shutil
import tempfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai import registry
from app.core.config import settings
from app.core.database import get_db
from app.workspace import bundle, files

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/ai")
def ai_settings(db: Session = Depends(get_db)):
    return {
        "providers": [asdict(p) for p in registry.provider_infos()],
        "tasks": [
            {"task": t, "label": label, "providers": registry.get_route(db, t), "default": registry.DEFAULT_ROUTES[t]}
            for t, label in registry.TASKS.items()
        ],
    }


class RouteIn(BaseModel):
    providers: list[str]


@router.put("/ai/routes/{task}")
def set_route(task: str, body: RouteIn, db: Session = Depends(get_db)):
    return {"task": task, "providers": registry.set_route(db, task, body.providers)}


class Ping(BaseModel):
    ok: bool
    answer: str


@router.post("/ai/ping/{provider}")
def ping(provider: str, db: Session = Depends(get_db)):
    """A tiny structured call, to check a key or CLI works."""
    out, model = registry.complete_json(
        db, "rank_triage", "You are a health check.", 'Reply with ok=true and answer="pong".', Ping, provider=provider
    )
    return {"ok": out.ok, "answer": out.answer, "model": model}


@router.get("/workspace")
def workspace():
    path = settings.workspace_path
    try:
        files.root()
        ok, error = True, None
    except Exception as e:  # noqa: BLE001
        ok, error = False, getattr(e, "message", str(e))
    return {"path": str(path), "ok": ok, "error": error}


@router.get("/workspace/export")
def export_workspace(background: BackgroundTasks):
    """Download workspace/ + the database as a .zip, to move JobPilot's data to another machine."""
    tmp = Path(tempfile.mkdtemp())
    name = f"jobpilot-datos-{datetime.now():%Y%m%d-%H%M}.zip"
    bundle.export_data(tmp / name)
    background.add_task(shutil.rmtree, tmp, ignore_errors=True)
    return FileResponse(tmp / name, media_type="application/zip", filename=name)

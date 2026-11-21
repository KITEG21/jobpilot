import asyncio
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai import registry
from app.ai.providers import cli
from app.core.database import SessionLocal, get_db
from app.core.errors import AppError, NotFound
from app.features.runs import manager
from app.features.runs.models import Run
from app.workspace import files

router = APIRouter(prefix="/api/runs", tags=["runs"])

# Framework workflows the UI may launch, and whether they need an argument
WORKFLOWS = {
    "scrape": "Buscar ofertas con los portales (/scrape)",
    "rank": "Rankear ofertas nuevas (/rank)",
    "apply": "Preparar CV y carta para una oferta (/apply)",
    "redraft": "Rehacer CV y/o carta de una aplicación (/redraft)",
    "interview": "Preparar entrevista (/interview)",
    "outcome": "Registrar resultado / seguimiento (/outcome)",
    "expand": "Ampliar perfil desde GitHub y otros (/expand)",
    "add-portal": "Crear un portal nuevo (/add-portal)",
    "html-report": "Informe HTML del tracker (/html-report)",
    "audit-profile": "Auditar y potenciar el perfil (/audit-profile)",
}


def _out(run: Run, with_events: bool = False) -> dict:
    data = {
        "id": run.id, "kind": run.kind, "title": run.title, "provider": run.provider, "command": run.command,
        "arguments": run.arguments, "status": run.status, "session_id": run.session_id, "summary": run.summary,
        "search_profile_id": run.search_profile_id,
        "started_at": run.started_at.isoformat(), "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }
    if with_events:
        lr = manager.live(run.id)
        data["events"] = lr.events if lr else run.events
    return data


@router.get("")
def list_runs(limit: int = 50, kind: str | None = None, db: Session = Depends(get_db)):
    q = db.query(Run)
    if kind:
        q = q.filter(Run.kind == kind)
    return [_out(r) for r in q.order_by(Run.id.desc()).limit(limit)]


@router.get("/workflows")
def workflows():
    # Only workflows this workspace actually has (audit-profile is added by JobPilot, see README)
    root = files.root()
    return [
        {"command": k, "label": v} for k, v in WORKFLOWS.items() if (root / cli.workflow_file(k)).is_file()
    ]


class WorkflowIn(BaseModel):
    command: str
    arguments: str = ""
    provider: str | None = None
    resume: str | None = None


@router.post("/workflow")
def start_workflow(body: WorkflowIn, db: Session = Depends(get_db)):
    if body.command not in WORKFLOWS:
        raise AppError(f"Workflow no permitido: {body.command}", 422)
    # One line, no shell: arguments reach the agent as plain text inside its prompt
    arguments = " ".join(body.arguments.split())
    agent = registry.agent_for_workflows(db, body.provider)
    run_id = manager.start_workflow(agent, body.command, arguments, body.resume)
    return {"id": run_id}


@router.get("/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    if not run:
        raise NotFound("Ejecución no encontrada")
    return _out(run, with_events=True)


@router.post("/{run_id}/cancel")
def cancel_run(run_id: int):
    return {"cancelled": manager.cancel(run_id)}


@router.get("/{run_id}/events")
async def stream_events(run_id: int, after: int = 0):
    """Server-sent events: each event once, then a final `end` with the run status."""

    async def gen():
        sent = after
        while True:
            lr = manager.live(run_id)
            if lr is None:
                with SessionLocal() as db:
                    run = db.get(Run, run_id)
                if not run:
                    yield "event: end\ndata: {\"status\": \"missing\"}\n\n"
                    return
                for event in (run.events or [])[sent:]:
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                yield f"event: end\ndata: {json.dumps({'status': run.status})}\n\n"
                return
            events = lr.events
            for event in events[sent:]:
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            sent = len(events)
            if lr.done:
                with SessionLocal() as db:
                    run = db.get(Run, run_id)
                yield f"event: end\ndata: {json.dumps({'status': run.status if run else 'unknown'})}\n\n"
                return
            await asyncio.sleep(0.4)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

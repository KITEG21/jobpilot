import logging
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.base import AIError
from app.core import scheduler
from app.core.database import init_db
from app.core.errors import AppError
from app.features.applications import browser
from app.features.applications.router import router as applications_router
from app.features.ask.router import router as ask_router
from app.features.assistant.router import router as assistant_router
from app.features.browser_agent.router import router as automation_router
from app.features.candidate.router import router as candidate_router
from app.features.documents.router import router as documents_router
from app.features.interview.router import router as interview_router
from app.features.jobs.router import router as jobs_router
from app.features.optimizer.router import router as optimizer_router
from app.features.portals.router import router as portals_router
from app.features.profile_audit.router import router as profile_router
from app.features.ranking.router import router as ranking_router
from app.features.runs import manager
from app.features.runs.router import router as runs_router
from app.features.search_profiles.router import router as profiles_router
from app.features.settings.router import router as settings_router
from app.features.sources.router import router as sources_router
from app.features.tracker.router import router as tracker_router
from app.features.tutor.router import router as tutor_router
from app.workspace import bundle, seen_jobs, tracker

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    bundle.bootstrap()
    bundle.sync_owned()
    init_db()
    manager.mark_orphans()
    scheduler.start()
    yield
    scheduler.shutdown()
    browser.worker.shutdown()


app = FastAPI(title="JobPilot", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(AppError)
async def app_error(_: Request, exc: AppError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status_code)


@app.exception_handler(AIError)
async def ai_error(_: Request, exc: AIError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status_code)


for router in (applications_router, ask_router, assistant_router, automation_router, candidate_router, documents_router, interview_router, jobs_router, optimizer_router, portals_router, profile_router, ranking_router, runs_router, profiles_router, settings_router, sources_router, tracker_router, tutor_router):
    app.include_router(router)


@app.get("/api/dashboard")
def dashboard():
    rows = tracker.read_rows()
    funnel: dict[str, int] = {}
    for r in rows:
        funnel[r["status"]] = funnel.get(r["status"], 0) + 1
    soon = (date.today() + timedelta(days=7)).isoformat()
    today = date.today().isoformat()
    jobs = seen_jobs.query(status=["new", "ranked"])
    closing = sorted(
        (j for j in jobs if isinstance(j.get("deadline"), str) and today <= j["deadline"] <= soon),
        key=lambda j: j["deadline"],
    )
    top = [j for j in jobs if j.get("status") == "ranked" and (j.get("rank_score") or 0) >= 60][:10]
    return {
        "funnel": funnel,
        "jobs": seen_jobs.stats(),
        "closing_soon": closing[:10],
        "top_ranked": top,
        "open_applications": [r for r in rows if not r["is_final"]][-10:],
        "next_scheduled": scheduler.next_runs(),
    }


@app.get("/api/health")
def health():
    return {"ok": True}

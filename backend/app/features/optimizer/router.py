from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, NotFound
from app.features.candidate.schemas import Competency
from app.features.optimizer import service
from app.features.runs import manager

router = APIRouter(prefix="/api/optimizer", tags=["optimizer"])


class Run(BaseModel):
    provider: str | None = None


# --- CV ---


class CvIn(Run):
    cv_file: str | None = None


@router.get("/cv")
def get_cv_review():
    review = service.saved_cv_review()
    if review is None:
        raise NotFound("Sin análisis todavía")
    return review


@router.post("/cv")
def cv_review(body: CvIn, db: Session = Depends(get_db)):
    return service.cv_review(db, body.cv_file, body.provider)


class BulletIn(BaseModel):
    role: str = ""
    current: str
    improved: str


@router.post("/cv/bullet")
def apply_bullet(body: BulletIn):
    return service.apply_bullet(body.role, body.current, body.improved)


class SkillsIn(BaseModel):
    competencies: list[Competency]


@router.post("/cv/skills")
def apply_skills(body: SkillsIn):
    return service.apply_skills(body.competencies)


# --- LinkedIn ---


@router.get("/linkedin")
def linkedin(db: Session = Depends(get_db)):
    return service.linkedin_scorecard(db, record=True)


class Answers(BaseModel):
    """What the PDF export cannot show; None = not answered (the section stays out of the score)."""

    photo: bool | None = None
    banner_custom: bool | None = None
    banner_states_value: bool | None = None
    featured_count: int | None = None
    featured_has_project: bool | None = None
    recommendations: int | None = None
    recent_specific_recommendation: bool | None = None


@router.put("/linkedin/answers")
def linkedin_answers(body: Answers, db: Session = Depends(get_db)):
    service.save_linkedin_answers(body.model_dump())
    return service.linkedin_scorecard(db, record=True)


# --- GitHub ---


@router.get("/github")
def get_github_plan():
    plan = service.saved_github_plan()
    if plan is None:
        raise NotFound("Sin plan todavía")
    return plan


@router.post("/github")
def github_plan(body: Run, db: Session = Depends(get_db)):
    return service.github_plan(db, body.provider)


# --- case studies ---


@router.get("/case-studies")
def case_studies():
    return {"items": service.list_case_studies(), "projects": service.projects()}


class CaseIn(Run):
    project: str
    repo_url: str = ""
    notes: str = ""


@router.post("/case-studies")
def case_study(body: CaseIn, db: Session = Depends(get_db)):
    return service.case_study(db, body.project, body.repo_url, body.notes, body.provider)


@router.get("/case-studies/{slug}")
def get_case_study(slug: str):
    return service.get_case_study(slug)


@router.delete("/case-studies/{slug}", status_code=204)
def delete_case_study(slug: str):
    service.delete_case_study(slug)


# --- vacancies ---


@router.get("/jobs")
def jobs():
    return service.list_jobs()


class JobIn(Run):
    job_key: str | None = None
    url: str | None = None
    text: str | None = None


@router.post("/jobs")
def analyze_job(body: JobIn, db: Session = Depends(get_db)):
    return service.get_job(service.analyze_job(db, body.job_key, body.url, body.text, body.provider)["slug"])


@router.get("/jobs/{slug}")
def get_job(slug: str):
    return service.get_job(slug)


@router.delete("/jobs/{slug}", status_code=204)
def delete_job(slug: str):
    service.delete_job(slug)


class FeedbackIn(Run):
    message: str


@router.post("/jobs/{slug}/feedback")
def tailor_feedback(slug: str, body: FeedbackIn):
    """The candidate's feedback on the CV tailored to this posting ("una sola página", "destaca Python"…)."""
    message = body.message.strip()[:2000]
    if not message:
        raise AppError("Escribe qué quieres cambiar de este CV", 422)
    service.get_job(slug)
    return {"run_id": manager.start_task("profile", f"CV adaptado: {message[:50]}",
                                         lambda lr: service.tailor_feedback(slug, message, lr, body.provider))}


@router.post("/jobs/{slug}/undo")
def tailor_undo(slug: str):
    service.get_job(slug)
    return {"run_id": manager.start_task("profile", "CV adaptado: deshacer", lambda lr: service.tailor_undo(slug, lr))}


@router.post("/jobs/{slug}/tailor")
def tailor(slug: str, body: Run):
    service.get_job(slug)  # 404 before starting a run
    return {"run_id": manager.start_task("profile", "Adaptar el CV a la vacante", lambda lr: service.tailor(slug, lr, body.provider))}

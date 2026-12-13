import re
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, NotFound
from app.features.search_profiles.service import sync_search_queries
from app.features.sources import engine
from app.features.sources.models import CustomSource
from app.features.sources.presets import PRESETS
from app.workspace import portals

router = APIRouter(prefix="/api/sources", tags=["sources"])

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}$")


class SourceIn(BaseModel):
    slug: str
    name: str = Field(min_length=1, max_length=120)
    kind: str
    config: dict = Field(default_factory=dict)
    notes: str = ""
    enabled: bool = True

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        v = v.strip().lower()
        if not SLUG.match(v):
            raise ValueError("lowercase letters, numbers and hyphens only (2-59 characters)")
        return v

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in engine.KINDS:
            raise ValueError(f"invalid type; use one of {', '.join(engine.KINDS)}")
        return v


class SourceOut(SourceIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    last_run_at: datetime | None
    last_count: int | None
    last_error: str | None


def _check(body: SourceIn) -> None:
    if body.slug in {p.id for p in portals.list_portals()}:
        raise AppError(f"'{body.slug}' is already an installed portal; use another identifier", 409)
    engine.expand(body.kind, body.config)  # validates the config shape


def _get(db: Session, source_id: int) -> CustomSource:
    src = db.get(CustomSource, source_id)
    if not src:
        raise NotFound("Fuente no encontrada")
    return src


@router.get("", response_model=list[SourceOut])
def list_sources(db: Session = Depends(get_db)):
    return db.query(CustomSource).order_by(CustomSource.name).all()


@router.get("/presets")
def presets(db: Session = Depends(get_db)):
    installed = {slug for (slug,) in db.query(CustomSource.slug)}
    return [{**p, "installed": p["slug"] in installed} for p in PRESETS]


@router.post("", response_model=SourceOut, status_code=201)
def create_source(body: SourceIn, db: Session = Depends(get_db)):
    _check(body)
    src = CustomSource(**body.model_dump())
    db.add(src)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise AppError("A source with that identifier already exists", 409) from e
    sync_search_queries(db)
    return src


@router.put("/{source_id}", response_model=SourceOut)
def update_source(source_id: int, body: SourceIn, db: Session = Depends(get_db)):
    src = _get(db, source_id)
    _check(body)
    for k, v in body.model_dump().items():
        setattr(src, k, v)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise AppError("A source with that identifier already exists", 409) from e
    sync_search_queries(db)
    return src


@router.delete("/{source_id}", status_code=204)
def delete_source(source_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, source_id))
    db.commit()
    sync_search_queries(db)


class TestIn(BaseModel):
    kind: str
    config: dict
    queries: list[str] = Field(default_factory=lambda: ["developer"])
    location: str | None = None


@router.post("/test")
def test_source(body: TestIn):
    """Run a config without saving it: the jobs it would find (first 15) and any errors."""
    jobs, errors = engine.run("test", body.kind, body.config, body.queries, body.location)
    return {"count": len(jobs), "items": jobs[:15], "errors": errors}


class DetectIn(BaseModel):
    url: str


@router.post("/detect")
def detect(body: DetectIn):
    found = engine.detect_board(body.url)
    if not found:
        raise AppError("That URL is not recognized as a Greenhouse, Lever, Ashby or Workable board", 422)
    return found

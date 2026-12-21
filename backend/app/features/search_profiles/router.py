from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import scheduler
from app.core.database import get_db
from app.core.errors import AppError, NotFound
from app.features.runs import manager
from app.features.search_profiles import service, suggest
from app.features.search_profiles.models import ProfileJob, SearchProfile
from app.features.search_profiles.schemas import SearchProfileIn, SearchProfileOut
from app.workspace import seen_jobs

router = APIRouter(prefix="/api/search-profiles", tags=["search-profiles"])


def _get(db: Session, profile_id: int) -> SearchProfile:
    profile = db.get(SearchProfile, profile_id)
    if not profile:
        raise NotFound("Search profile not found")
    return profile


def _out(db: Session, profile: SearchProfile, jobs: dict | None = None) -> SearchProfileOut:
    keys = service.profile_job_keys(db, profile.id)
    jobs = jobs if jobs is not None else seen_jobs.all_jobs()
    open_count = sum(1 for k in keys if jobs.get(k, {}).get("status") in ("new", "ranked"))
    return SearchProfileOut.model_validate(profile).model_copy(update={"job_count": len(keys), "open_count": open_count})


def _after_change(db: Session) -> None:
    scheduler.reschedule_profiles()
    service.sync_search_queries(db)


@router.get("", response_model=list[SearchProfileOut])
def list_profiles(db: Session = Depends(get_db)):
    jobs = seen_jobs.all_jobs()
    return [_out(db, p, jobs) for p in db.query(SearchProfile).order_by(SearchProfile.name)]


@router.post("", response_model=SearchProfileOut, status_code=201)
def create_profile(body: SearchProfileIn, db: Session = Depends(get_db)):
    profile = SearchProfile(**body.model_dump())
    db.add(profile)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise AppError("A profile with that name already exists", 409) from e
    _after_change(db)
    return _out(db, profile)


@router.get("/location-preview")
def location_preview(q: str = ""):
    """What the location filter understands of a profile's location text."""
    from app.features.search_profiles import location

    areas = location.profile_areas(q)
    return {"areas": sorted(location.label(a) for a in areas), "recognised": bool(areas) or not q.strip()}


@router.post("/suggest")
def suggest_profiles():
    """Plan new search profiles (and tweaks to the existing ones) from the candidate's profile and the results so far."""
    return {"id": manager.start_task("suggest_profiles", "Suggest search profiles", suggest.suggest)}


@router.get("/suggestions")
def suggestions(db: Session = Depends(get_db)):
    return suggest.load(db)


@router.post("/suggestions/tweaks/{index}/apply", response_model=SearchProfileOut)
def apply_suggested_tweak(index: int, db: Session = Depends(get_db)):
    profile = suggest.apply_tweak(db, index)
    _after_change(db)
    return _out(db, profile)


@router.get("/{profile_id}", response_model=SearchProfileOut)
def get_profile(profile_id: int, db: Session = Depends(get_db)):
    return _out(db, _get(db, profile_id))


@router.put("/{profile_id}", response_model=SearchProfileOut)
def update_profile(profile_id: int, body: SearchProfileIn, db: Session = Depends(get_db)):
    profile = _get(db, profile_id)
    for key, value in body.model_dump().items():
        setattr(profile, key, value)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise AppError("A profile with that name already exists", 409) from e
    _after_change(db)
    return _out(db, profile)


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = _get(db, profile_id)
    db.query(ProfileJob).filter_by(profile_id=profile.id).delete()
    db.delete(profile)
    db.commit()
    _after_change(db)


@router.post("/{profile_id}/run")
def run_profile(profile_id: int, db: Session = Depends(get_db)):
    return {"id": service.start_run(_get(db, profile_id))}


@router.post("/{profile_id}/recheck")
def recheck(profile_id: int, db: Session = Depends(get_db)):
    """Apply the profile's current filters to the open postings it found earlier."""
    profile = _get(db, profile_id)
    return {"id": manager.start_task("search", f"Re-check results: {profile.name}",
                                     lambda lr: service.recheck(profile.id, lr), search_profile_id=profile.id)}


@router.get("/{profile_id}/preview-args")
def preview_args(profile_id: int, db: Session = Depends(get_db)):
    """The exact portal CLI calls a run would make (no network)."""
    from app.workspace import portals

    profile = _get(db, profile_id)
    out = []
    for portal in service.portals_for(profile):
        for q in profile.queries:
            params = portals.SearchParams(q, profile.location, profile.jobage_days, profile.remote_only, profile.limit_per_query)
            out.append({"portal": portal.id, "args": portals.build_args(portal, params)})
    return out

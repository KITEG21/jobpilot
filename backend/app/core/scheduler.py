"""Saved searches on an interval (APScheduler in a background thread)."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import settings
from app.core.database import SessionLocal

log = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _run_profile(profile_id: int) -> None:
    from app.features.search_profiles import service
    from app.features.search_profiles.models import SearchProfile

    with SessionLocal() as db:
        profile = db.get(SearchProfile, profile_id)
        if profile and profile.active:
            log.info("scheduled run of search profile %s", profile.name)
            service.start_run(profile)


def reschedule_profiles() -> None:
    if _scheduler is None:
        return
    from app.features.search_profiles.models import SearchProfile

    for job in _scheduler.get_jobs():
        if job.id.startswith("profile-"):
            job.remove()
    with SessionLocal() as db:
        for p in db.query(SearchProfile).filter(SearchProfile.active, SearchProfile.schedule_hours > 0):
            _scheduler.add_job(
                _run_profile, "interval", hours=p.schedule_hours, args=[p.id], id=f"profile-{p.id}",
                coalesce=True, max_instances=1, replace_existing=True,
            )


def start() -> None:
    global _scheduler
    if not settings.scheduler_enabled or _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.start()
    reschedule_profiles()


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def next_runs() -> dict[int, str]:
    if _scheduler is None:
        return {}
    return {
        int(j.id.removeprefix("profile-")): j.next_run_time.isoformat()
        for j in _scheduler.get_jobs() if j.id.startswith("profile-") and j.next_run_time
    }

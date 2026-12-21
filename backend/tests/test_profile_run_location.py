"""A search profile run stores postings outside its location as skipped, with the reason, so they are not seen again."""

import threading

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.features.search_profiles import service
from app.features.search_profiles.models import SearchProfile
from app.workspace import seen_jobs


class _Run:
    def __init__(self):
        self.events, self.cancel = [], threading.Event()

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def _hit(title, where, **extra):
    return {"title": title, "company": f"{title} Co", "url": f"https://jobs.test/{title.replace(' ', '-')}", "location": where,
            "posted_date": None, "deadline": None, "portal": "demo-search", "extra": extra}


@pytest.fixture
def profile_db(needs_tools, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(engine)
    monkeypatch.setattr(service, "SessionLocal", Session)
    with Session() as db:
        db.add(SearchProfile(name="Backend LATAM", queries=[".NET backend developer"], location="LATAM", remote_only=True))
        db.commit()
        profile_id = db.query(SearchProfile).one().id
    hits = [
        _hit("Java Developer", "Remote - Latin America"),
        _hit("Data Scientist", "Brazil"),
        _hit("Brazil Dev", "São Paulo, Brazil (remote)"),
        _hit("Latam Dev", "Remote - Latin America"),
        _hit("World Dev", "Worldwide"),
        _hit("London Dev", "London (remote)"),
        _hit("US Dev", "Remote US"),
        _hit("Unclear Dev", "Remote"),
        _hit("Office Dev", "Bogotá, Colombia", remoteModality="no_remote"),
        _hit("Restricted Dev", "Remote (region-restricted)", remoteModality="remote_local", countries=["AR"]),
    ]
    monkeypatch.setattr(service, "_search_tasks", lambda db, profile: [("demo-search", "'backend'", lambda: hits)])
    monkeypatch.setattr(service, "sources_for", lambda db, profile: [])
    return profile_id


def test_postings_outside_the_location_are_skipped_with_the_reason(profile_db):
    lr = _Run()
    summary = service.run_profile(profile_db, lr)
    jobs = {j["title"]: j for j in seen_jobs.all_jobs().values()}
    kept = {t for t, j in jobs.items() if j["status"] == "new"}
    assert kept == {"Brazil Dev", "Latam Dev", "World Dev", "Unclear Dev", "Restricted Dev"}
    assert jobs["London Dev"]["status"] == "skipped" and "London (remote) is outside LATAM" in jobs["London Dev"]["skip_reason"]
    assert jobs["US Dev"]["status"] == "skipped"
    # Remote only: an on-site posting is skipped even inside the area
    assert jobs["Office Dev"]["status"] == "skipped" and "remote only" in jobs["Office Dev"]["skip_reason"]
    assert summary["outside_location"] == 3 and summary["new"] == 5
    # Not a fit for a backend profile: another stack, another job
    assert "another stack: Java" in jobs["Java Developer"]["skip_reason"] and jobs["Java Developer"]["status"] == "skipped"
    assert "a data role" in jobs["Data Scientist"]["skip_reason"] and summary["not_a_fit"] == 2
    assert summary["moderate"] == 5 and summary["good"] == 0

"""The Jobs list's "Application" filter: each posting's row in the tracker, by link or by company + role."""

import json

import pytest

from app.core.errors import AppError
from app.features.jobs import router

JOB = {"first_seen": "2026-12-01", "fit": "high", "status": "new", "portal": "manual", "source": "cli"}


@pytest.fixture
def jobs(workspace):
    # The fixture tracker: Acme · Backend Dev drafted (source https://acme.test/1), Beta · API Engineer applied
    seen = {
        "acme": {**JOB, "title": "Backend Dev", "company": "ACME", "url": "https://elsewhere.test/a"},
        "beta": {**JOB, "title": "API Engineer", "company": "Beta", "url": "https://beta.test/other"},
        "by-link": {**JOB, "title": "Renamed role", "company": "Acme Corp", "url": "https://acme.test/1/"},
        "gamma": {**JOB, "title": "Data Engineer", "company": "Gamma", "url": "https://gamma.test/1"},
    }
    (workspace / "job_scraper" / "seen_jobs.json").write_text(json.dumps({"seen": seen}), encoding="utf-8")
    return workspace


def keys(application=None, sort="score"):
    out = router.list_jobs(status=["new"], application=application, sort=sort, profile_id=None, portal=None, q=None,
                           min_score=None, db=None)
    return {j["key"]: j["application"] for j in out["items"]}


def test_each_posting_carries_its_tracker_status(jobs):
    assert keys() == {"acme": "drafted", "beta": "applied", "by-link": "drafted", "gamma": None}


def test_not_applied_keeps_drafts_and_untracked(jobs):
    assert set(keys("not_applied")) == {"acme", "by-link", "gamma"}
    assert set(keys("untracked")) == {"gamma"}
    assert set(keys("sent")) == {"beta"}
    assert set(keys("applied")) == {"beta"} and keys("interview") == {}


def test_an_unknown_filter_is_refused(jobs):
    with pytest.raises(AppError):
        keys("maybe")


def test_sorting_puts_unknown_values_last(jobs):
    seen = json.loads((jobs / "job_scraper" / "seen_jobs.json").read_text(encoding="utf-8"))
    seen["seen"]["gamma"].update(posted_date="2026-12-10", deadline="2027-01-05")
    seen["seen"]["beta"].update(posted_date="2026-11-01", deadline="2026-12-31")
    (jobs / "job_scraper" / "seen_jobs.json").write_text(json.dumps(seen), encoding="utf-8")
    assert list(keys(sort="posted"))[:2] == ["gamma", "beta"]
    assert list(keys(sort="deadline"))[:2] == ["beta", "gamma"]
    assert list(keys(sort="company")) == ["acme", "by-link", "beta", "gamma"]
    with pytest.raises(AppError):
        keys(sort="random")

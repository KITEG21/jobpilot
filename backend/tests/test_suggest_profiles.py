"""Suggested search profiles: what the AI proposes is checked against what exists before anything is offered."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.features.search_profiles import suggest
from app.features.search_profiles.models import SearchProfile
from app.features.sources.models import CustomSource


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(suggest.settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(suggest.portals, "list_portals", lambda: [
        suggest.portals.Portal(id="linkedin-search", name="LinkedIn", description="LinkedIn jobs", enabled=True, version=None, has_cli=True),
        suggest.portals.Portal(id="jobnet-search", name="Jobnet", description="Danish jobs", enabled=False, version=None, has_cli=True),
    ])
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(SearchProfile(name=".NET", queries=[".NET developer", "Dev .NET"], title_keywords=[".NET"], exclude_keywords=[]))
        session.add(CustomSource(slug="wwr-backend", name="We Work Remotely", kind="rss", config={}, enabled=True))
        session.commit()
        yield session


def _suggestion(**kw):
    base = dict(name="Data Engineering · Remote", description="Data roles", why="Spark and Airflow in two roles",
                priority="high", queries=["Data Engineer", "Engenheiro de Dados", "data engineer"], title_keywords=["Data"],
                exclude_keywords=["Lead"], location="", remote_only=True, portals=["linkedin-search", "indeed"],
                jobage_days=400)
    return suggest.SuggestedProfile(**{**base, **kw})


def test_suggestions_are_checked_against_what_exists(db):
    plan = suggest.SearchPlan(
        assessment="Only .NET is covered.",
        profiles=[_suggestion(), _suggestion(name=" .net "), _suggestion(name="Data Engineering · Remote"), _suggestion(name="Empty", queries=[])],
        tweaks=[
            suggest.ProfileTweak(profile=".NET", reason="Portuguese titles missing", add_queries=["Desenvolvedor C#"],
                                 remove_queries=["Dev .NET"], add_title_keywords=[], add_exclude_keywords=["Estágio"]),
            suggest.ProfileTweak(profile="Ghost", reason="x", add_queries=["a"], remove_queries=[], add_title_keywords=[], add_exclude_keywords=[]),
            suggest.ProfileTweak(profile=".NET", reason="nothing", add_queries=[], remove_queries=[], add_title_keywords=[], add_exclude_keywords=[]),
        ],
    )
    out = suggest._sanitize(plan, db)
    # Duplicates of an existing profile or of another suggestion, and profiles with no query, are dropped
    assert [s["profile"]["name"] for s in out["profiles"]] == ["Data Engineering · Remote"]
    profile = out["profiles"][0]["profile"]
    # Unknown sources are dropped, the age is clamped and repeated queries are merged
    assert profile["portals"] == ["linkedin-search"] and profile["jobage_days"] == 60
    assert profile["queries"] == ["Data Engineer", "Engenheiro de Dados"] and profile["location"] is None
    # Only tweaks of profiles that exist, and that change something
    assert [t["profile"] for t in out["tweaks"]] == [".NET"]


def test_a_tweak_is_applied_once_and_shows_as_applied(db):
    plan = suggest.SearchPlan(assessment="", profiles=[_suggestion()], tweaks=[suggest.ProfileTweak(
        profile=".NET", reason="r", add_queries=["Desenvolvedor C#"], remove_queries=["dev .net"], add_title_keywords=["C#"],
        add_exclude_keywords=["Estágio"])])
    suggest._path().parent.mkdir(parents=True)
    suggest._path().write_text(json.dumps({"created_at": "x", "model": "m", **suggest._sanitize(plan, db)}), encoding="utf-8")

    saved = suggest.load(db)
    assert not saved["tweaks"][0]["applied"] and not saved["profiles"][0]["added"]
    profile = suggest.apply_tweak(db, 0)
    assert profile.queries == [".NET developer", "Desenvolvedor C#"]
    assert profile.title_keywords == [".NET", "C#"] and profile.exclude_keywords == ["Estágio"]
    assert suggest.load(db)["tweaks"][0]["applied"]

    db.add(SearchProfile(**saved["profiles"][0]["profile"]))
    db.commit()
    assert suggest.load(db)["profiles"][0]["added"]


def test_suggest_needs_a_profile(db, monkeypatch):
    monkeypatch.setattr(suggest.candidate, "load", lambda: None)
    with pytest.raises(suggest.AppError, match="profile"):
        suggest._evidence(db)

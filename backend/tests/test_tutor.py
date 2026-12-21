"""The tutor: the plan the AI returns is cleaned before it is kept, and the candidate's progress survives a rebuild."""

import pytest

from app.core.errors import AppError, NotFound
from app.features.runs.manager import LiveRun
from app.features.tutor import service


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(service.settings, "data_dir", tmp_path / "data")


def _skill(**kw):
    base = dict(name="Docker", kind="technology", why="Gap in 5 postings", demand="5 of 20", level_now="none", priority="high",
                weeks=40, learning_path=["Containerize the API", "containerize the api", " "], experience_ideas=["At work"],
                resources=["Docker docs"])
    return service.SkillAdvice(**{**base, **kw})


def _project(**kw):
    base = dict(name="Order service", pitch="A queue-backed API", skills=["Docker"], milestones=["API", "Queue"],
                deliverables=["README"], difficulty="moderate", weeks=0, cv_bullet="Built an order service", priority="high")
    return service.ProjectIdea(**{**base, **kw})


def _plan(**kw):
    base = dict(assessment=" Mid backend. ", direction="Backend", skills=[_skill()], projects=[_project()])
    return service.GrowthPlan(**{**base, **kw})


def test_plan_is_cleaned_before_it_is_kept():
    plan = _plan(
        skills=[_skill(), _skill(name=" docker "), _skill(name=" "), *[_skill(name=f"Tool {i}") for i in range(12)]],
        projects=[_project(), _project(name="ORDER SERVICE"), _project(name="No steps", milestones=[])],
    )
    out = service._sanitize(plan)
    assert out["assessment"] == "Mid backend."
    # Repeated or empty names are dropped, the list is capped and ids follow the order
    assert [s["id"] for s in out["skills"]] == [f"s{i}" for i in range(1, service.MAX_SKILLS + 1)]
    assert out["skills"][0]["name"] == "Docker" and out["skills"][1]["name"] == "Tool 0"
    # Weeks are clamped and repeated or blank steps are merged away
    assert out["skills"][0]["weeks"] == 12 and out["skills"][0]["learning_path"] == ["Containerize the API", "containerize the api"]
    # A project without milestones is not a plan; weeks fall back to a default
    assert [p["name"] for p in out["projects"]] == ["Order service"] and out["projects"][0]["weeks"] == 4


def test_progress_survives_a_rebuild(monkeypatch):
    monkeypatch.setattr(service, "_profile_block", lambda: "<candidate_profile>x</candidate_profile>")
    monkeypatch.setattr(service, "market_evidence", lambda: "<market></market>")
    monkeypatch.setattr(service.registry, "complete_json", lambda *a, **k: (_plan(), "test-model"))
    lr = LiveRun(1)
    service.generate(lr)
    assert service.load()["skills"][0]["status"] == "todo"
    service.set_status("s1", "doing")
    service.set_status("p1", "done")
    # The AI renames nothing: same items come back, now with the progress made
    service.generate(lr)
    plan = service.load()
    assert plan["skills"][0]["status"] == "doing" and plan["projects"][0]["status"] == "done"
    with pytest.raises(AppError):
        service.set_status("s1", "finished")
    with pytest.raises(NotFound):
        service.set_status("s99", "done")


def test_market_evidence_counts_repeated_gaps(monkeypatch):
    jobs = {f"j{i}": {"title": "Backend", "company": "Acme", "rank_score": 50, "gaps": ["No Kubernetes experience"], "strengths": []}
            for i in range(3)}
    jobs["j9"] = {"title": "Dev", "company": "Beta", "rank_score": 80, "gaps": ["Limited cloud exposure"], "strengths": ["C# depth"]}
    monkeypatch.setattr(service.seen_jobs, "all_jobs", lambda: jobs)
    monkeypatch.setattr(service.tracker, "read_rows", lambda: [])
    text = service.market_evidence()
    assert "3× No Kubernetes experience" in text and "- Limited cloud exposure" in text and "Ranked postings analysed: 4" in text


def test_chat_keeps_the_conversation(monkeypatch):
    monkeypatch.setattr(service, "_profile_block", lambda: "<candidate_profile>x</candidate_profile>")
    monkeypatch.setattr(service, "market_evidence", lambda: "<market></market>")
    seen = {}

    def fake(db, task, system, prompt, schema, provider=None):
        seen["prompt"] = prompt
        return service.TutorReply(reply="Build a queue consumer first.", suggestions=["How do I test it?"]), "test-model"

    monkeypatch.setattr(service.registry, "complete_json", fake)
    service.chat("What should I learn first?", LiveRun(1))
    service.chat("And after that?", LiveRun(2))
    assert "candidate: What should I learn first?" not in seen["prompt"] and "user: What should I learn first?" in seen["prompt"]
    state = service.chat_state()
    assert [m["role"] for m in state["messages"]] == ["user", "assistant", "user", "assistant"]
    assert state["suggestions"] == ["How do I test it?"]
    service.clear_chat()
    assert service.chat_state()["messages"] == []

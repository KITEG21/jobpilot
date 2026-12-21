"""Moving a posting through the pipeline, and the chat assistant's actions (validated against the real data)."""

import json
import threading

import pytest

from app.core.errors import AppError
from app.features.assistant import service
from app.features.assistant.profile_edits import ProfileEdit
from app.features.assistant.service import Action, AssistantReply
from app.features.jobs import pipeline
from app.workspace import seen_jobs, tracker


def _jobs(workspace):
    jobs = {
        "acme_dev": {"title": "Backend Dev", "company": "Acme", "url": "https://acme.test/1", "status": "ranked", "rank_score": 80},
        "gamma_ml": {"title": "ML Engineer", "company": "Gamma", "url": "https://gamma.test/9", "status": "new",
                     "deadline": "2027-01-10"},
    }
    (workspace / "job_scraper" / "seen_jobs.json").write_text(json.dumps({"seen": jobs}), encoding="utf-8")


def test_ensure_row_reuses_the_existing_one(workspace):
    _jobs(workspace)
    assert pipeline.ensure_row("acme_dev")["id"] == 0
    assert len(tracker.read_rows()) == 2


def test_ensure_row_drafts_a_posting_that_has_none(workspace):
    _jobs(workspace)
    row = pipeline.ensure_row("gamma_ml")
    assert (row["company"], row["role"], row["status"], row["deadline"]) == ("Gamma", "ML Engineer", "drafted", "2027-01-10")
    assert len(tracker.read_rows()) == 3
    assert pipeline.ensure_row("gamma_ml")["id"] == row["id"]  # not duplicated


def test_set_stage_creates_the_row_and_sets_status_and_note(workspace):
    _jobs(workspace)
    row = pipeline.set_stage("gamma_ml", "interview", "call on monday, 10am")
    assert row["status"] == "interview"
    assert "call on monday - 10am" in row["notes"]
    with pytest.raises(AppError):
        pipeline.set_stage("gamma_ml", None, "  ")


class _Run:
    def __init__(self):
        self.events, self.cancel = [], threading.Event()

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def test_actions_are_validated_against_the_data(workspace):
    _jobs(workspace)
    bad_key = service.execute(None, Action(type="set_job_status", job_keys=["nope"], status="skipped"))
    assert bad_key["ok"] is False
    bad_status = service.execute(None, Action(type="set_job_status", job_keys=["acme_dev"], status="ranked"))
    assert bad_status["ok"] is False  # ranked comes only from rank_state.py
    assert seen_jobs.get("acme_dev")["status"] == "ranked"
    bad_page = service.execute(None, Action(type="open_page", page="admin"))
    assert bad_page["ok"] is False


def test_discard_and_stage_actions_run(workspace):
    _jobs(workspace)
    out = service.execute(None, Action(type="set_job_status", job_keys=["acme_dev", "gamma_ml"], status="skipped"))
    assert out["ok"] and "2 postings" in out["label"]
    assert seen_jobs.get("gamma_ml")["status"] == "skipped"
    out = service.execute(None, Action(type="set_stage", job_key="acme_dev", status="applied"))
    assert out["ok"] and tracker.read_rows()[0]["status"] == "applied"
    out = service.execute(None, Action(type="set_stage", job_key="acme_dev", status="maybe"))
    assert out["ok"] is False
    assert service.execute(None, Action(type="open_page", page="pipeline"))["link"] == "/pipeline"


def test_chat_runs_the_actions_the_model_chose_and_keeps_the_history(workspace, monkeypatch):
    _jobs(workspace)
    monkeypatch.setattr(service.settings, "data_dir", workspace / "data")
    seen_prompts = []

    def fake(db, task, system, prompt, schema, provider=None):
        seen_prompts.append(prompt)
        assert task == "assistant" and schema is AssistantReply
        return AssistantReply(reply="Discarded.", actions=[Action(type="set_job_status", job_keys=["gamma_ml"], status="skipped")],
                              suggestions=["Show the best ranked"]), "fake"

    monkeypatch.setattr(service.registry, "complete_json", fake)
    lr = _Run()
    assert service.chat("discard the ML one", lr) == {"actions": 1}
    assert "acme_dev | Backend Dev | Acme | ranked | 80" in seen_prompts[0]  # the model sees the listed keys
    state = service.state()
    assert [m["role"] for m in state["messages"]] == ["user", "assistant"]
    assert state["messages"][1]["actions"][0]["ok"] is True
    assert state["suggestions"] == ["Show the best ranked"]
    service.chat("and now?", lr)
    assert "user: discard the ML one" in seen_prompts[1]
    service.clear()
    assert service.state()["messages"] == []


# --- profile edits ---


def _profile():
    from app.features.candidate import service as candidate
    from app.features.candidate.schemas import Competency, Experience, Profile

    candidate.save(Profile(
        competencies=[Competency(category="Backend", items="C#, SQL")],
        experience=[Experience(title="Senior Dev", company="Acme Corp", start="2023", bullets=["Cut costs 30%"]),
                    Experience(title="Dev", company="Beta", start="2020", end="2023")],
    ))
    return candidate


def test_edit_profile_merges_skills_without_duplicates_and_keeps_a_backup(workspace):
    candidate = _profile()
    edits = [ProfileEdit(kind="add_skills", category="backend", skills=["sql", "Redis", "Kafka"]),
             ProfileEdit(kind="add_skills", category="Cloud", skills=["Azure"]),
             ProfileEdit(kind="add_bullet", company="acme", text="Cut cloud costs 30% with Redis caching", first=True),
             ProfileEdit(kind="add_bullet", company="Nowhere", text="x")]
    out = service.execute(None, Action(type="edit_profile", edits=edits))
    assert out["ok"] and "skipped" in out["label"]
    p = candidate.load()
    assert [(c.category, c.items) for c in p.competencies] == [("Backend", "C#, SQL, Redis, Kafka"), ("Cloud", "Azure")]
    assert p.experience[0].bullets[0] == "Cut cloud costs 30% with Redis caching"
    assert candidate.status()["dirty"]  # saved, not applied to the engine yet
    assert any((candidate._dir() / ".versions").iterdir())


def test_edit_profile_rejects_what_it_cannot_place(workspace):
    candidate = _profile()
    bad = [ProfileEdit(kind="add_bullet", company="Nowhere", text="x"), ProfileEdit(kind="add_skills", category="Backend", skills=[]),
           ProfileEdit(kind="set_competency", category="Backend", skills=["C#"])]  # would drop SQL
    out = service.execute(None, Action(type="edit_profile", edits=bad))
    assert out["ok"] is False
    assert candidate.load().competencies[0].items == "C#, SQL"
    assert service.execute(None, Action(type="edit_profile"))["ok"] is False


def test_edit_profile_needs_a_profile(workspace):
    out = service.execute(None, Action(type="edit_profile", edits=[ProfileEdit(kind="set_summary", text="x")]))
    assert out["ok"] is False and "no profile" in out["label"]

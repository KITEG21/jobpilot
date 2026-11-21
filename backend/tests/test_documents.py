"""An application's documents: preview info, version history, restore, and the /redraft arguments."""

import time

import pytest

from app.core.errors import AppError
from app.features.documents import service
from app.workspace import bundle


@pytest.fixture
def docs(workspace):
    (workspace / "cv").mkdir()
    (workspace / "cover_letters").mkdir()
    for rel, body in (("cv/a.tex", "cv v1"), ("cv/a.pdf", "%PDF cv v1"), ("cover_letters/a.tex", "letter v1"), ("cover_letters/a.pdf", "%PDF letter v1")):
        (workspace / rel).write_text(body, encoding="utf-8")
    return workspace


def test_documents_lists_both_and_the_pdf(docs):
    d = service.documents(0)
    assert d["cv"]["source"] == "cv/a.tex" and d["cv"]["pdf"] == "cv/a.pdf"
    assert d["cover"]["pdf"] == "cover_letters/a.pdf"
    assert d["cv"]["versions"] == [] and d["run_id"] is None
    assert service.documents(1)["cover"] is None  # row 1 has no cover letter


def test_posting_is_found_by_the_cv_name(workspace):
    folder = workspace / "documents" / "applications" / "acme_backend_dev"
    folder.mkdir(parents=True)
    (folder / "job_posting.md").write_text("posting", encoding="utf-8")
    assert service._posting({"cv_file": "cv/main_acme_backend_dev.tex"}) == "documents/applications/acme_backend_dev/job_posting.md"
    assert service._posting({"cv_file": "cv/other.tex"}) is None


def test_restore_keeps_the_current_version(docs):
    first = service.snapshot(docs / "cv" / "a.tex")
    (docs / "cv" / "a.tex").write_text("cv v2", encoding="utf-8")
    (docs / "cv" / "a.pdf").write_text("%PDF cv v2", encoding="utf-8")
    assert [v["id"] for v in service.documents(0)["cv"]["versions"]] == [first]

    time.sleep(1.1)  # version ids have one-second resolution
    after = service.restore(0, "cv", first)
    assert (docs / "cv" / "a.tex").read_text(encoding="utf-8") == "cv v1"
    assert len(after["cv"]["versions"]) == 2  # v2 went to the history before v1 came back
    assert (docs / "cover_letters" / "a.tex").read_text(encoding="utf-8") == "letter v1"  # the other document is untouched
    with pytest.raises(AppError):
        service.restore(0, "cv", "../../CLAUDE")


def test_redraft_snapshots_and_passes_the_row_to_the_agent(docs, monkeypatch):
    calls = {}
    monkeypatch.setattr(service.registry, "agent_for_workflows", lambda db, provider: "agent")
    monkeypatch.setattr(service.manager, "start_workflow", lambda agent, cmd, args: calls.update(cmd=cmd, args=args) or 42)
    monkeypatch.setattr(service.manager, "live", lambda run_id: None)

    assert service.redraft(None, 0, "cv", "Más conciso,\n destaca .NET", False, None) == {"run_id": 42}
    assert calls["cmd"] == "redraft"
    assert calls["args"] == (
        "row=0 docs=cv review=no cv=cv/a.tex cover=cover_letters/a.tex posting=- url=https://acme.test/1 "
        "-- Más conciso, destaca .NET"
    )
    assert len(service.documents(0)["cv"]["versions"]) == 1  # the previous CV was kept
    assert service.documents(0)["cover"]["versions"] == []  # only the redrafted document
    with pytest.raises(AppError):
        service.redraft(None, 1, "cover", "", False, None)  # row 1 has no cover letter to redraft


def test_owned_workflows_reach_an_existing_workspace(workspace, tmp_path, monkeypatch):
    engine = tmp_path / "engine"
    (engine / ".claude" / "commands").mkdir(parents=True)
    (engine / ".claude" / "commands" / "redraft.md").write_text("# /redraft", encoding="utf-8")
    (workspace / ".claude" / "commands").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(bundle.settings, "engine_path", engine)
    assert bundle.sync_owned() == [".claude/commands/redraft.md"]
    assert bundle.sync_owned() == []  # already in sync

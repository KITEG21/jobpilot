"""Tests run against a temporary copy of a minimal workspace (tools/ from the real one when present),
never against the user's own files."""

import json
import shutil
from pathlib import Path

import pytest

from app.core.config import settings

REAL_WORKSPACE = settings.workspace_path

TRACKER = (
    "date,company,sector,role,role_type,channel,status,contact_person,fit_rating,notes,cv_file,cover_letter_file,source,deadline\n"
    "2026-11-01,Acme,Fintech,Backend Dev,backend,online,drafted,,70,first note,cv/a.tex,cover_letters/a.tex,https://acme.test/1,\n"
    "2026-11-02,Beta,SaaS,API Engineer,backend,portal,applied,,65,,cv/b.tex,,https://beta.test/2,2026-12-31\n"
)

SKILL = """---
name: demo-search
version: 1.0.0
enabled: true  # set to false to skip
---

# Demo

- `--query <text>` / `-q` — **required.** Keywords.
- `--jobage <days>` — recency.
- `--limit <n>` — cap.
- `--format json|table` — output.
"""


@pytest.fixture
def workspace(tmp_path, monkeypatch) -> Path:
    ws = tmp_path / "ws"
    (ws / ".claude" / "skills" / "job-scraper").mkdir(parents=True)
    (ws / ".claude" / "skills" / "job-application-assistant").mkdir(parents=True)
    (ws / ".agents" / "skills" / "demo-search" / "cli" / "src").mkdir(parents=True)
    (ws / "job_scraper").mkdir()
    (ws / "CLAUDE.md").write_text("# Candidate\n", encoding="utf-8")
    (ws / "job_search_tracker.csv").write_bytes(TRACKER.encode())
    (ws / "job_scraper" / "seen_jobs.json").write_text(json.dumps({"seen": {}}), encoding="utf-8")
    (ws / ".claude" / "skills" / "job-scraper" / "search-queries.md").write_text("# Search Queries\n\nmanual text\n", encoding="utf-8")
    (ws / ".agents" / "skills" / "demo-search" / "SKILL.md").write_text(SKILL, encoding="utf-8")
    (ws / ".agents" / "skills" / "demo-search" / "cli" / "src" / "cli.ts").write_text("", encoding="utf-8")
    if (REAL_WORKSPACE / "tools").is_dir():
        shutil.copytree(REAL_WORKSPACE / "tools", ws / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(settings, "workspace_path", ws)
    return ws


@pytest.fixture
def needs_tools(workspace):
    if not (workspace / "tools" / "rank_state.py").is_file():
        pytest.skip("the real workspace's tools/ is not available")
    return workspace

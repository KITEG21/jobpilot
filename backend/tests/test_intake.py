"""Adding a posting by link: metadata from the page, the portal, and storage through scrape_state.py (dedup included)."""

import json
import threading

import pytest

from app.core.errors import AppError
from app.features.jobs import intake
from app.workspace import seen_jobs

LD = {"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "x"}, {
    "@type": "JobPosting", "title": " Senior  Backend Engineer ", "datePosted": "2026-12-01T10:00:00Z", "validThrough": "2027-01-15",
    "hiringOrganization": {"@type": "Organization", "name": "Acme Payments"}, "jobLocationType": "TELECOMMUTE",
    "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Madrid", "addressCountry": "ES"}}]}]}
HTML = f'<html><head><title>Jobs</title><script type="application/ld+json">{json.dumps(LD)}</script></head><body></body></html>'


def test_meta_from_json_ld():
    assert intake.meta_from_html(HTML) == {"title": "Senior Backend Engineer", "company": "Acme Payments",
                                          "location": "Madrid, ES (remote)", "posted_date": "2026-12-01", "deadline": "2027-01-15"}


def test_meta_falls_back_to_the_title():
    meta = intake.meta_from_html('<html><head><meta property="og:title" content="Data Engineer - Beta Corp"></head></html>')
    assert meta["title"] and meta["title"] != "Data Engineer - Beta Corp" or meta["company"]


def test_portal_for(workspace):
    # The fixture workspace has a demo-search portal: its site maps to it, so /rank can use the portal's CLI
    assert intake.portal_for("https://www.demo.example/jobs/1") == "demo-search"
    assert intake.portal_for("https://jobs.acme.test/1") == "manual"


class _Run:
    def __init__(self):
        self.events, self.cancel = [], threading.Event()

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def test_add_stores_ranks_and_dedups(needs_tools, monkeypatch):
    monkeypatch.setattr(intake, "_fetch_html", lambda url: HTML)
    monkeypatch.setattr(intake.ranking, "fetch_posting", lambda job: ("Senior Backend Engineer at Acme. " * 20, None))
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append((keys, texts)) or {"scored": 1})

    out = intake.add(None, _Run(), "https://jobs.acme.test/postings/42")
    job = seen_jobs.all_jobs()[out["key"]]
    assert (job["title"], job["company"], job["status"], job["fit"], job["source"]) == ("Senior Backend Engineer", "Acme Payments", "new", "high", "cli")
    assert job["deadline"] == "2027-01-15" and ranked == [([out["key"]], None)]

    again = intake.add(None, _Run(), "https://jobs.acme.test/postings/42/")
    assert again == {"key": out["key"], "url": "https://jobs.acme.test/postings/42", "existing": True} and len(ranked) == 1


def test_add_with_pasted_text_and_overrides(needs_tools, monkeypatch):
    monkeypatch.setattr(intake, "_fetch_html", lambda url: None)  # e.g. a sign-in wall
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append(texts))
    out = intake.add(None, _Run(), "https://www.linkedin.example/jobs/view/1", title="Platform Engineer", company="Gamma",
                     text="We are hiring a Platform Engineer. " * 10)
    assert seen_jobs.all_jobs()[out["key"]]["company"] == "Gamma"
    assert ranked[0] == {out["key"]: ("We are hiring a Platform Engineer. " * 10).strip()}


def test_add_refuses_what_was_already_applied(needs_tools, monkeypatch):
    # The fixture tracker has Beta · API Engineer as applied
    monkeypatch.setattr(intake, "_fetch_html", lambda url: None)
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    with pytest.raises(AppError, match="You already applied"):
        intake.add(None, _Run(), "https://beta.test/new-link", title="API Engineer", company="Beta", text="x " * 200, rank=False)


def test_add_by_text_alone(needs_tools, monkeypatch):
    """No link (the page cannot be read, or there is none): the AI reads role and company from the text."""
    def fail(url):
        raise AssertionError("no page to fetch")

    monkeypatch.setattr(intake, "_fetch_html", fail)
    monkeypatch.setattr(intake.ranking, "fetch_posting", lambda job: fail(job))
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    monkeypatch.setattr(intake.registry, "complete_json", lambda db, task, system, prompt, schema, provider=None: (schema(
        title="Data Engineer", company="Delta", location="Lisbon", posted_date=None, deadline="2027-02-01"), "fake"))
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append(texts))
    text = "Delta is hiring a Data Engineer in Lisbon. Python, Spark, Airflow. " * 3
    out = intake.add(None, _Run(), "", text=text)
    job = seen_jobs.get(out["key"])
    assert (job["title"], job["company"], job["location"], job["deadline"]) == ("Data Engineer", "Delta", "Lisbon", "2027-02-01")
    assert intake.is_manual_url(job["url"]) and job["posting_file"].endswith("Delta - Data Engineer.txt")
    assert ranked == [{out["key"]: text.strip()}]
    # The same text again is recognised, not added twice
    assert intake.add(None, _Run(), "", text=text, rank=False)["existing"]


def test_add_by_text_needs_enough_text():
    with pytest.raises(AppError, match="text"):
        intake.add(None, _Run(), "", text="Data Engineer")


def test_text_only_postings_have_no_form_to_open(workspace):
    from app.features.applications import service as applications

    url = intake.manual_url("Delta", "Data Engineer", "x")
    with pytest.raises(AppError, match="added from its text"):
        applications.create(None, None, None, url, None, None)


def test_add_needs_a_link():
    with pytest.raises(AppError):
        intake.add(None, _Run(), "acme.test/jobs/1")


def test_pasted_text_is_saved_and_reused_by_every_step(needs_tools, monkeypatch):
    from app.features.ranking import service as ranking
    from app.workspace import postings

    monkeypatch.setattr(intake, "_fetch_html", lambda url: None)
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    monkeypatch.setattr(intake.ranking, "triage", lambda *a, **k: None)
    url = "https://careers.acme.test/jobdetails?id=1&title=Dev"
    text = "Analista Pleno | Desenvolvimento Python. Requisitos: Python, SQL. " * 5
    out = intake.add(None, _Run(), url, title="Analista Pleno", company="Acme / Brasil", text=text)
    job = seen_jobs.get(out["key"])
    assert job["posting_file"] == "documents/postings/Acme Brasil - Analista Pleno.txt"
    # Ranking, the fit analysis and assisted applying read it instead of the page
    assert ranking.fetch_posting(job) == (text.strip() + "\n", None)
    # /apply gets the text, not the URL it cannot fetch
    args = postings.workflow_arguments("apply", url)
    assert args.startswith("Analista Pleno") and args.endswith(url)
    assert postings.workflow_arguments("apply", "https://other.test/x") == "https://other.test/x"
    assert postings.workflow_arguments("redraft", url) == url


def test_text_pasted_later_attaches_to_the_existing_posting(needs_tools, monkeypatch):
    monkeypatch.setattr(intake, "_fetch_html", lambda url: None)
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append(texts))
    url = "https://jobs.zeta.test/9"
    monkeypatch.setattr(intake.ranking, "fetch_posting", lambda job: (None, "HTTP 403"))
    with pytest.raises(AppError):
        intake.add(None, _Run(), url)  # no title, company or text: cannot be added
    out = intake.add(None, _Run(), url, title="Dev", company="Zeta", rank=False, text="")
    assert "posting_file" not in seen_jobs.get(out["key"])
    again = intake.add(None, _Run(), url, text="Zeta is hiring a Dev. " * 12)
    assert again["existing"] and seen_jobs.get(out["key"])["posting_file"].endswith("Zeta - Dev.txt")
    assert ranked and out["key"] in ranked[0]


def test_workflows_carry_the_workspace_allowlist(workspace, monkeypatch):
    import json as _json

    from app.ai.providers import cli

    (workspace / ".claude" / "settings.json").write_text(_json.dumps({"permissions": {"allow": ["Bash(python tools/fetch_page.py:*)"]}}), encoding="utf-8")
    monkeypatch.setattr(cli, "resolve_exe", lambda name: "claude")
    argv = cli.ClaudeCode().agent_command("apply", "https://x.test")
    assert argv[argv.index("--allowedTools") + 1] == "Bash(python tools/fetch_page.py:*)"
    assert "--resume" in cli.ClaudeCode().agent_command("apply", "x", resume="abc")


def test_headless_claude_may_use_the_web_unless_turned_off(workspace, monkeypatch):
    from app.ai.providers import cli

    monkeypatch.setattr(cli, "resolve_exe", lambda name: "claude")
    argv = cli.ClaudeCode().chat_command("hi")
    tools_ = argv[argv.index("--allowedTools") + 1:]
    assert "WebSearch" in tools_ and "WebFetch" in tools_
    monkeypatch.setattr(cli.settings, "claude_allow_web", False)
    assert "WebSearch" not in cli.ClaudeCode().chat_command("hi")

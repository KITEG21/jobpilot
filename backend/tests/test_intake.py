"""Adding a posting by link: metadata from the page, the portal, and storage through scrape_state.py (dedup included)."""

import json
import threading

import pytest

from app.ai.base import AIError
from app.core.errors import AppError
from app.features.jobs import extract, intake
from app.features.ranking import service as ranking
from app.workspace import seen_jobs

REAL_FETCH_POSTING = ranking.fetch_posting

LD = {"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "x"}, {
    "@type": "JobPosting", "title": " Senior  Backend Engineer ", "datePosted": "2026-12-01T10:00:00Z", "validThrough": "2027-01-15",
    "hiringOrganization": {"@type": "Organization", "name": "Acme Payments"}, "jobLocationType": "TELECOMMUTE",
    "employmentType": "FULL_TIME", "baseSalary": {"@type": "MonetaryAmount", "currency": "EUR", "value": {
        "@type": "QuantitativeValue", "minValue": 50000, "maxValue": 60000, "unitText": "YEAR"}},
    "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Madrid", "addressCountry": "ES"}}]}]}
HTML = f'<html><head><title>Jobs</title><script type="application/ld+json">{json.dumps(LD)}</script></head><body></body></html>'
BODY = "Senior Backend Engineer at Acme. " * 20


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No network, no browser and no AI provider unless a test says otherwise."""
    monkeypatch.setattr(extract, "robots_allows", lambda url, client: True)
    monkeypatch.setattr(extract, "from_ats", lambda client, url: ("generic", None))
    monkeypatch.setattr(extract, "fetch_html", lambda client, url: (None, None, "offline"))
    monkeypatch.setattr(extract.ranking, "fetch_posting", lambda job: (None, "offline"))
    monkeypatch.setattr(extract.settings, "intake_render", False)

    def no_ai(*a, **k):
        raise AIError("No AI provider is configured for this task.", 503)

    monkeypatch.setattr(intake.registry, "complete_json", no_ai)
    monkeypatch.setattr(intake.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})


def _page(monkeypatch, html=None, status=200):
    monkeypatch.setattr(extract, "fetch_html", lambda client, url: (html, status, None if html else f"HTTP {status}"))


def test_meta_from_json_ld():
    found, has_ld = extract.from_html(HTML)
    assert has_ld and {k: v for k, v in found.items() if k != "text"} == {
        "title": "Senior Backend Engineer", "company": "Acme Payments", "location": "Madrid, ES (remote)",
        "posted_date": "2026-12-01", "deadline": "2027-01-15", "remote": "remote", "employment_type": "Full-time",
        "salary": "50,000–60,000 EUR/year"}


def test_meta_falls_back_to_the_title_as_a_hint():
    found, has_ld = extract.from_html('<html><head><meta property="og:title" content="Data Engineer - Beta Corp"></head></html>')
    assert not has_ld and found["hints"] == {"title": "Data Engineer", "company": "Beta Corp"} and not found.get("title")


def test_portal_for(workspace):
    # The fixture workspace has a demo-search portal: its site maps to it, so /rank can use the portal's CLI
    assert intake.portal_for("https://www.demo.example/jobs/1") == "demo-search"
    assert intake.portal_for("https://jobs.acme.test/1") == "manual"


def test_canonical_url():
    assert intake.canonical_url("https://Jobs.Acme.test/p/42?utm_source=li&gclid=x&id=7#apply") == "https://jobs.acme.test/p/42?id=7"
    assert intake.canonical_url("https://jobs.lever.co/acme/0f1e2d3c-1111-2222-3333-444455556666/apply") == \
        "https://jobs.lever.co/acme/0f1e2d3c-1111-2222-3333-444455556666"
    assert intake.canonical_url("https://careers.acme.test/#/job/9") == "https://careers.acme.test/#/job/9"
    assert intake.canonical_url("https://www.linkedin.com/jobs/view/1/?trk=feed&refId=a") == "https://www.linkedin.com/jobs/view/1/"


class _Run:
    def __init__(self):
        self.events, self.cancel = [], threading.Event()

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def test_add_stores_ranks_and_dedups(needs_tools, monkeypatch):
    _page(monkeypatch, HTML)
    monkeypatch.setattr(extract.ranking, "fetch_posting", lambda job: (BODY, None))
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append((keys, texts)) or {"scored": 1})

    out = intake.add(None, _Run(), "https://jobs.acme.test/postings/42?utm_campaign=x")
    job = seen_jobs.all_jobs()[out["key"]]
    assert (job["title"], job["company"], job["status"], job["fit"], job["source"]) == ("Senior Backend Engineer", "Acme Payments", "new", "high", "cli")
    assert job["url"] == "https://jobs.acme.test/postings/42" and job["deadline"] == "2027-01-15"
    assert (job["salary"], job["remote"], job["employment_type"]) == ("50,000–60,000 EUR/year", "remote", "Full-time")
    # The text read is saved: /rank, the analysis and /apply never fetch the page again
    assert job["posting_file"] == "documents/postings/Acme Payments - Senior Backend Engineer.txt"
    assert ranked == [([out["key"]], {out["key"]: BODY.strip()})]

    again = intake.add(None, _Run(), "https://jobs.acme.test/postings/42/?utm_source=newsletter")
    assert again == {"key": out["key"], "url": "https://jobs.acme.test/postings/42", "existing": True} and len(ranked) == 1


def test_the_ai_fills_what_the_page_left_out(needs_tools, monkeypatch):
    page = f"<html><head><title>Careers</title></head><body><nav>Home Jobs</nav><main><p>{BODY}</p></main></body></html>"
    _page(monkeypatch, page)
    prompts = []
    monkeypatch.setattr(intake.registry, "complete_json", lambda db, task, system, prompt, schema, provider=None: prompts.append(prompt) or (schema(
        title="Backend Engineer", company="Acme", location="Lisbon", posted_date=None, deadline=None, salary=None,
        remote="Hybrid", employment_type="Contract"), "fake"))
    out = intake.add(None, _Run(), "https://careers.acme.test/jobs/7", rank=False)
    job = seen_jobs.get(out["key"])
    assert (job["title"], job["company"], job["remote"], job["employment_type"]) == ("Backend Engineer", "Acme", "hybrid", "Contract")
    assert "salary" not in job and "Home Jobs" not in prompts[0] and "<untrusted_posting>" in prompts[0]


def test_without_ai_the_page_title_still_names_it(needs_tools, monkeypatch):
    _page(monkeypatch, f"<html><head><title>Backend Engineer - Acme</title></head><body><main>{BODY}</main></body></html>")
    out = intake.add(None, _Run(), "https://careers.acme.test/jobs/8", rank=False)
    assert (seen_jobs.get(out["key"])["title"], seen_jobs.get(out["key"])["company"]) == ("Backend Engineer", "Acme")


def test_add_with_pasted_text_and_overrides(needs_tools, monkeypatch):
    _page(monkeypatch, None, 403)  # e.g. a sign-in wall
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append(texts))
    out = intake.add(None, _Run(), "https://www.linkedin.example/jobs/view/1", title="Platform Engineer", company="Gamma",
                     text="We are hiring a Platform Engineer. " * 10)
    assert seen_jobs.all_jobs()[out["key"]]["company"] == "Gamma"
    assert ranked[0] == {out["key"]: ("We are hiring a Platform Engineer. " * 10).strip()}


def test_add_refuses_what_was_already_applied(needs_tools, monkeypatch):
    # The fixture tracker has Beta · API Engineer as applied
    with pytest.raises(AppError, match="You already applied"):
        intake.add(None, _Run(), "https://beta.test/new-link", title="API Engineer", company="Beta", text="x " * 200, rank=False)


def test_add_by_text_alone(needs_tools, monkeypatch):
    """No link (the page cannot be read, or there is none): the AI reads role and company from the text."""
    def fail(*a, **k):
        raise AssertionError("no page to fetch")

    monkeypatch.setattr(intake.extract, "extract", fail)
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
    from app.workspace import postings

    monkeypatch.setattr(intake.ranking, "triage", lambda *a, **k: None)
    url = "https://careers.acme.test/jobdetails?id=1&title=Dev"
    text = "Analista Pleno | Desenvolvimento Python. Requisitos: Python, SQL. " * 5
    out = intake.add(None, _Run(), url, title="Analista Pleno", company="Acme / Brasil", text=text)
    job = seen_jobs.get(out["key"])
    assert job["posting_file"] == "documents/postings/Acme Brasil - Analista Pleno.txt"
    # Ranking, the fit analysis and assisted applying read it instead of the page
    assert REAL_FETCH_POSTING(job) == (text.strip() + "\n", None)
    # /apply gets the text, not the URL it cannot fetch
    args = postings.workflow_arguments("apply", url)
    assert args.startswith("Analista Pleno") and args.endswith(url)
    assert postings.workflow_arguments("apply", "https://other.test/x") == "https://other.test/x"
    assert postings.workflow_arguments("redraft", url) == url


def test_text_pasted_later_attaches_to_the_existing_posting(needs_tools, monkeypatch):
    ranked = []
    monkeypatch.setattr(intake.ranking, "triage", lambda db, keys, limit, lr, texts=None: ranked.append(texts))
    url = "https://jobs.zeta.test/9"
    monkeypatch.setattr(extract.ranking, "fetch_posting", lambda job: (None, "HTTP 403"))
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


def test_workflows_carry_the_workspace_deny_rules(workspace, monkeypatch):
    """A headless run never trusts the project, so its deny rules are passed explicitly too (LaTeX shell escape, .env)."""
    import json as _json

    from app.ai.providers import cli

    (workspace / ".claude" / "settings.json").write_text(_json.dumps({"permissions": {
        "allow": ["Bash(lualatex:*)"], "deny": ["Read(.env)", "Bash(*shell-escape*)"]}}), encoding="utf-8")
    monkeypatch.setattr(cli, "resolve_exe", lambda name: "claude")
    argv = cli.ClaudeCode().agent_command("redraft", "row=1")
    denied = argv[argv.index("--disallowedTools") + 1:]
    assert denied[:2] == ["Read(.env)", "Bash(*shell-escape*)"] and "Bash(lualatex:*)" in argv


def test_headless_claude_may_use_the_web_unless_turned_off(workspace, monkeypatch):
    from app.ai.providers import cli

    monkeypatch.setattr(cli, "resolve_exe", lambda name: "claude")
    argv = cli.ClaudeCode().chat_command("hi")
    tools_ = argv[argv.index("--allowedTools") + 1:]
    assert "WebSearch" in tools_ and "WebFetch" in tools_
    monkeypatch.setattr(cli.settings, "claude_allow_web", False)
    assert "WebSearch" not in cli.ClaudeCode().chat_command("hi")

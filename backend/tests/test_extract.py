"""Reading a posting from its link: the ATS APIs, the page's JobPosting and main text, and when to render."""

import json
from datetime import date, timedelta

import httpx
import pytest

from app.features.jobs import extract

BODY = "We build payment rails. You will own the ledger service. Requirements: Python, Postgres. " * 4


def client_for(routes: dict[str, object]) -> httpx.Client:
    """An httpx client answering each URL prefix with its JSON (404 otherwise), recording the calls."""
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for prefix, body in routes.items():
            if url.startswith(prefix):
                return httpx.Response(200, json=body)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


# --- ATS APIs ---


def test_greenhouse_reads_the_posting_api():
    client = client_for({"https://boards-api.greenhouse.io/v1/boards/acme/jobs/123": {
        "title": "Backend Engineer", "company_name": "Acme", "location": {"name": "Remote, Spain"},
        "first_published": "2026-12-01T09:00:00-05:00", "application_deadline": None,
        "content": "&lt;p&gt;About us&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;Go&lt;/li&gt;&lt;/ul&gt;"}})
    ats, found = extract.from_ats(client, "https://job-boards.greenhouse.io/acme/jobs/123?gh_src=x")
    assert ats == "greenhouse"
    assert (found["title"], found["company"], found["location"], found["posted_date"], found["remote"]) == (
        "Backend Engineer", "Acme", "Remote, Spain", "2026-12-01", "remote")
    assert found["text"] == "About us\n\n- Python\n- Go"


def test_greenhouse_embedded_board():
    client = client_for({"https://boards-api.greenhouse.io/v1/boards/acme/jobs/9": {"title": "Dev", "company_name": "Acme"}})
    assert extract.from_ats(client, "https://boards.greenhouse.io/embed/job_app?for=acme&token=9")[1]["title"] == "Dev"


def test_lever_reads_salary_mode_and_lists():
    job_id = "0f1e2d3c-1111-2222-3333-444455556666"
    client = client_for({f"https://api.lever.co/v0/postings/acme/{job_id}": {
        "text": "Data Engineer", "categories": {"location": "Berlin", "commitment": "Full-time"}, "createdAt": 1765000000000,
        "workplaceType": "hybrid", "salaryRange": {"min": 70000, "max": 90000, "currency": "EUR", "interval": "per-year-salary"},
        "descriptionPlain": "Intro.", "lists": [{"text": "Requirements", "content": "<li>SQL</li>"}], "additionalPlain": "Benefits."}})
    _, found = extract.from_ats(client, f"https://jobs.lever.co/acme/{job_id}/apply")
    assert (found["title"], found["remote"], found["employment_type"], found["salary"]) == (
        "Data Engineer", "hybrid", "Full-time", "70,000–90,000 EUR")
    assert found["text"] == "Intro.\n\nRequirements\n- SQL\n\nBenefits." and found["hints"] == {"company": "Acme"}


def test_ashby_finds_the_posting_on_the_board():
    job_id = "a6f959cb-1076-40d5-bfd1-7293cc77826b"
    client = client_for({"https://api.ashbyhq.com/posting-api/job-board/ramp": {"jobs": [
        {"id": "other"}, {"id": job_id, "title": "Growth Lead", "location": "London", "workplaceType": "OnSite",
                          "employmentType": "FullTime", "publishedAt": "2026-12-19T06:47:34.720+00:00",
                          "compensation": {"compensationTierSummary": "£92K – £126K"}, "descriptionPlain": "Text."}]}})
    _, found = extract.from_ats(client, f"https://jobs.ashbyhq.com/ramp/{job_id}")
    assert (found["title"], found["remote"], found["employment_type"], found["salary"], found["posted_date"]) == (
        "Growth Lead", "onsite", "Full-time", "£92K – £126K", "2026-12-19")


def test_workday_reads_the_cxs_api():
    client = client_for({"https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/External/job/US-CA/Engineer_JR1": {
        "jobPostingInfo": {"title": "Engineer", "location": "US, CA", "postedOn": "Posted 3 Days Ago",
                           "timeType": "Full time", "jobDescription": "<p>Build networks.</p>"}}})
    _, found = extract.from_ats(client, "https://nvidia.wd5.myworkdayjobs.com/en-US/External/job/US-CA/Engineer_JR1")
    assert (found["title"], found["employment_type"], found["text"]) == ("Engineer", "Full-time", "Build networks.")
    assert found["posted_date"] == (date.today() - timedelta(days=3)).isoformat() and found["hints"] == {"company": "Nvidia"}


def test_smartrecruiters_and_workable():
    client = client_for({
        "https://api.smartrecruiters.com/v1/companies/acme/postings/77": {
            "name": "QA", "company": {"name": "Acme Inc"}, "location": {"fullLocation": "Porto, Portugal", "remote": True},
            "typeOfEmployment": {"label": "Full-time"}, "jobAd": {"sections": {"jobDescription": {"title": "Job", "text": "<p>Test.</p>"}}}},
        "https://apply.workable.com/api/v1/accounts/acme/jobs/AB12": {
            "title": "SRE", "location": {"city": "Paris", "country": "France"}, "workplace": "hybrid", "type": "full",
            "description": "<p>Run it.</p>", "requirements": "<p>Linux.</p>"},
        "https://apply.workable.com/api/v1/widget/accounts/acme": {"name": "Acme SAS"},
    })
    _, sr = extract.from_ats(client, "https://jobs.smartrecruiters.com/acme/77-qa")
    assert (sr["company"], sr["remote"], sr["text"]) == ("Acme Inc", "remote", "Job\nTest.")
    _, wk = extract.from_ats(client, "https://apply.workable.com/acme/j/AB12/")
    assert (wk["company"], wk["location"], wk["remote"], wk["employment_type"], wk["text"]) == (
        "Acme SAS", "Paris, France", "hybrid", "Full-time", "Run it.\n\nLinux.")


def test_an_ats_api_failure_falls_through():
    assert extract.from_ats(client_for({}), "https://job-boards.greenhouse.io/acme/jobs/1") == ("greenhouse", None)
    assert extract.from_ats(client_for({}), "https://careers.acme.test/jobs/1") == ("generic", None)


# --- the page ---


def test_json_ld_salary_and_types():
    def ld(**posting):
        return f'<script type="application/ld+json">{json.dumps({"@type": "JobPosting", "title": "Dev", **posting})}</script>'

    found, _ = extract.from_html(ld(baseSalary={"currency": "USD", "value": {"value": 45, "unitText": "HOUR"}},
                                    employmentType=["FULL_TIME", "CONTRACTOR"], description="<p>One</p><p>Two</p>"))
    assert (found["salary"], found["employment_type"], found["text"]) == ("45 USD/hour", "Full-time, Contract", "One\nTwo")


def test_main_text_skips_navigation_and_footers():
    page = (f"<html><body><header>Logo Menu</header><nav>Jobs About</nav><main><h1>Dev</h1><p>{BODY}</p></main>"
            "<footer>Cookies Privacy</footer><script>var x=1</script></body></html>")
    found, has_ld = extract.from_html(page)
    assert not has_ld and found["text"].startswith("Dev\n") and "Menu" not in found["text"] and "Privacy" not in found["text"]


def test_company_codes_are_dropped():
    out = extract.Extracted()
    out.fill({"company": "2100 NVIDIA USA"}, "jsonld")
    assert out.company == "NVIDIA USA"


# --- the cascade ---


@pytest.fixture
def cascade(monkeypatch):
    """No network: the test sets the page; the render and fetch_page.py record that they ran."""
    calls = []
    monkeypatch.setattr(extract, "robots_allows", lambda url, client: True)
    monkeypatch.setattr(extract, "from_ats", lambda client, url: ("generic", None))
    monkeypatch.setattr(extract.ranking, "fetch_posting", lambda job: calls.append("fetch_page") or (None, "HTTP 403"))
    monkeypatch.setattr(extract.settings, "intake_render", True)

    from app.features.jobs import render

    def page(markup, status=200, rendered=None):
        monkeypatch.setattr(extract, "fetch_html", lambda client, url: (markup, status, None if markup else f"HTTP {status}"))
        monkeypatch.setattr(render, "render_html", lambda url: calls.append("render") or (rendered, None if rendered else "boom"))
        return calls

    return page


LD_PAGE = ('<script type="application/ld+json">' + json.dumps(
    {"@type": "JobPosting", "title": "Dev", "hiringOrganization": {"name": "Acme"}, "description": BODY}) + "</script>")


def test_a_javascript_shell_is_rendered(cascade):
    calls = cascade('<html><head><title>Careers</title></head><body><div id="root"></div></body></html>', rendered=LD_PAGE)
    out = extract.extract("https://careers.acme.test/job/1")
    assert calls == ["render"] and (out.title, out.company, out.via) == ("Dev", "Acme", ["render"])
    assert out.hints["title"] == "Careers"


def test_a_page_with_its_posting_is_not_rendered(cascade):
    calls = cascade(LD_PAGE)
    out = extract.extract("https://careers.acme.test/job/1")
    assert calls == [] and out.complete() and out.via == ["jsonld"]


def test_a_bot_check_is_rendered(cascade):
    calls = cascade(None, status=403, rendered=LD_PAGE)
    assert extract.extract("https://careers.acme.test/job/1").via == ["render"] and calls == ["render"]


def test_robots_txt_stops_every_fallback(cascade, monkeypatch):
    calls = cascade(None, rendered=LD_PAGE)
    monkeypatch.setattr(extract, "robots_allows", lambda url, client: False)
    out = extract.extract("https://careers.acme.test/job/1")
    assert calls == [] and "robots.txt" in out.error


def test_pasted_text_skips_the_slow_fallbacks(cascade):
    calls = cascade('<html><head><title>Dev - Acme</title></head><body></body></html>', rendered=LD_PAGE)
    out = extract.extract("https://careers.acme.test/job/1", want_text=False)
    # The title guess is a hint only, so the render still tries for real data; fetch_page.py never runs for the text
    assert calls == ["render"] and out.title == "Dev"


def test_fetch_page_is_the_last_resort(cascade, monkeypatch):
    monkeypatch.setattr(extract.settings, "intake_render", False)
    calls = cascade(None, status=404)
    out = extract.extract("https://careers.acme.test/job/1")
    assert calls == ["fetch_page"] and out.error == "HTTP 403"

import json

import httpx
import pytest

from app.core.errors import AppError
from app.features.sources import engine

RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Acme: Senior .NET Developer</title><link>https://wwr.test/1</link><region>Anywhere</region>
<pubDate>Tue, 08 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Beta: Sales Manager</title><link>https://wwr.test/2</link><pubDate>Tue, 08 Dec 2026 10:00:00 +0000</pubDate></item>
</channel></rss>"""

HTML = """<html><body>
<div class="job"><h2><a href="/jobs/1">Backend Developer</a></h2><span class="co">Gamma</span></div>
<div class="job"><h2><a href="/jobs/2">Designer</a></h2><span class="co">Delta</span></div>
</body></html>"""


def _client(routes: dict[str, tuple[int, str]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for prefix, (status, body) in routes.items():
            if url.startswith(prefix):
                return httpx.Response(status, text=body)
        return httpx.Response(404, text="")

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_to_date_formats():
    assert engine.to_date(1796936437) == "2026-12-10"
    assert engine.to_date("1786469891368") == "2026-08-11"  # milliseconds
    assert engine.to_date("2026-12-01T04:32:27-05:00") == "2026-12-01"
    assert engine.to_date("Tue, 08 Dec 2026 10:00:00 +0000") == "2026-12-08"
    assert engine.to_date("soon") is None


def test_json_source_with_query_template():
    body = json.dumps({"jobs": [
        {"title": ".NET Dev", "company_name": "Acme", "url": "https://r.test/1", "publication_date": "2026-12-08T10:00:00",
         "candidate_required_location": ["Brazil", "LATAM"]},
        {"title": "No URL", "company_name": "X"},
    ]})
    config = {"url": "https://r.test/api?search={query}", "items": "jobs",
              "fields": {"title": "title", "company": "company_name", "url": "url",
                         "location": "candidate_required_location", "posted_date": "publication_date"}}
    with _client({"https://r.test/api?search=.NET": (200, body)}) as client:
        jobs, errors = engine.run("remotive", "json", config, [".NET"], client=client)
    assert errors == []
    assert jobs == [{
        "title": ".NET Dev", "company": "Acme", "url": "https://r.test/1", "location": "Brazil, LATAM",
        "posted_date": "2026-12-08", "deadline": None, "portal": "remotive", "description": None, "remote": None,
    }]


def test_rss_title_regex_and_client_side_filter():
    config = {"url": "https://wwr.test/feed.rss", "fields": {"title": "title", "url": "link", "location": "region",
              "posted_date": "pubDate"}, "title_regex": r"^(?P<company>[^:]+):\s*(?P<title>.+)$"}
    with _client({"https://wwr.test/feed.rss": (200, RSS)}) as client:
        jobs, _ = engine.run("wwr", "rss", config, [".NET developer"], client=client)
    assert [(j["company"], j["title"], j["posted_date"]) for j in jobs] == [("Acme", "Senior .NET Developer", "2026-12-08")]


def test_html_source_respects_robots_and_resolves_links():
    config = {"url": "https://site.test/jobs", "items": "div.job",
              "fields": {"title": "h2 a", "url": "h2 a@href", "company": ".co"}}
    routes = {"https://site.test/robots.txt": (200, "User-agent: *\nAllow: /"), "https://site.test/jobs": (200, HTML)}
    with _client(routes) as client:
        engine._robots_cache.clear()
        jobs, _ = engine.run("site", "html", config, ["backend"], client=client)
    assert [(j["title"], j["company"], j["url"]) for j in jobs] == [("Backend Developer", "Gamma", "https://site.test/jobs/1")]

    routes["https://site.test/robots.txt"] = (200, "User-agent: *\nDisallow: /jobs")
    with _client(routes) as client:
        engine._robots_cache.clear()
        jobs, errors = engine.run("site", "html", config, ["backend"], client=client)
    assert jobs == [] and "robots.txt" in errors[0]


def test_company_board_expands_per_company_and_reports_errors():
    gh = json.dumps({"jobs": [{"title": "Backend Engineer", "absolute_url": "https://gh.test/1", "location": {"name": "Remote"},
                               "first_published": "2026-12-01T00:00:00Z"}]})
    config = {"companies": [{"slug": "acme", "name": "Acme"}, {"slug": "gone"}]}
    with _client({"https://boards-api.greenhouse.io/v1/boards/acme/jobs": (200, gh)}) as client:
        jobs, errors = engine.run("gh-companies", "greenhouse", config, ["engineer"], client=client)
    assert [(j["company"], j["location"]) for j in jobs] == [("Acme", "Remote")]
    assert len(errors) == 1 and "404" in errors[0]


def test_remote_only_drops_explicit_onsite():
    body = json.dumps({"data": [
        {"title": "Dev A", "company_name": "A", "url": "https://a.test/1", "remote": True},
        {"title": "Dev B", "company_name": "B", "url": "https://a.test/2", "remote": False},
    ]})
    config = {"url": "https://a.test/api", "items": "data",
              "fields": {"title": "title", "company": "company_name", "url": "url", "remote": "remote"}}
    with _client({"https://a.test/api": (200, body)}) as client:
        jobs, _ = engine.run("a", "json", config, ["dev"], remote_only=True, client=client)
    assert [j["company"] for j in jobs] == ["A"]


def test_config_validation():
    with pytest.raises(AppError):
        engine.expand("greenhouse", {"companies": []})
    with pytest.raises(AppError):
        engine.expand("json", {})


def test_detect_board():
    assert engine.detect_board("https://boards.greenhouse.io/acme/jobs/1") == {"kind": "greenhouse", "slug": "acme"}
    assert engine.detect_board("job-boards.greenhouse.io/embed/job_board?for=beta") == {"kind": "greenhouse", "slug": "beta"}
    assert engine.detect_board("https://jobs.ashbyhq.com/ramp") == {"kind": "ashby", "slug": "ramp"}
    assert engine.detect_board("https://example.com/careers") is None

"""Browser agent and autopilot: routing per site, the briefs, the agent's command line and report, the policy the
candidate's settings allow, when the code hands over, and how the pipeline chains the engines. No browser, no AI."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from app.core.database import Base
from app.features.applications import forms
from app.features.applications import service as applying
from app.features.applications.models import ApplySession
from app.features.browser_agent import agent, autopilot, briefs
from app.features.browser_agent import config as automation


@pytest.fixture
def db(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield session


def test_mode_for_routes_sites():
    rules = automation.AutomationSettings().rules
    assert automation.mode_for("https://www.linkedin.com/jobs/view/123", rules)[0] == "chrome"
    assert automation.mode_for("https://acme.wd5.myworkdayjobs.com/x/job/y", rules)[0] == "agent"
    assert automation.mode_for("https://boards.greenhouse.io/acme/jobs/1", rules) == ("playwright", "")


def test_command_lines(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "resolve_exe", lambda name: "claude")
    argv = agent.command("agent", "haiku", 0.5, "http://127.0.0.1:1970", tmp_path)
    assert argv[:2] == ["claude", "-p"] and "--strict-mcp-config" in argv and argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--allowedTools") + 1] == "mcp__browser" and argv[argv.index("--max-budget-usd") + 1] == "0.50"
    config = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text(encoding="utf-8"))
    args = config["mcpServers"]["browser"]["args"]
    assert "--cdp-endpoint" in args and args[args.index("--image-responses") + 1] == "omit"
    chrome = agent.command("chrome", "", 1, None, tmp_path)
    assert "--chrome" in chrome and chrome[chrome.index("--allowedTools") + 1] == "mcp__claude-in-chrome" and "--model" not in chrome


def test_parse_report():
    r = agent.parse_report('Done.\n```json\n{"status": "ready", "summary": "filled", "pending": ["Salary"]}\n```')
    assert r.status == "ready" and r.pending == ["Salary"]
    assert agent.parse_report("no json here").status == "failed"


def test_application_brief(workspace):
    fields = [
        {"label": "Email", "kind": "email", "value": "a@b.c", "filled": True, "source": "contact"},
        {"label": "Resume", "kind": "file", "value": "C:/cv.pdf", "filled": True, "source": "document"},
        {"label": "Gender", "kind": "select", "value": "", "required": True, "source": "sensitive", "note": "personal"},
    ]
    kit = [{"label": "Salary expectations", "value": "Per the profile: 6k EUR"}]
    b = briefs.application("Acme", "Dev", "https://x.test/apply", fields, kit, "C:/cv.pdf", None, "agent", False, False, "stuck")
    assert "Select that tab" in b and "STOP before the final submit" in b and "Do not tick privacy" in b
    assert "- Email: a@b.c (already filled)" in b and "upload C:/cv.pdf (already attached)" in b and "- Gender: (no value" in b
    assert "6k EUR" in b
    chrome = briefs.application("Acme", "Dev", "https://linkedin.com/jobs/view/1", [], [], None, None, "chrome", True, True, "x")
    assert "status external" in chrome and "submit the application" in chrome and "CV: (none" in chrome


def test_policy_only_touches_required_fields():
    cfg = automation.AutomationSettings(accept_required_consent=True)
    fields = [
        forms.Field(id="a", frame=0, kind="checkbox", label="I accept the privacy policy", required=True, source="consent"),
        forms.Field(id="b", frame=0, kind="checkbox", label="Send me news", required=False, source="consent"),
        forms.Field(id="c", frame=0, kind="select", label="Gender", required=True, source="sensitive",
                    options=["Male", "Female", "Prefer not to say"]),
        forms.Field(id="d", frame=0, kind="select", label="Ethnicity", required=True, source="sensitive", options=["A", "B"]),
    ]
    applying.apply_policy(fields, cfg)
    assert (fields[0].value, fields[0].source) == ("true", "policy")
    assert fields[1].source == "consent" and fields[3].source == "sensitive"
    assert fields[2].value == "Prefer not to say"
    applying.apply_policy(f := [forms.Field(id="a", frame=0, kind="checkbox", label="terms", required=True, source="consent")],
                          automation.AutomationSettings())
    assert f[0].source == "consent"


def test_stuck_reason():
    s = ApplySession(fields=[], captcha=False)
    assert "did not find" in applying.stuck_reason(s)
    s.fields = [{"label": "Email", "kind": "email", "required": True, "filled": True},
                {"label": "Resume", "kind": "file", "required": True, "value": "cv.pdf"}]
    assert applying.stuck_reason(s) is None
    s.fields.append({"label": "Years with Go", "kind": "number", "required": True, "filled": False, "current": ""})
    assert "1 required fields unresolved" in applying.stuck_reason(s)
    s.fields[2] = {"label": "Start", "kind": "date", "note": "Could not fill in: x"}
    assert "could not fill in" in applying.stuck_reason(s)


class _Run:
    def __init__(self):
        import threading

        self.events, self.cancel, self.process = [], threading.Event(), None

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def _session(db, url):
    s = ApplySession(company="Acme", role="Dev", url=url, form_url=url, ats=forms.detect_ats(url), status="opening", fields=[])
    db.add(s)
    db.commit()
    return s


def test_pipeline_linkedin_external_then_playwright(db, monkeypatch):
    s = _session(db, "https://www.linkedin.com/jobs/view/1")
    calls = []

    def fake_agent(db, s, lr, cfg, backend, reason):
        calls.append(backend)
        return agent.AgentReport(status="external", summary="goes to greenhouse", external_url="https://boards.greenhouse.io/acme/jobs/9")

    def fake_scan(db, s, lr, keep=None, cfg=None, human_wait=0):
        calls.append("playwright")
        s.fields = [{"label": "Email", "kind": "email", "required": True, "filled": True}]
        s.status = "review"
        db.commit()

    monkeypatch.setattr(applying, "agent_pass", fake_agent)
    monkeypatch.setattr(applying, "_scan_and_fill", fake_scan)
    status = applying.run_pipeline(db, s, _Run(), automation.AutomationSettings(), human_wait=0)
    assert calls == ["chrome", "playwright"] and status == "review"
    assert s.ats == "greenhouse" and s.mode == "playwright"


def test_pipeline_escalates_only_when_stuck(db, monkeypatch):
    calls = []
    monkeypatch.setattr(applying, "agent_pass", lambda db, s, lr, cfg, backend, reason: calls.append((backend, reason)))

    def scan_with(fields):
        def fake(db, s, lr, keep=None, cfg=None, human_wait=0):
            s.fields, s.status = fields, "review"
        return fake

    monkeypatch.setattr(applying, "_scan_and_fill", scan_with([{"label": "Q", "kind": "text", "required": True, "filled": False}]))
    applying.run_pipeline(db, _session(db, "https://boards.greenhouse.io/a/jobs/1"), _Run(), automation.AutomationSettings())
    assert calls and calls[0][0] == "agent" and "required fields" in calls[0][1]

    calls.clear()
    monkeypatch.setattr(applying, "_scan_and_fill", scan_with([{"label": "Q", "kind": "text", "required": True, "filled": True}]))
    assert applying.run_pipeline(db, _session(db, "https://boards.greenhouse.io/a/jobs/2"), _Run(), automation.AutomationSettings()) == "review"
    assert calls == []  # filled by the code, auto_submit off: no agent tokens spent


def test_autopilot_candidates(db, workspace, monkeypatch):
    jobs = [
        {"key": "a", "title": "Backend Engineer", "company": "Acme", "url": "u1", "rank_score": 90, "status": "ranked"},
        {"key": "b", "title": "API Engineer", "company": "Beta", "url": "u2", "rank_score": 88, "status": "ranked"},  # applied in tracker
        {"key": "c", "title": "Dev", "company": "Gamma", "url": "u3", "rank_score": 60, "status": "ranked"},  # below min
        {"key": "d", "title": "Dev", "company": "Delta", "url": "u4", "rank_score": 80, "status": "ranked", "location_verdict": "FAIL"},
        {"key": "e", "title": "Dev", "company": "Epsilon", "url": "u5", "rank_score": 75, "status": "ranked"},  # attempted this week
        {"key": "f", "title": "Dev", "company": "Zeta", "url": "u6", "rank_score": 95, "status": "ranked"},
    ]
    monkeypatch.setattr(autopilot.seen_jobs, "query", lambda status: jobs)
    db.add(ApplySession(job_key="e", company="Epsilon", role="Dev", url="u5", form_url="u5", ats="generic", status="review",
                        fields=[], created_at=datetime.now()))
    db.commit()
    keys = [j["key"] for j in autopilot.candidates(db, automation.AutomationSettings(min_score=70))]
    assert keys == ["f", "a"]

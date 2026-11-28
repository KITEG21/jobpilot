"""The canonical profile: rendering to the engine's files, applying with backups, and drift from agents."""

import pytest

from app.features.applications import forms
from app.features.candidate import render, service
from app.features.candidate.schemas import Competency, Experience, Identity, Language, Profile, Project, Section

PROFILE = Profile(
    identity=Identity(full_name="Ana Pérez Gómez", first_name="Ana", last_name="Pérez Gómez", headline="Backend Engineer",
                      location="Joinville, Brazil", location_note="remote anywhere", email="ana@test.dev", phone="+55 11 99999-0000",
                      linkedin="https://linkedin.com/in/ana", github="https://github.com/ana", website="https://ana.dev"),
    summary="5+ years in C#/.NET & Azure; cut costs 30%.",
    competencies=[Competency(category="Backend", items="C#, ASP.NET Core")],
    experience=[Experience(title="Senior Dev", company="Acme & Co", start="Oct 2026", bullets=["Led #2 team to 100% uptime"])],
    projects=[Project(name="BookingSys", stack=".NET 9", description="Microservices")],
    languages=[Language(language="Spanish", level="Native")],
    sections=[Section(title="Deal-breakers", body="- Not remote (confirmed 2026-11-26)", in_claude_md=True),
              Section(title="Application form facts", body="- Notice period: immediate", in_claude_md=False)],
)

CLAUDE = "# Assistant\n\n## Role\nhelp\n\n## Candidate Profile\n- **Name:** Old\n\n## Repo Structure\n- `cv/`\n"


def test_claude_section_is_swapped_and_the_rest_kept():
    out = render.replace_claude_section(CLAUDE, render.claude_section(PROFILE))
    assert out.startswith("# Assistant\n\n## Role\nhelp\n\n## Candidate Profile")
    assert out.endswith("## Repo Structure\n- `cv/`\n")
    assert "**Name:** Old" not in out
    assert "### Deal-breakers" in out and "Application form facts" not in out  # only in_claude_md sections


def test_assisted_applying_still_reads_the_contact_data(workspace):
    (workspace / "CLAUDE.md").write_text(render.replace_claude_section(CLAUDE, render.claude_section(PROFILE)), encoding="utf-8")
    c = forms.candidate()
    assert c.full_name == "Ana Pérez Gómez" and c.email == "ana@test.dev" and c.phone == "+55 11 99999-0000"
    assert c.location == "Joinville, Brazil"
    assert c.linkedin == "https://linkedin.com/in/ana" and c.github == "https://github.com/ana" and c.website == "https://ana.dev"


def test_profile_md_keeps_the_engine_headings():
    md = render.profile_md(PROFILE, "---\nframework_version: 1.1.1\n---")
    assert md.startswith("---\nframework_version: 1.1.1\n---")
    for heading in ("## Identity", "## Professional Experience", "## Independent Projects", "## Technical Skills", "## Application form facts"):
        assert heading in md
    assert "(confirmed 2026-11-26)" in md


def test_cv_escapes_latex_and_keeps_the_preamble():
    old = "\\documentclass{moderncv}\n% my tweak\n\\usepackage{needspace}\n% personal data\n\\name{Old}{Name}\n"
    out = render.cv_tex(PROFILE, render.preamble_of(old))
    assert "% my tweak" in out and "\\name{Old}" not in out
    assert "Acme \\& Co" in out and "C\\#/.NET \\& Azure" in out and "30\\%" in out and "\\#2" in out
    assert out.count("\\begin{itemize}") == out.count("\\end{itemize}")


@pytest.fixture
def engine_files(workspace):
    skills = workspace / ".claude" / "skills" / "job-application-assistant"
    (skills / "01-candidate-profile.md").write_text("---\nframework_version: 1.1.1\n---\n# Candidate Profile\nold\n", encoding="utf-8")
    (workspace / "CLAUDE.md").write_text(CLAUDE, encoding="utf-8")
    (workspace / "cv").mkdir()
    (workspace / "cv" / "main_example.tex").write_text("\\documentclass{moderncv}\n% personal data\n\\name{Old}{}\n", encoding="utf-8")
    return workspace


class _Run:
    def __init__(self):
        self.events = []

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def test_apply_backs_up_writes_and_then_detects_agent_drift(engine_files, monkeypatch):
    monkeypatch.setattr(service, "compile_cv", lambda lr: None)
    service.save(PROFILE)
    assert service.status()["dirty"]

    result = service.apply(_Run())
    backup = engine_files / "profile" / ".versions" / result["backup"]
    assert (backup / "01-candidate-profile.md").read_text(encoding="utf-8").endswith("old\n")
    md = (engine_files / service.PROFILE_MD).read_text(encoding="utf-8")
    assert md.startswith("---\nframework_version: 1.1.1\n---") and "Acme & Co" in md
    assert "## Repo Structure" in (engine_files / "CLAUDE.md").read_text(encoding="utf-8")
    st = service.status()
    assert st["drift"] == [] and not st["dirty"]

    # An agent (e.g. /apply) records a new fact in the engine profile
    with (engine_files / service.PROFILE_MD).open("a", encoding="utf-8") as fh:
        fh.write("- **Notice period:** 30 days (confirmed 2026-12-11)\n")
    assert service.status()["drift"] == ["profile_md"]


def test_apply_needs_a_profile(engine_files):
    with pytest.raises(Exception):
        service.apply(_Run())

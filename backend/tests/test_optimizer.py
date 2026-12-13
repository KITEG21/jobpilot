"""The optimizer's deterministic side: LinkedIn parsing and scoring, ATS checks, GitHub scorecard, truth checks,
the job-match formula and applying a tailoring plan. No AI and no network."""

from datetime import UTC, datetime

from app.features.candidate.schemas import Competency, Experience, Profile, Project
from app.features.optimizer import rules, service
from app.features.optimizer.schemas import ExperienceEdit, TailorPlan

EXPORT = """Contact
ana@test.dev
www.linkedin.com/in/ana-perez-1a2b3c4d (LinkedIn)
Top Skills
C#
Azure
Leadership
Languages
Spanish (Native or Bilingual)
Ana Pérez
Software Engineer at Acme
Joinville, Brazil
Summary
Ana is a passionate developer who loves code.
Experience
Acme
Software Engineer
January 2023 - Present (2 years)
Joinville, Brazil
Responsible for backend services.
Beta
Developer
March 2020 - December 2022 (2 years 10 months)
Education
Some University
Page 1 of 2
"""


def test_parse_linkedin_export():
    p = rules.parse_linkedin(EXPORT, "Ana Pérez")
    assert p["headline"] == "Software Engineer at Acme"
    assert p["top_skills"] == ["C#", "Azure", "Leadership"]
    assert p["about"].startswith("Ana is a passionate")
    assert [r["title"] for r in p["experience"]] == ["Software Engineer", "Developer"]
    assert p["experience"][0]["current"] and p["experience"][0]["lines"] == ["Responsible for backend services."]
    assert p["experience"][1]["lines"] == []
    assert p["custom_url"] == "ana-perez-1a2b3c4d"


def test_score_linkedin_flags_and_never_scores_unanswered_sections():
    p = rules.parse_linkedin(EXPORT, "Ana Pérez")
    card = rules.score_linkedin(p, {}, [".NET", "backend"], "Ana Pérez")
    ids = {f["id"] for f in card["fixes"]}
    assert {"HL-2", "HL-3", "AB-2", "AB-3", "AB-9", "EX-3", "EX-4", "SK-2", "CR-1"} <= ids
    assert set(card["not_assessed"]) == {"featured", "visuals"}
    assert card["fixes"] == sorted(card["fixes"], key=lambda f: (-f["priority"], f["id"]))
    assert 0 <= card["overall"] < 60

    answered = rules.score_linkedin(p, {"photo": True, "banner_custom": False, "featured_count": 0}, [], "Ana Pérez")
    assert "visuals" not in answered["not_assessed"] and {"VS-2", "FT-1"} <= {f["id"] for f in answered["fixes"]}


def test_applying_a_plan_raises_the_projected_score():
    p = rules.parse_linkedin(EXPORT, "Ana Pérez")
    before = rules.score_linkedin(p, {}, ["backend"], "Ana Pérez")
    after = rules.score_linkedin(rules.apply_linkedin_changes(p, [
        {"area": "headline", "action": "replace", "proposed": "Backend engineer, C# and Azure | Payments and integrations | Cut API latency 40% at Acme"},
        {"area": "skills", "action": "replace", "proposed": "Backend, C#, Azure, SQL"},
    ]), {}, ["backend"], "Ana Pérez")
    assert after["overall"] > before["overall"]
    assert not any(f["section"] == "headline" and f["severity"] == "high" for f in after["fixes"])


CV = """Ana Pérez
ana@test.dev | +55 11 99999-0000 | linkedin.com/in/ana | github.com/ana
Summary
Backend engineer.
Experience
- Responsible for the billing service and its maintenance tasks
- Cut API latency from 500ms to 200ms for 100K daily users with Redis caching
Education
BSc Computer Science
Skills
C#, .NET, Azure, SQL
""" * 3


def test_ats_report():
    r = rules.ats_report(CV, "documents/cv/cv.pdf", ["C#", "Kubernetes", ".NET"], pages=1)
    by = {c["id"]: c for c in r["checks"]}
    assert by["format"]["status"] == "pass" and by["sections"]["status"] == "pass" and by["contact"]["status"] == "pass"
    assert by["verbs"]["status"] == "warn"
    assert r["keywords"]["matched"] == 2 and r["keywords"]["total"] == 3
    assert next(row for row in r["keywords"]["rows"] if row["term"] == "C#")["count"] == 3
    assert rules.ats_report(CV, "cv/main.tex", [])["checks"][0]["status"] == "warn"


def test_score_github():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    repo = {"name": "api", "description": "Payments API", "topics": ["dotnet"], "homepage": "", "pushed_at": "2026-11-20T00:00:00Z"}
    data = {
        "user": {"login": "ana", "name": "Ana", "bio": "Backend engineer · C#/.NET", "company": "", "location": "Brazil", "blog": ""},
        "repos": [repo, {**repo, "name": "old", "description": None, "topics": [], "pushed_at": "2020-01-01T00:00:00Z"}],
        "social": [], "pinned": ["api"], "profile_readme": None, "readmes": {"api": "# API"},
    }
    s = rules.score_github(data, now)
    assert s["scores"]["readme"] == 0 and s["findings"][0]["severity"] == "high"
    assert s["scores"]["metadata"] == 5  # name 1 + bio 3 + location 1
    assert s["pinned_known"] and s["evaluated_repos"] == ["api"]
    assert s["total"] == sum(s["scores"].values())


def test_unsupported_flags_new_numbers_and_skills():
    source = "Cut latency from 500ms to 200ms for 1,200 users. Skills: C#, Azure."
    assert rules.unsupported(source, "Cut latency 60% for 1200 users", ["C#", "Kubernetes"]) == [
        "The figure '60' does not appear in your profile", "'Kubernetes' does not appear in your profile"]


def test_compute_match():
    reqs = [{"text": "C#", "kind": "required", "met": "yes", "gap": "none"},
            {"text": "Azure", "kind": "required", "met": "partial", "gap": "minor"},
            {"text": "Go", "kind": "preferred", "met": "no", "gap": "minor"}]
    m = service.compute_match(reqs)
    assert m["required"]["pct"] == 75 and m["preferred"]["pct"] == 0 and m["score"] == 52 and m["band"] == "stretch"
    assert service.compute_match([*reqs, {"text": "On-site Berlin", "kind": "required", "met": "no", "gap": "critical"}])["band"] == "dealbreaker"


def test_apply_tailor_keeps_every_role_and_ignores_bad_indexes():
    master = Profile(
        summary="Old summary",
        competencies=[Competency(category="Backend", items="C#, SQL")],
        experience=[Experience(title="Dev", company="A", start="2020", bullets=["a1", "a2"]),
                    Experience(title="Lead", company="B", start="2022", bullets=["b1"])],
        projects=[Project(name="P0", description="x"), Project(name="P1", description="y")],
    )
    plan = TailorPlan(summary="Backend engineer for payments", competencies=[], keywords_added=[], changes=[],
                      experience=[ExperienceEdit(index=1, bullets=["b1"]), ExperienceEdit(index=7, bullets=["invented"]),
                                  ExperienceEdit(index=1, bullets=["dup"])],
                      projects=[1, 9])
    t = service.apply_tailor(master, plan)
    assert [e.company for e in t.experience] == ["B", "A"] and t.experience[1].bullets == ["a1", "a2"]
    assert [p.name for p in t.projects] == ["P1"] and t.summary.startswith("Backend")
    assert t.competencies == master.competencies and master.summary == "Old summary"


def test_apply_tailor_translates_the_whole_cv():
    from app.features.candidate.schemas import Identity
    from app.features.optimizer.schemas import ProjectEdit

    master = Profile(
        identity=Identity(headline="Backend Engineer", cv_language="English"),
        summary="Backend engineer",
        experience=[Experience(title="Dev", company="A", start="2020", bullets=["Built APIs"])],
        projects=[Project(name="P0", description="Billing"), Project(name="P1", description="Search")],
    )
    plan = TailorPlan(language="Portuguese", headline="Engenheiro Backend", summary="Engenheiro backend", competencies=[], keywords_added=[],
                      changes=[], experience=[ExperienceEdit(index=0, bullets=["Construi APIs"])], projects=[1, 0],
                      project_texts=[ProjectEdit(index=1, description="Busca"), ProjectEdit(index=0, description="Faturamento")])
    t = service.apply_tailor(master, plan)
    assert t.identity.cv_language == "Portuguese" and t.identity.headline == "Engenheiro Backend"
    assert [(p.name, p.description) for p in t.projects] == [("P1", "Busca"), ("P0", "Faturamento")]
    assert master.identity.cv_language == "English" and master.projects[0].description == "Billing"


def test_master_cv_summary_override_does_not_replace_the_tailored_summary(workspace):
    from app.features.candidate import service as candidate
    from app.features.candidate.cvspec import CvSpec
    from app.features.optimizer.schemas import TailorLayout

    master = Profile(summary="Backend engineer", experience=[Experience(title="Dev", company="A", start="2020", bullets=["x"])])
    candidate.save(master)
    candidate.save_cv_spec(CvSpec(summary="Short English summary", headline="English headline"))
    layout = TailorLayout(max_pages=None, font_size=None, hidden_sections=[])

    translated = master.model_copy(deep=True)
    translated.summary = "Engenheiro backend"
    translated.identity.headline = "Engenheiro Backend"
    spec = service._layout_spec(layout, translated)
    assert spec.summary == "" and spec.headline == ""

    untouched = service._layout_spec(layout, master.model_copy(deep=True))
    assert untouched.summary == "Short English summary" and untouched.headline == "English headline"


class _Run:
    def __init__(self):
        self.events = []

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def test_analyze_then_tailor_writes_a_separate_cv_and_flags_invented_facts(workspace, monkeypatch):
    from app.features.candidate import service as candidate
    from app.features.optimizer.schemas import JobAnalysis, Keyword, Requirement

    master = Profile(
        summary="Backend engineer, C# and Azure.",
        competencies=[Competency(category="Backend", items="C#, SQL")],
        experience=[Experience(title="Dev", company="Acme", start="2022", bullets=["Built billing APIs in C#", "Cut costs 30%"])],
    )
    candidate.save(master)
    (workspace / "cv").mkdir()
    (workspace / "cv" / "main_example.tex").write_text("\\documentclass{moderncv}\n% my tweak\n% personal data\n\\name{A}{B}\n", encoding="utf-8")

    analysis = JobAnalysis(
        title="Backend Engineer", company="Beta", location="Remote", salary="", seniority="Mid", summary="s",
        requirements=[Requirement(text="C#", kind="required", category="skill", met="yes", evidence="Acme", gap="none")],
        keywords=[Keyword(term="C#", kind="hard", importance="critical"), Keyword(term="Kubernetes", kind="hard", importance="important")],
        strengths=[], gap_strategies=[], red_flags=[], positive_signals=[], experience_order=[], cover_letter_points=[], recommendation="r",
    )
    plan = TailorPlan(summary="Backend engineer for payments, C# and Azure.", keywords_added=["Kubernetes"], changes=["x"], projects=[],
                      competencies=[Competency(category="Backend", items="C#, Kubernetes, SQL")],
                      experience=[ExperienceEdit(index=0, bullets=["Cut costs 45%", "Built billing APIs in C#"])])
    answers = iter([analysis, plan])
    monkeypatch.setattr(service.registry, "complete_json", lambda *a, **k: (next(answers), "fake"))
    monkeypatch.setattr(service.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    monkeypatch.setattr(candidate, "compile_tex", lambda rel, lr: None)

    rec = service.analyze_job(None, text="We need C# " * 30)
    assert rec["match"]["score"] == 100 and rec["cv_keywords"]["matched"] == 1

    service.tailor(rec["slug"], _Run())
    t = service.get_job(rec["slug"])["tailored"]
    assert t["tex"] == f"cv/tailored/{rec['slug']}.tex"
    tex = (workspace / t["tex"]).read_text(encoding="utf-8")
    assert "% my tweak" in tex and "Cut costs 45\\%" in tex
    assert "The figure '45' does not appear in your profile" in t["warnings"] and "'Kubernetes' does not appear in your profile" in t["warnings"]
    # The master CV and the profile are untouched
    assert "Cut costs 45" not in (workspace / "cv" / "main_example.tex").read_text(encoding="utf-8")
    assert candidate.load().experience[0].bullets == ["Built billing APIs in C#", "Cut costs 30%"]


def test_feedback_on_a_tailored_cv_then_undo(workspace, monkeypatch):
    from app.features.candidate import service as candidate
    from app.features.optimizer.schemas import JobAnalysis, Keyword, Requirement, TailorFeedbackReply, TailorLayout

    master = Profile(
        summary="Backend engineer, C# and Python.",
        competencies=[Competency(category="Backend", items="C#, Python, SQL")],
        experience=[Experience(title="Dev", company="Acme", start="2022", bullets=["Built billing APIs in C#", "Automated reports in Python"]),
                    Experience(title="Intern", company="Beta", start="2020", bullets=["Wrote tests"])],
    )
    candidate.save(master)
    analysis = JobAnalysis(
        title="Python Developer", company="Gamma", location="Remote", salary="", seniority="Mid", summary="s",
        requirements=[Requirement(text="Python", kind="required", category="skill", met="yes", evidence="Acme", gap="none")],
        keywords=[Keyword(term="Python", kind="hard", importance="critical")],
        strengths=[], gap_strategies=[], red_flags=[], positive_signals=[], experience_order=[], cover_letter_points=[], recommendation="r",
    )
    first = TailorPlan(summary="Backend engineer, C# and Python.", competencies=[], keywords_added=[], changes=[], projects=[],
                       experience=[ExperienceEdit(index=0, bullets=["Built billing APIs in C#", "Automated reports in Python"])])
    revised = TailorFeedbackReply(
        reply="Python primero y una sola página.", changes=["Python delante"], suggestions=["Quita las prácticas"],
        layout=TailorLayout(max_pages=1, font_size=None, hidden_sections=["references"]),
        plan=TailorPlan(summary="Python developer with C# background.", competencies=[], keywords_added=[], changes=[], projects=[],
                        experience=[ExperienceEdit(index=0, bullets=["Automated reports in Python", "Built billing APIs in C#"])]))
    question = TailorFeedbackReply(reply="¿Qué proyecto quieres destacar?", changes=[], suggestions=[], layout=revised.layout, plan=revised.plan)
    answers = iter([analysis, first, revised, question])
    monkeypatch.setattr(service.registry, "complete_json", lambda *a, **k: (next(answers), "fake"))
    monkeypatch.setattr(service.tools, "posting_guard", lambda text: {"text": text, "clean": True, "verdict": "clean"})
    compiled = []
    monkeypatch.setattr(candidate, "compile_tex", lambda rel, lr: compiled.append(rel) or rel.replace(".tex", ".pdf"))
    monkeypatch.setattr(candidate, "page_count", lambda rel: 1)

    slug = service.analyze_job(None, text="Python developer wanted " * 20)["slug"]
    service.tailor(slug, _Run())
    service.tailor_feedback(slug, "Pon Python primero y que quepa en una página", _Run())
    job = service.get_job(slug)
    t = job["tailored"]
    assert t["profile"]["experience"][0]["bullets"][0] == "Automated reports in Python" and t["layout"]["max_pages"] == 1
    tex = (workspace / t["tex"]).read_text(encoding="utf-8")
    assert tex.index("Automated reports") < tex.index("Built billing") and "References" not in tex
    assert [m["role"] for m in t["feedback"]] == ["user", "assistant"] and t["feedback"][1]["pages"] == 1 and job["can_undo"]

    n = len(compiled)
    assert service.tailor_feedback(slug, "Destaca un proyecto", _Run()) == {"changed": False} and len(compiled) == n

    service.tailor_undo(slug, _Run())
    t = service.get_job(slug)["tailored"]
    assert t["profile"]["experience"][0]["bullets"][0] == "Built billing APIs in C#" and t["layout"]["max_pages"] is None
    assert t["feedback"][-1]["text"] == "I have undone the last change." and not service.get_job(slug)["can_undo"]
    assert "Automated reports" in (workspace / t["tex"]).read_text(encoding="utf-8")

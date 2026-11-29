"""The CV's design and chat: how a spec shapes the CV, the preamble edits, fitting a page limit without AI, and a chat
turn end to end with the AI and the compiler faked."""

import threading

import pytest

from app.features.candidate import cv_chat, cvspec, render
from app.features.candidate import service as candidate
from app.features.candidate.cvspec import CvSpec, Rewrite
from app.features.candidate.schemas import Competency, Experience, Identity, Profile, Project

PROFILE = Profile(
    identity=Identity(full_name="Ana Pérez", headline="Backend Engineer", email="ana@test.dev"),
    summary="Backend engineer, C# and Azure.",
    competencies=[Competency(category="Backend", items="C#, SQL")],
    experience=[
        Experience(title="Senior Dev", company="Acme", start="2023", bullets=["Cut costs 30% with caching", "b2", "b3", "b4", "b5", "b6"]),
        Experience(title="Dev", company="Beta", start="2020", end="2023", bullets=["c1", "c2", "c3"]),
        Experience(title="Intern", company="Gamma", start="2019", end="2020", bullets=["d1", "d2"]),
    ],
    projects=[Project(name="P1", description="x"), Project(name="P2", description="y"), Project(name="P3", description="z")],
)


def test_apply_shapes_the_cv_not_the_facts():
    spec = CvSpec(max_bullets=4, older_from=1, older_bullets=1, max_projects=2, hidden_roles=["intern - gamma"],
                  hidden_projects=["P1"], headline="Backend Engineer · .NET",
                  rewrites=[Rewrite(original="Cut costs  30% with caching", text="Cut cloud costs 30% (Redis caching)")])
    p = cvspec.apply(PROFILE, spec)
    assert [e.company for e in p.experience] == ["Acme", "Beta"]
    assert p.experience[0].bullets == ["Cut cloud costs 30% (Redis caching)", "b2", "b3", "b4"]
    assert p.experience[1].bullets == ["c1"]
    assert [x.name for x in p.projects] == ["P2", "P3"] and p.identity.headline.endswith(".NET")
    assert len(PROFILE.experience[0].bullets) == 6  # the profile itself is untouched


def test_layout_edits_the_preamble_only():
    pre = render.DEFAULT_PREAMBLE + "% my tweak\n"
    out = cvspec.apply_layout(pre, CvSpec(style="classic", color="green", font_size=10, margin_scale=0.88))
    assert "\\documentclass[10pt,a4paper,sans]{moderncv}" in out and "\\moderncvstyle{classic}" in out
    assert "\\moderncvcolor{green}" in out and "\\usepackage[scale=0.88]{geometry}" in out and "% my tweak" in out
    bare = cvspec.apply_layout("\\documentclass[a4paper]{moderncv}\n", CvSpec(margin_scale=2))
    assert "\\documentclass[11pt,a4paper]{moderncv}" in bare and "scale=0.92" in bare


def test_section_order_and_hidden():
    tex = cvspec.render_tex(PROFILE, CvSpec(section_order=["projects", "experience"], hidden_sections=["references"]), "")
    assert tex.index("Selected Projects") < tex.index("Professional Experience") < tex.index("Core Competencies")
    assert "References" not in tex and tex.count("\\begin{itemize}") == tex.count("\\end{itemize}")


def test_preferences_reach_claude_md():
    prefs = cvspec.preferences(CvSpec(max_pages=1, hidden_sections=["references"], notes=["Lead with results"]))
    assert prefs[0] == "Length: at most 1 page." and "Lead with results" in prefs
    section = render.claude_section(PROFILE, prefs)
    assert "### CV preferences" in section and "- Length: at most 1 page." in section
    assert cvspec.preferences(CvSpec()) == []


def test_sanitize_drops_what_the_profile_lacks():
    spec = cv_chat.sanitize(CvSpec(hidden_roles=["DEV - beta", "Ghost - Nowhere"], hidden_projects=["p9"],
                                   rewrites=[Rewrite(original="invented bullet", text="x")], max_pages=0), PROFILE)
    assert spec.hidden_roles == ["Dev - Beta"] and spec.hidden_projects == [] and spec.rewrites == [] and spec.max_pages is None


class _Run:
    def __init__(self):
        self.events, self.cancel, self.process = [], threading.Event(), None

    def emit(self, kind, text="", **_):
        self.events.append((kind, text))


def _fake_compiler(monkeypatch, pages_for):
    """render_cv stand-in: the page count is a function of the spec."""
    calls = []

    def render_cv(lr, spec=None):
        calls.append(spec)
        return {"pdf": "cv/main_example.pdf", "pages": pages_for(spec), "layout": None}

    monkeypatch.setattr(candidate, "render_cv", render_cv)
    return calls


def test_fit_shrinks_until_it_fits(workspace, monkeypatch):
    # 3 pages, minus one per change: font, margins, then older bullets would be next
    def pages(s):
        return 3 - (s.font_size == 10) - (s.margin_scale >= 0.88) - (s.older_bullets is not None)

    _fake_compiler(monkeypatch, pages)
    spec = CvSpec(max_pages=1, hidden_sections=["references"])
    spec, result, steps = cv_chat.fit(_Run(), spec, {"pdf": "x", "pages": 3})
    assert result["pages"] == 1 and steps == ["Letra de 11 a 10 pt", "Márgenes más estrechos"]
    assert spec.font_size == 10 and spec.older_bullets is None


def test_chat_turn_then_undo(workspace, monkeypatch):
    candidate.save(PROFILE)
    reply = cv_chat.CvChatReply(reply="Lo dejo en una página.", spec=CvSpec(max_pages=1, max_bullets=4), changes=["Límite: 1 página"],
                                suggestions=["Prueba un estilo más clásico"])
    monkeypatch.setattr(cv_chat.registry, "complete_json", lambda *a, **k: (reply, "fake"))
    calls = _fake_compiler(monkeypatch, lambda s: 1 if s.max_bullets else 2)

    cv_chat.chat("Quiero que el currículum solo tenga una página", _Run())
    assert candidate.cv_spec().max_pages == 1 and len(calls) == 1
    st = cv_chat.state()
    assert [m["role"] for m in st["messages"]] == ["user", "assistant"] and st["can_undo"]
    assert st["messages"][1]["pages"] == 1 and "Prueba un estilo más clásico" in st["suggestions"]
    assert "Length: at most 1 page." in st["preferences"]

    cv_chat.undo(_Run())
    assert candidate.cv_spec() == CvSpec() and not cv_chat.state()["can_undo"]
    with pytest.raises(Exception):
        cv_chat.undo(_Run())


def test_chat_question_does_not_recompile(workspace, monkeypatch):
    candidate.save(PROFILE)
    reply = cv_chat.CvChatReply(reply="¿Qué experiencias quieres quitar?", spec=CvSpec(), changes=[], suggestions=[])
    monkeypatch.setattr(cv_chat.registry, "complete_json", lambda *a, **k: (reply, "fake"))
    calls = _fake_compiler(monkeypatch, lambda s: 2)
    assert cv_chat.chat("Quita cosas", _Run()) == {"changed": False} and calls == []


def test_chat_reverts_a_spec_that_does_not_compile(workspace, monkeypatch):
    candidate.save(PROFILE)
    reply = cv_chat.CvChatReply(reply="Estilo fancy.", spec=CvSpec(style="fancy"), changes=["Estilo fancy"], suggestions=[])
    monkeypatch.setattr(cv_chat.registry, "complete_json", lambda *a, **k: (reply, "fake"))
    monkeypatch.setattr(candidate, "render_cv", lambda lr, spec=None: {"pdf": None if spec.style == "fancy" else "x", "pages": 2})
    cv_chat.chat("Hazlo más llamativo", _Run())
    assert candidate.cv_spec().style == "banking"
    assert "No compiló" in cv_chat.state()["messages"][-1]["text"]

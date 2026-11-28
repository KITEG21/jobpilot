"""The CV chat: the candidate says what they want ("que quepa en una página", "estilo más clásico", "quita las
referencias") and the CV changes.

Each message becomes a new CV spec (cvspec.CvSpec) chosen by the AI; the code then validates it against the profile,
recompiles, measures the real page count, and, when a page limit is not met, shrinks the CV step by step without AI
(cvspec.FIT_STEPS) until it fits. Every change can be undone; the profile (the facts) is never edited here.
"""

import json
from collections.abc import Callable
from datetime import datetime

from pydantic import BaseModel, Field

from app.ai import registry
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import AppError
from app.features.candidate import cvspec, render
from app.features.candidate import service as candidate
from app.features.candidate.cvspec import CvSpec
from app.features.candidate.schemas import Profile
from app.features.runs.manager import LiveRun

CHAT_FILE = "cv_chat.json"
HISTORY = 12


class CvChatReply(BaseModel):
    reply: str = Field(description="Your answer to the candidate: what you changed and why, or the question you need answered. "
                                   "Short, plain, no Markdown headings")
    spec: CvSpec = Field(description="The complete new spec; the current one unchanged when you only answer or ask")
    changes: list[str] = Field(description="One line per change made; empty when none")
    suggestions: list[str] = Field(description="2-4 next requests the candidate could make, in their voice and language, "
                                               "short (e.g. 'Quita la sección de referencias')")


SYSTEM = """You are a CV designer and editor. The candidate's master CV is generated (moderncv LaTeX) from their profile and
a CV spec; you change the CV ONLY by returning a new spec. The spec controls: page limit, moderncv style and color,
font size, margins, section order and visibility, which roles and projects appear, bullets per role (recent vs older
roles), the number of projects, and CV-only rewordings of the summary, the headline and individual bullets.

Rules:
- Facts come from the profile only. Rewordings keep every fact and number (shorter, clearer, stronger verbs are fine);
  never add a metric, tool, employer, title or date. If the candidate wants content the profile lacks, say they must add
  it in «Mi perfil → Perfil» first, and change nothing for it.
- `rewrites[].original` must be a bullet copied exactly from the profile. `hidden_roles` uses the 'Title - Company'
  labels shown below; `hidden_projects` the project names.
- Page limit: set max_pages. You may also decide what goes first (hide an old, irrelevant role; fewer bullets on older
  roles); the app then measures the compiled PDF and, if it is still too long, shrinks it automatically (references,
  font, margins, bullets of older roles, projects). Prefer cutting the least relevant content over making it unreadable.
- Recruiter good practice: 1 page for under ~10 years of experience is a sound choice; reverse-chronological; recent
  roles with 3-5 result bullets; older roles compressed; no references section needed.
- If the request is ambiguous or would hurt the CV, ask or advise in `reply` and keep the spec unchanged.
- Changing the CV's language means translating the profile: say it is done in «Mi perfil → Perfil» (CV language).
- Preferences you cannot express with the other fields (e.g. 'start every bullet with the result') go in `notes`: the
  agents that write tailored CVs follow them.
Reply in {language}."""


def _path():
    return candidate._dir() / CHAT_FILE


def _messages() -> list[dict]:
    path = _path()
    return json.loads(path.read_text(encoding="utf-8")).get("messages", []) if path.is_file() else []


def _save_messages(messages: list[dict]) -> None:
    _path().write_text(json.dumps({"messages": messages[-200:]}, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _profile_view(p: Profile) -> str:
    lines = [f"Headline: {p.identity.headline}", f"CV language: {p.identity.cv_language}", f"Summary: {p.summary}",
             "Competencies: " + " | ".join(f"{c.category}: {c.items}" for c in p.competencies), "Experience (most recent first):"]
    for n, e in enumerate(p.experience):
        lines.append(f"[{n}] {cvspec.role_label(e)} ({e.start} - {e.end})")
        lines += [f"    - {b}" for b in e.bullets]
    lines.append("Projects: " + " | ".join(f"{pr.name}: {pr.description}" for pr in p.projects))
    lines.append("Education: " + " | ".join(f"{e.degree}, {e.institution}" for e in p.education))
    counts = {"certifications": len(p.certifications), "publications": len(p.publications), "awards": len(p.awards)}
    lines.append("Other sections (items): " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return "\n".join(lines)


def sanitize(spec: CvSpec, profile: Profile) -> CvSpec:
    """Drop what does not match the profile, clamp what has a range."""
    spec = spec.model_copy(deep=True)
    labels = {cvspec.role_label(e).casefold(): cvspec.role_label(e) for e in profile.experience}
    spec.hidden_roles = [labels[x.casefold()] for x in spec.hidden_roles if x.casefold() in labels]
    names = {pr.name.casefold(): pr.name for pr in profile.projects}
    spec.hidden_projects = [names[x.casefold()] for x in spec.hidden_projects if x.casefold() in names]
    bullets = {" ".join(b.split()).casefold() for e in profile.experience for b in e.bullets}
    spec.rewrites = [r for r in spec.rewrites if " ".join(r.original.split()).casefold() in bullets and r.text.strip()]
    spec.margin_scale = min(0.92, max(0.7, spec.margin_scale))
    spec.max_pages = spec.max_pages if spec.max_pages and spec.max_pages > 0 else None
    spec.section_order = list(dict.fromkeys(spec.section_order))
    return spec


def _warnings(profile: Profile, spec: CvSpec) -> list[str]:
    from app.features.optimizer.rules import unsupported  # pure helpers; the optimizer builds on this package

    source = render.profile_md(profile)
    text = "\n".join([spec.summary, spec.headline, *(r.text for r in spec.rewrites)])
    return unsupported(source, text)


def _render(lr: LiveRun, spec: CvSpec) -> dict:
    lr.emit("info", "Compilando el CV…")
    return candidate.render_cv(lr, spec)


def fit(lr: LiveRun, spec: CvSpec, result: dict, render: Callable[[LiveRun, CvSpec], dict] | None = None,
        profile: Profile | None = None) -> tuple[CvSpec, dict, list[str]]:
    """Shrink the CV step by step until it meets spec.max_pages (or the steps run out). No AI involved.
    `render`/`profile`: another CV than the master (e.g. one tailored to a posting) and the profile it shows."""
    steps: list[str] = []
    render = render or _render
    profile = profile or candidate.load()
    existing = candidate._read(candidate.MASTER_CV)
    for label, step in cvspec.FIT_STEPS:
        if not result.get("pages") or result["pages"] <= (spec.max_pages or 99):
            break
        trial = spec.model_copy(deep=True)
        if not step(trial):
            continue
        # A step that changes nothing on this CV (no publications to hide...) is not worth a compile
        if profile and cvspec.render_tex(profile, trial, existing) == cvspec.render_tex(profile, spec, existing):
            spec = trial
            continue
        lr.emit("text", f"No cabe en {spec.max_pages} ({result['pages']} páginas): {label.lower()}")
        attempt = render(lr, trial)
        if not attempt.get("pdf"):
            continue
        spec, result = trial, attempt
        steps.append(label)
    return spec, result, steps


def chat(message: str, lr: LiveRun, provider: str | None = None) -> dict:
    profile = candidate.load()
    if not profile:
        raise AppError("Genera o rellena primero tu perfil: el CV sale de él", 409)
    current = candidate.cv_spec()
    status = candidate.status()
    messages = _messages()
    history = "\n".join(f"{m['role']}: {m['text']}" for m in messages[-HISTORY:] if m["role"] in ("user", "assistant"))
    prompt = (
        f"<profile>\n{_profile_view(profile)}\n</profile>\n\n"
        f"CURRENT SPEC: {current.model_dump_json()}\n"
        f"CURRENT CV: {status.get('cv_pages') or '?'} pages; layout problems: {status.get('cv_layout') or 'none detected'}\n\n"
        f"CONVERSATION SO FAR:\n{history or '(none)'}\n\nCANDIDATE: {message}"
    )
    lr.emit("info", "Interpretando tu petición…")
    with SessionLocal() as db:
        reply, model = registry.complete_json(db, "profile_audit", SYSTEM.replace("{language}", settings.report_language),
                                              prompt, CvChatReply, provider)
    spec = sanitize(reply.spec, profile)
    entry = {"role": "assistant", "text": reply.reply, "changes": reply.changes, "suggestions": reply.suggestions,
             "model": model, "at": _now()}
    messages.append({"role": "user", "text": message, "at": _now()})
    if spec == current:
        messages.append(entry)
        _save_messages(messages)
        lr.emit("result", reply.reply)
        return {"changed": False}
    entry["warnings"] = _warnings(profile, spec)
    entry["spec_before"] = current.model_dump()
    result = _render(lr, spec)
    if not result.get("pdf"):
        _render(lr, current)
        entry["text"] += " — No compiló con ese cambio, así que lo he deshecho."
        entry["changes"] = []
        entry.pop("spec_before")
        spec = current
    elif spec.max_pages and (result.get("pages") or 0) > spec.max_pages:
        spec, result, steps = fit(lr, spec, result)
        entry["fit"] = steps
        if result["pages"] > spec.max_pages:
            entry["text"] += (f" — Aun reduciendo ({len(steps)} pasos) ocupa {result['pages']} páginas: dime qué experiencias o "
                              "proyectos quitar.")
    candidate.save_cv_spec(spec)
    entry["pages"] = result.get("pages")
    entry["layout"] = result.get("layout")
    messages.append(entry)
    _save_messages(messages)
    lr.emit("result", f"{reply.reply} ({result.get('pages')} páginas)")
    return {"changed": True, "pages": result.get("pages")}


def undo(lr: LiveRun) -> dict:
    messages = _messages()
    last = next((m for m in reversed(messages) if m.get("spec_before") and not m.get("undone")), None)
    if not last:
        raise AppError("No hay cambios que deshacer", 409)
    spec = CvSpec.model_validate(last["spec_before"])
    result = _render(lr, spec)
    candidate.save_cv_spec(spec)
    last["undone"] = True
    messages.append({"role": "assistant", "text": "He deshecho el último cambio.", "pages": result.get("pages"), "at": _now()})
    _save_messages(messages)
    lr.emit("result", f"Cambio deshecho ({result.get('pages')} páginas)")
    return {"pages": result.get("pages")}


def reset(lr: LiveRun) -> dict:
    before = candidate.cv_spec()
    result = _render(lr, CvSpec())
    candidate.save_cv_spec(CvSpec())
    messages = _messages()
    messages.append({"role": "assistant", "text": "Diseño del CV restablecido.", "pages": result.get("pages"),
                     "spec_before": before.model_dump(), "at": _now()})
    _save_messages(messages)
    lr.emit("result", "Diseño restablecido")
    return {"pages": result.get("pages")}


def suggestions(profile: Profile | None, spec: CvSpec, status: dict, last_ai: list[str]) -> list[str]:
    """Next requests worth offering: from the CV's measured state first, then the AI's."""
    out: list[str] = []
    pages = status.get("cv_pages")
    if pages and pages > 1 and spec.max_pages != 1:
        out.append("Quiero que el currículum solo tenga una página")
    if pages and pages > 2 and spec.max_pages != 2:
        out.append("Que ocupe como máximo dos páginas")
    if status.get("cv_layout"):
        out.append("Arregla los saltos de página")
    if "references" not in spec.hidden_sections:
        out.append("Quita la sección de referencias")
    if profile:
        if any(len(e.bullets) > 5 for e in profile.experience) and spec.max_bullets is None:
            out.append("Deja como máximo 4 viñetas por puesto")
        if len(profile.experience) >= 4 and spec.older_bullets is None:
            out.append("Resume las experiencias más antiguas")
        if len(profile.summary) > 450 and not spec.summary:
            out.append("Acorta el resumen a tres líneas")
        if profile.projects and spec.section_order.index("projects") > spec.section_order.index("education"):
            out.append("Pon los proyectos antes de la formación")
    if spec.style == "banking":
        out.append("Prueba un estilo más clásico")
    out += [s for s in last_ai if s not in out]
    return out[:6]


def state() -> dict:
    profile = candidate.load()
    spec = candidate.cv_spec()
    status = candidate.status()
    messages = [m for m in _messages() if m["role"] in ("user", "assistant")]
    last_ai = next((m.get("suggestions") or [] for m in reversed(messages) if m["role"] == "assistant"), [])
    return {
        "messages": [{k: v for k, v in m.items() if k != "spec_before"} | {"undoable": bool(m.get("spec_before")) and not m.get("undone")}
                     for m in messages[-60:]],
        "spec": spec.model_dump(),
        "preferences": cvspec.preferences(spec),
        "suggestions": suggestions(profile, spec, status, last_ai),
        "can_undo": any(m.get("spec_before") and not m.get("undone") for m in messages),
    }

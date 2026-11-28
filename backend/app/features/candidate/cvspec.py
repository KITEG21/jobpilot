"""The CV's design: how the profile becomes the master CV, kept apart from the facts.

The profile says WHAT is true; the spec says how the CV shows it: length, moderncv style, font, margins, section
order and visibility, which roles and projects appear and with how many bullets, and CV-only rewordings. The CV
chat edits the spec, never the profile. Pure functions, no file access, except load/save.
"""

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.features.candidate import render
from app.features.candidate.schemas import Profile

Section = Literal["summary", "competencies", "experience", "projects", "education", "languages", "certifications",
                  "publications", "awards", "references"]
DEFAULT_ORDER: list[Section] = list(render.SECTIONS)  # type: ignore[arg-type]


class Rewrite(BaseModel):
    original: str = Field(description="A bullet exactly as the profile has it")
    text: str = Field(description="How the CV shows it: same facts and numbers, usually shorter")


class CvSpec(BaseModel):
    max_pages: int | None = Field(None, description="Page limit; null = no limit")
    style: Literal["banking", "classic", "casual", "oldstyle", "fancy"] = "banking"
    color: Literal["blue", "orange", "green", "red", "purple", "grey", "black"] = "blue"
    font_size: Literal[10, 11, 12] = 11
    margin_scale: float = Field(0.8, description="Share of the page the text uses, 0.70 (wide margins) to 0.92 (narrow)")
    section_order: list[Section] = Field(default_factory=lambda: list(DEFAULT_ORDER))
    hidden_sections: list[Section] = Field(default_factory=list)
    max_bullets: int | None = Field(None, description="Bullets per role; null = all")
    older_from: int = Field(2, description="Roles at this index or later (0 = most recent) count as older")
    older_bullets: int | None = Field(None, description="Bullets per older role; null = same as max_bullets")
    max_projects: int | None = None
    hidden_roles: list[str] = Field(default_factory=list, description="'Title - Company' labels of roles left out")
    hidden_projects: list[str] = Field(default_factory=list, description="Project names left out")
    summary: str = Field("", description="CV-only summary; '' = the profile's")
    headline: str = Field("", description="CV-only headline under the name; '' = the profile's")
    rewrites: list[Rewrite] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list, description="Preferences the app cannot enforce, for the agents that write "
                                                                 "tailored CVs (e.g. 'Lead every bullet with the result')")


def role_label(e) -> str:
    return f"{e.title} - {e.company}"


def apply(profile: Profile, spec: CvSpec) -> Profile:
    """The profile as this CV shows it."""
    p = profile.model_copy(deep=True)
    rewrites = {" ".join(r.original.split()).casefold(): r.text.strip() for r in spec.rewrites if r.text.strip()}
    hidden = {x.casefold() for x in spec.hidden_roles}
    roles = [e for e in p.experience if role_label(e).casefold() not in hidden]
    for n, e in enumerate(roles):
        e.bullets = [rewrites.get(" ".join(b.split()).casefold(), b) for b in e.bullets]
        limit = spec.older_bullets if n >= spec.older_from and spec.older_bullets is not None else spec.max_bullets
        if limit is not None:
            e.bullets = e.bullets[: max(0, limit)]
    p.experience = roles
    hidden_projects = {x.casefold() for x in spec.hidden_projects}
    p.projects = [pr for pr in p.projects if pr.name.casefold() not in hidden_projects][: spec.max_projects]
    if spec.summary.strip():
        p.summary = spec.summary.strip()
    if spec.headline.strip():
        p.identity.headline = spec.headline.strip()
    return p


def apply_layout(preamble: str, spec: CvSpec) -> str:
    """Style, color, font size and margins in the CV's preamble; every other customization stays."""
    def documentclass(m: re.Match) -> str:
        opts = [o for o in m.group(1).split(",") if o.strip() and not re.fullmatch(r"\s*\d+pt\s*", o)]
        return f"\\documentclass[{spec.font_size}pt,{','.join(o.strip() for o in opts)}]{{moderncv}}".replace(",]", "]")

    out = re.sub(r"\\documentclass\[([^\]]*)\]\{moderncv\}", documentclass, preamble, count=1)
    out = re.sub(r"\\moderncvstyle\{[^}]*\}", lambda _: f"\\moderncvstyle{{{spec.style}}}", out, count=1)
    out = re.sub(r"\\moderncvcolor\{[^}]*\}", lambda _: f"\\moderncvcolor{{{spec.color}}}", out, count=1)
    scale = f"{min(0.92, max(0.7, spec.margin_scale)):.2f}"
    if re.search(r"\\usepackage\[[^\]]*scale=[\d.]+[^\]]*\]\{geometry\}", out):
        out = re.sub(r"(\\usepackage\[[^\]]*scale=)[\d.]+", lambda m: m.group(1) + scale, out, count=1)
    else:
        out = out.rstrip() + f"\n\\usepackage[scale={scale}]{{geometry}}\n"
    return out


def render_tex(profile: Profile, spec: CvSpec, existing_tex: str) -> str:
    """The master CV for this profile and spec, keeping the existing file's preamble customizations."""
    preamble = apply_layout(render.preamble_of(existing_tex) if existing_tex else render.DEFAULT_PREAMBLE, spec)
    return render.cv_tex(apply(profile, spec), preamble, list(spec.section_order), set(spec.hidden_sections))


LABELS = {"summary": "resumen", "competencies": "competencias", "experience": "experiencia", "projects": "proyectos",
          "education": "formación", "languages": "idiomas", "certifications": "certificaciones", "publications": "publicaciones",
          "awards": "premios", "references": "referencias"}


def preferences(spec: CvSpec) -> list[str]:
    """The spec as instructions for the agents that write tailored CVs (CLAUDE.md → CV preferences)."""
    out = []
    if spec.max_pages:
        out.append(f"Length: at most {spec.max_pages} page{'s' if spec.max_pages > 1 else ''}.")
    default = CvSpec()
    if (spec.style, spec.color, spec.font_size) != (default.style, default.color, default.font_size):
        out.append(f"Layout: moderncv style {spec.style}, color {spec.color}, {spec.font_size}pt.")
    if spec.section_order != default.section_order:
        out.append("Section order: " + ", ".join(spec.section_order) + ".")
    if spec.hidden_sections:
        out.append("Leave out these sections: " + ", ".join(spec.hidden_sections) + ".")
    if spec.max_bullets is not None or spec.older_bullets is not None:
        out.append(f"Bullets: at most {spec.max_bullets or 'all'} per role"
                   + (f", {spec.older_bullets} for roles older than the {spec.older_from} most recent" if spec.older_bullets is not None else "") + ".")
    if spec.hidden_roles:
        out.append("Leave out these roles: " + "; ".join(spec.hidden_roles) + ".")
    return out + spec.notes


# --- fitting a page limit, without AI: each step frees space, cheapest loss first ---


def _hide(section: str):
    def step(s: CvSpec) -> bool:
        if section in s.hidden_sections:
            return False
        s.hidden_sections = [*s.hidden_sections, section]  # type: ignore[list-item]
        return True
    return step


def _set(field: str, value, better=lambda old, new: old is None or new < old):
    def step(s: CvSpec) -> bool:
        if not better(getattr(s, field), value):
            return False
        setattr(s, field, value)
        return True
    return step


FIT_STEPS = [
    ("Quito «Referencias» (se sobreentiende que las das si te las piden)", _hide("references")),
    ("Letra de 11 a 10 pt", _set("font_size", 10, lambda old, new: old > new)),
    ("Márgenes más estrechos", _set("margin_scale", 0.88, lambda old, new: old < new)),
    ("Experiencias antiguas: 2 viñetas", _set("older_bullets", 2)),
    ("Máximo 4 viñetas por puesto", _set("max_bullets", 4)),
    ("Proyectos: los 2 primeros", _set("max_projects", 2)),
    ("Quito publicaciones y premios", lambda s: _hide("publications")(s) | _hide("awards")(s)),
    ("Experiencias antiguas: 1 viñeta", _set("older_bullets", 1)),
    ("Máximo 3 viñetas por puesto", _set("max_bullets", 3)),
    ("Proyectos: solo el primero", _set("max_projects", 1)),
    ("Márgenes mínimos", _set("margin_scale", 0.92, lambda old, new: old < new)),
]


def load(path: Path) -> CvSpec:
    return CvSpec.model_validate_json(path.read_text(encoding="utf-8")) if path.is_file() else CvSpec()


def save(path: Path, spec: CvSpec) -> None:
    path.write_text(json.dumps(spec.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")

"""Profile edits the chat assistant may make: small, structured and validated against the real profile.

The AI never rewrites the profile: it names an edit (add skills to a category, add a bullet to a role...) and this module
applies it to profile.json. Every save keeps the previous version in profile/.versions/ and marks the profile as not yet
applied to the engine, so the candidate still decides when the CV and the engine files are regenerated.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.core.errors import AppError
from app.features.candidate import service as candidate
from app.features.candidate.schemas import Competency, Profile, Project

EditKind = Literal["add_skills", "set_competency", "add_bullet", "add_project", "add_certification", "set_summary", "set_headline"]


class ProfileEdit(BaseModel):
    kind: EditKind = Field(description=(
        "add_skills: merge `skills` into the competency `category` (created when missing; duplicates are skipped). "
        "set_competency: replace the whole items line of `category` with `skills` (use it to reorder or tidy a category). "
        "add_bullet: add the achievement `text` to the experience at `company` (put it first when `first` is true). "
        "add_project: add a project (`name`, `skills` = its stack, `text` = description, `url`). "
        "add_certification: add `text` to the certifications. "
        "set_summary / set_headline: replace the CV summary / headline with `text`."))
    category: str | None = Field(None, description="add_skills / set_competency: an existing category from the profile when one fits")
    skills: list[str] | None = Field(None, description="add_skills / set_competency / add_project: skill names, no commas inside one")
    company: str | None = Field(None, description="add_bullet: the company exactly as in the profile's experience list")
    text: str | None = Field(None, description="add_bullet, add_project, add_certification, set_summary, set_headline")
    name: str | None = Field(None, description="add_project: the project name")
    url: str | None = Field(None, description="add_project: optional link")
    first: bool = Field(False, description="add_bullet: put it before the other bullets")


def view(p: Profile) -> str:
    """What the model sees of the profile: enough to place an edit without duplicating anything."""
    lines = [f"Headline: {p.identity.headline}", f"Summary: {p.summary}", "Competencies (category: items):"]
    lines += [f"  {c.category}: {c.items}" for c in p.competencies]
    lines.append("Experience (company | title | dates | bullets):")
    lines += [f"  {e.company} | {e.title} | {e.start} - {e.end} | {len(e.bullets)} bullets" for e in p.experience]
    lines.append("Projects: " + (" | ".join(pr.name for pr in p.projects) or "-"))
    lines.append("Certifications: " + (" | ".join(p.certifications) or "-"))
    return "\n".join(lines)


def _clean(items: list[str] | None) -> list[str]:
    return list(dict.fromkeys(s.strip() for s in (items or []) if s and s.strip()))


def _items(competency: Competency) -> list[str]:
    return [s.strip() for s in competency.items.split(",") if s.strip()]


def _competency(profile: Profile, category: str) -> Competency | None:
    return next((c for c in profile.competencies if c.category.casefold() == category.casefold()), None)


def _need(value: str | None, what: str) -> str:
    value = (value or "").strip()
    if not value:
        raise AppError(f"The {what} is missing", 422)
    return value


def _add_skills(p: Profile, e: ProfileEdit) -> str:
    category, skills = _need(e.category, "skill category"), _clean(e.skills)
    if not skills:
        raise AppError("No skills were given", 422)
    found = _competency(p, category)
    if not found:
        p.competencies.append(Competency(category=category, items=", ".join(skills)))
        return f"Added {', '.join(skills)} under a new category “{category}”"
    have = {s.casefold() for s in _items(found)}
    new = [s for s in skills if s.casefold() not in have]
    if not new:
        return f"Already in “{found.category}”: {', '.join(skills)}"
    found.items = ", ".join([*_items(found), *new])
    return f"Added {', '.join(new)} to “{found.category}”"


def _set_competency(p: Profile, e: ProfileEdit) -> str:
    category, skills = _need(e.category, "skill category"), _clean(e.skills)
    found = _competency(p, category)
    if not found:
        raise AppError(f"There is no category “{category}” in the profile", 422)
    # Tidying may reorder or drop duplicates, never drop a skill the candidate listed
    lost = {s.casefold() for s in _items(found)} - {s.casefold() for s in skills}
    if lost or not skills:
        raise AppError("Tidying a category cannot remove skills: " + ", ".join(sorted(lost)), 422)
    found.items = ", ".join(skills)
    return f"Reordered “{found.category}”"


def _experience(p: Profile, company: str):
    wanted = company.casefold()
    matches = [x for x in p.experience if x.company.strip() and (wanted in x.company.casefold() or x.company.casefold() in wanted)]
    if len(matches) != 1:
        raise AppError(f"I could not find a single experience at “{company}” in your profile: add that role first"
                       if not matches else f"Several experiences match “{company}”: say which one", 422)
    return matches[0]


def _add_bullet(p: Profile, e: ProfileEdit) -> str:
    role = _experience(p, _need(e.company, "company"))
    text = _need(e.text, "bullet")
    if text.casefold() in {b.casefold() for b in role.bullets}:
        return f"That bullet is already under {role.company}"
    role.bullets.insert(0 if e.first else len(role.bullets), text)
    return f"Added a bullet to {role.title} · {role.company}"


def _add_project(p: Profile, e: ProfileEdit) -> str:
    name = _need(e.name, "project name")
    if any(pr.name.casefold() == name.casefold() for pr in p.projects):
        raise AppError(f"“{name}” is already in your projects", 422)
    p.projects.append(Project(name=name, stack=", ".join(_clean(e.skills)), description=_need(e.text, "project description"),
                              url=(e.url or "").strip()))
    return f"Added the project “{name}”"


def _add_certification(p: Profile, e: ProfileEdit) -> str:
    text = _need(e.text, "certification")
    if text.casefold() in {c.casefold() for c in p.certifications}:
        return f"“{text}” is already in your certifications"
    p.certifications.append(text)
    return f"Added the certification “{text}”"


def _set_summary(p: Profile, e: ProfileEdit) -> str:
    p.summary = _need(e.text, "summary")
    return "Updated the CV summary"


def _set_headline(p: Profile, e: ProfileEdit) -> str:
    p.identity.headline = _need(e.text, "headline")
    return "Updated the CV headline"


EDITS = {"add_skills": _add_skills, "set_competency": _set_competency, "add_bullet": _add_bullet, "add_project": _add_project,
         "add_certification": _add_certification, "set_summary": _set_summary, "set_headline": _set_headline}


def apply(edits: list[ProfileEdit]) -> dict:
    """Apply the edits in order and save once. One that fails is reported and skipped; the rest still go in."""
    profile = candidate.load()
    if not profile:
        raise AppError("There is no profile yet: generate or fill in your profile first", 409)
    done, failed = [], []
    for edit in edits:
        try:
            done.append(EDITS[edit.kind](profile, edit))
        except AppError as e:
            failed.append(e.message)
    if done:
        candidate.save(profile)
    return {"done": done, "failed": failed}

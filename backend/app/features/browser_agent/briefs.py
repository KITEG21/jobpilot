"""What the code hands the browser agent: short, precomputed briefs instead of letting it read files or explore.

Size matters: the brief is re-read on every agent turn, so it carries only the facts an application form can ask
for, the values already decided, and the steps left.
"""

import re

from app.features.applications import forms
from app.features.candidate import service as candidate
from app.workspace import files

FACTS_LIMIT = 5000
# Profile sections an application form can ask about (salary, notice, authorization, relocation, form answers...)
FORM_SECTIONS = re.compile(r"form|application|preferenc|salar|notice|authori|visa|relocat|availab|deal|remote|work", re.I)


def facts() -> str:
    """The candidate's facts for forms: contact, location, languages, roles with dates, skills, form-related notes."""
    c = forms.candidate()
    out = [f"Name: {c.full_name} (first: {c.first_name}; last: {c.last_name})", f"Email: {c.email}", f"Phone: {c.phone}",
           f"Location: {c.location}", f"LinkedIn: {c.linkedin}", f"GitHub: {c.github}", f"Website: {c.website}"]
    profile = candidate.load()
    if profile:
        i = profile.identity
        if i.location_note:
            out.append(f"Location conditions: {i.location_note}")
        if i.status:
            out.append(f"Status: {i.status}")
        if profile.languages:
            out.append("Languages: " + "; ".join(f"{x.language} {x.level}" for x in profile.languages))
        out.append("Experience (most recent first):")
        out += [f"- {e.title} at {e.company} ({e.start} - {e.end}){f', {e.location}' if e.location else ''}" for e in profile.experience]
        if profile.education:
            out.append("Education: " + "; ".join(f"{e.degree}, {e.institution} ({e.end or e.start})" for e in profile.education))
        if profile.competencies:
            out.append("Skills: " + " | ".join(f"{x.category}: {x.items}" for x in profile.competencies))
        if profile.summary:
            out.append(f"Summary: {profile.summary}")
        for s in profile.sections:
            if FORM_SECTIONS.search(s.title):
                out.append(f"## {s.title}\n{s.body.strip()}")
    else:
        path = files.root() / ".claude/skills/job-application-assistant/01-candidate-profile.md"
        if path.is_file():
            out.append(path.read_text(encoding="utf-8", errors="replace"))
    text = "\n".join(x for x in out if x and not x.endswith(": "))
    return text[:FACTS_LIMIT]


def _value_lines(fields: list[dict]) -> list[str]:
    lines = []
    for f in fields:
        label = (f.get("label") or f.get("name") or "?")[:120]
        if f.get("kind") == "file":
            if f.get("value"):
                lines.append(f"- [file] {label}: upload {f['value']}" + (" (already attached)" if f.get("filled") else ""))
            continue
        if f.get("value"):
            state = "already filled" if f.get("filled") else "to fill"
            lines.append(f"- {label}: {f['value'][:600]} ({state})")
        elif f.get("source") in ("sensitive", "consent", "manual") or f.get("required"):
            lines.append(f"- {label}: (no value: {f.get('note') or 'leave for the candidate'})")
    return lines


def application(company: str, role: str, url: str, fields: list[dict], kit: list[dict], cv: str | None, cover: str | None,
                backend: str, auto_submit: bool, accept_consent: bool, reason: str) -> str:
    """The brief for finishing (or doing) one application."""
    if backend == "agent":
        start = (f"JobPilot's code already opened the application in the browser you are attached to, on the tab whose URL is\n"
                 f"{url}\nSelect that tab (list tabs; do not open a new one) and continue from where it is.")
    else:
        start = (f"Open {url} in a new tab of the candidate's browser. If the site shows an 'Apply' / 'Easy Apply' button, use it. "
                 "If applying sends you to another site (the company's careers page or an ATS), do not continue there: report "
                 "status external with that URL.")
    submit = ("When every required field is answered, submit the application and wait for the confirmation; report status "
              "submitted with the confirmation text. If you cannot see a confirmation, report ready."
              if auto_submit else
              "Fill everything you can, go through every step up to the final review, and STOP before the final submit "
              "button: report status ready.")
    consent = ("You may tick checkboxes that accept the privacy policy or terms only when the form marks them as required."
               if accept_consent else "Do not tick privacy, terms or consent checkboxes: list them in pending.")
    docs = [f"CV: {cv}" if cv else "CV: (none: if a CV is mandatory, report needs_human)"]
    if cover:
        docs.append(f"Cover letter: {cover}")
    parts = [
        f"TASK: apply to «{role}» at {company}.",
        f"Why you are needed: {reason}",
        start,
        "Documents (absolute paths for file uploads):\n" + "\n".join(docs),
    ]
    values = _value_lines(fields)
    if values:
        parts.append("Values JobPilot already decided for the fields it read (use them as they are):\n" + "\n".join(values))
    answers = [f"- {a['label']}: {a['value']}" for a in kit if a.get("value")]
    if answers:
        parts.append("Prepared answers for common questions (adapt the length to the field, keep the facts):\n" + "\n".join(answers))
    parts += [
        f"Candidate facts (the only source for anything else, e.g. years with a skill = sum of the roles that used it):\n{facts()}",
        consent,
        submit,
    ]
    return "\n\n".join(parts)


def linkedin_changes(profile_url: str, changes: list[dict]) -> str:
    """The brief for applying the LinkedIn plan's changes on the candidate's profile."""
    items = []
    for i, c in changes:
        where = c["area"] + (f" ({c['target']})" if c.get("target") else "")
        if c["action"] == "remove":
            items.append(f"{i}. [{where}] REMOVE this content:\n{c.get('current', '')}")
        else:
            verb = "ADD" if c["action"] == "add" else "REPLACE the current text with"
            items.append(f"{i}. [{where}] {verb}:\n{c['proposed']}")
    return "\n\n".join([
        f"TASK: update the candidate's own LinkedIn profile ({profile_url or 'open linkedin.com/in/me'}) with the numbered "
        "changes below, exactly as written. Use the profile's edit (pencil) controls; for the headline, the intro form; for "
        "experience, the entry whose company or title matches the target. Save each change before the next one.",
        "Only these changes. Do not touch anything else: no posts, no 'share with network' notifications (turn that toggle "
        "off when the form offers it), no messages, no connections, no settings. If an edit screen differs from what you "
        "expect or LinkedIn asks to verify the account, stop with needs_human.",
        "Changes:\n\n" + "\n\n".join(items),
        "Report status done with one entry in `results` per change number: applied, skipped (already as proposed) or "
        "failed (with the reason in note).",
    ])

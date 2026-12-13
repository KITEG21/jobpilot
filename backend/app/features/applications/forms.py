"""Application forms: find the form, read its fields, decide what JobPilot may fill, and fill it.

JobPilot fills what it can ground (contact data, documents, AI answers following 08-application-forms.md)
and leaves the rest to the candidate: demographic/EEO questions, consent checkboxes, CAPTCHAs and the
final submit are always theirs.
"""

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import Frame, Page

from app.workspace import files

# --- ATS ---


def detect_ats(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    for needle, ats in (
        ("greenhouse.io", "greenhouse"), ("lever.co", "lever"), ("ashbyhq.com", "ashby"), ("workable.com", "workable"),
        ("gupy.io", "gupy"), ("linkedin.com", "linkedin"), ("smartrecruiters.com", "smartrecruiters"),
        ("myworkdayjobs.com", "workday"), ("bamboohr.com", "bamboohr"), ("recruitee.com", "recruitee"),
        ("teamtailor.com", "teamtailor"), ("jobvite.com", "jobvite"), ("breezy.hr", "breezy"), ("personio.", "personio"),
    ):
        if needle in host:
            return ats
    return "generic"


# A single posting on an ATS (not the company's board): where the real form lives, and rarely behind
# the bot checks that company sites and aggregators put in front of their pages
ATS_JOB = re.compile(
    r"^https?://(?:"
    r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_app\?\S*\bfor=|[\w-]+/jobs/\d+)"
    r"|jobs(?:\.eu)?\.lever\.co/[\w.-]+/[0-9a-f]{8}-[0-9a-f-]{27}"
    r"|jobs\.ashbyhq\.com/[\w.%-]+/[0-9a-f]{8}-[0-9a-f-]{27}"
    r"|apply\.workable\.com/[\w-]+/j/[0-9a-z]+"
    r"|jobs\.smartrecruiters\.com/[\w-]+/\d+"
    r"|[\w-]+\.recruitee\.com/o/[\w-]+"
    r"|[\w-]+\.bamboohr\.com/(?:careers|jobs)/(?:view\.php\?id=)?\d+"
    r"|[\w-]+\.wd\d+\.myworkdayjobs\.com/\S*/job/\S+"
    r"|[\w-]+\.gupy\.io/jobs/\d+"
    r"|[\w-]+\.teamtailor\.com/jobs/\d+"
    r"|jobs\.jobvite\.com/[\w-]+/job/\w+"
    r"|[\w-]+\.breezy\.hr/p/[\w-]+"
    r"|[\w-]+\.jobs\.personio\.(?:de|com)/job/\d+"
    r")",
    re.I,
)


def is_ats_job(url: str) -> bool:
    return bool(ATS_JOB.match(url or ""))


def apply_url(url: str) -> str:
    """The page with the form: Lever and Ashby put it on a sub-path of the posting."""
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    ats = detect_ats(url)
    if ats == "lever" and not path.endswith("/apply"):
        path += "/apply"
    elif ats == "ashby" and not path.endswith("/application"):
        path += "/application"
    elif ats == "workable" and "/j/" in path and not path.endswith("/apply"):
        path += "/apply"
    else:
        return url
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


# --- candidate data (CLAUDE.md "Identity") ---


@dataclass
class Candidate:
    full_name: str = ""
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    website: str = ""
    location: str = ""


def candidate() -> Candidate:
    path = files.root() / "CLAUDE.md"
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    c = Candidate()
    if m := re.search(r"\*\*Name:\*\*\s*(.+)", text):
        c.full_name = m.group(1).strip()
        parts = c.full_name.split()
        # Hispanic names often carry two surnames: "Gabriel Esteban | Rodríguez Delgado"
        split = len(parts) - 2 if len(parts) >= 4 else len(parts) - 1
        c.first_name, c.last_name = " ".join(parts[:split]), " ".join(parts[split:])
    if m := re.search(r"\*\*Location:\*\*\s*([^(\n]+)", text):
        c.location = m.group(1).strip().rstrip(",")
    contact = (m.group(1) if (m := re.search(r"\*\*Contact:\*\*\s*(.+)", text)) else "")
    if m := re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", contact):
        c.email = m.group(0)
    if m := re.search(r"\+?\d[\d\s().-]{7,}\d", contact):
        c.phone = m.group(0).strip()
    for piece in (p.strip() for p in contact.split("·")):
        url = piece if piece.startswith("http") else f"https://{piece}"
        if "linkedin.com" in piece:
            c.linkedin = url.rstrip("/")
        elif "github.com" in piece:
            c.github = url.rstrip("/")
        elif re.match(r"^(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?$", piece) and "@" not in piece:
            c.website = url.rstrip("/")
    return c


# --- fields ---


@dataclass
class Field:
    id: str
    frame: int
    kind: str  # text, email, tel, url, number, date, textarea, select, radio, checkbox, file
    label: str
    name: str = ""
    required: bool = False
    options: list[str] = field(default_factory=list)
    maxlength: int | None = None
    current: str = ""
    # Decided by JobPilot
    value: str = ""
    # contact | document | ai | edited (by the candidate in the UI) | manual (left to the candidate) |
    # sensitive | consent | policy (allowed by the candidate's automation settings) | unknown
    source: str = ""
    note: str = ""
    filled: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


EXTRACT_JS = r"""
(prefix) => {
  const out = [];
  let n = 0;
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim().slice(0, 300);
  const visible = (el) => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none" && (r.width > 0 || r.height > 0);
  };
  const textAround = (el) => {
    let p = el.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      const t = clean([...p.childNodes].filter((c) => !(c === el || (c.contains && c.contains(el))))
        .map((c) => (c.nodeType === 3 ? c.textContent : (c.matches && c.matches("input,select,textarea") ? "" : c.innerText || ""))).join(" "));
      if (t) return t;
    }
    return "";
  };
  const labelOf = (el) => {
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l && clean(l.innerText)) return clean(l.innerText);
    }
    if (el.getAttribute("aria-label")) return clean(el.getAttribute("aria-label"));
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const t = clean(by.split(" ").map((i) => document.getElementById(i)?.innerText || "").join(" "));
      if (t) return t;
    }
    const wrap = el.closest("label");
    if (wrap && clean(wrap.innerText)) return clean(wrap.innerText);
    return textAround(el) || clean(el.placeholder) || clean(el.name);
  };
  const groupLabel = (el) => {
    const fs = el.closest("fieldset");
    if (fs && fs.querySelector("legend")) return clean(fs.querySelector("legend").innerText);
    const group = el.closest("[role=radiogroup],[role=group]");
    if (group && group.getAttribute("aria-label")) return clean(group.getAttribute("aria-label"));
    let p = el.closest("label")?.parentElement || el.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      if (p.querySelectorAll(`input[type=radio][name="${CSS.escape(el.name)}"]`).length > 1) {
        const prev = p.previousElementSibling;
        const own = [...p.childNodes].filter((c) => c.nodeType === 3 || (c.matches && c.matches("legend,label:not(:has(input)),span,p,div:not(:has(input))")));
        const t = clean(own.map((c) => c.textContent).join(" ")) || clean(prev?.innerText);
        if (t) return t;
      }
    }
    return clean(el.name);
  };
  const doneRadios = new Set();
  for (const el of document.querySelectorAll("input, textarea, select")) {
    const tag = el.tagName.toLowerCase();
    const type = (tag === "input" ? (el.type || "text") : tag).toLowerCase();
    if (["hidden", "submit", "button", "image", "reset", "search"].includes(type) || el.disabled || el.readOnly) continue;
    if (type !== "file" && !visible(el)) continue;
    if (type === "radio") {
      if (!el.name || doneRadios.has(el.name)) continue;
      doneRadios.add(el.name);
      const group = [...document.querySelectorAll(`input[type=radio][name="${CSS.escape(el.name)}"]`)];
      const id = `${prefix}${n++}`;
      group.forEach((g, i) => g.setAttribute("data-jobpilot-id", `${id}-${i}`));
      const checked = group.find((g) => g.checked);
      out.push({ id, kind: "radio", label: groupLabel(el), name: el.name, required: group.some((g) => g.required),
        options: group.map((g) => labelOf(g) || g.value), maxlength: null, current: checked ? (labelOf(checked) || checked.value) : "" });
      continue;
    }
    const id = `${prefix}${n++}`;
    el.setAttribute("data-jobpilot-id", id);
    out.push({
      id, kind: type === "select-one" || type === "select-multiple" || tag === "select" ? "select" : type,
      label: labelOf(el), name: el.name || el.id || "",
      required: el.required || el.getAttribute("aria-required") === "true",
      options: tag === "select" ? [...el.options].map((o) => clean(o.text)).filter((t) => t && !/^(select|seleccione|selecione|choose|--)/i.test(t)) : [],
      maxlength: el.maxLength > 0 ? el.maxLength : null,
      current: type === "checkbox" ? (el.checked ? "true" : "")
        : type === "file" ? (el.files?.length ? el.files[0].name : "")
        : tag === "select" ? (el.selectedIndex < 0 || !el.options[el.selectedIndex].value.trim() || /^(select|seleccione|selecione|choose|--)/i.test(el.options[el.selectedIndex].text.trim()) ? "" : clean(el.options[el.selectedIndex].text))
        : (el.value || ""),
    });
  }
  return out;
}
"""

# Widgets the candidate must solve. page.frames includes frames inside shadow roots (Cloudflare's
# Turnstile lives in a closed one), which querySelectorAll cannot see.
CAPTCHA_HOSTS = re.compile(
    r"challenges\.cloudflare\.com|hcaptcha\.com|/recaptcha/|recaptcha\.net|captcha-delivery\.com|"
    r"arkoselabs\.com|funcaptcha\.com|geo\.captcha|px-cloud\.net|perimeterx",
    re.I,
)
CAPTCHA_DOM_JS = """() => [...document.querySelectorAll('.cf-turnstile, .h-captcha, .g-recaptcha:not([data-size=invisible])')]
  .some((el) => { const r = el.getBoundingClientRect(); return r.width > 30 && r.height > 30; })"""


def captcha_visible(page: Page) -> bool:
    """A CAPTCHA the candidate has to solve; invisible reCAPTCHA v3 badges do not count."""
    for frame in page.frames:
        if frame is page.main_frame or not CAPTCHA_HOSTS.search(frame.url) or "size=invisible" in frame.url:
            continue
        try:
            box = frame.frame_element().bounding_box()
        except Exception:  # noqa: BLE001 - detached while we looked
            continue
        if box and box["width"] >= 40 and box["height"] >= 40:
            return True
    for frame in _frames(page):
        try:
            if frame.evaluate(CAPTCHA_DOM_JS):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def title_parts(title: str) -> tuple[str, str]:
    """(role, company) from a page title like "Senior Dev - Acme" or "Job Application for X at Y"."""
    title = re.sub(r"^(job application for|apply( now)?( for)?|application:?)\s+", "", title.strip(), flags=re.I)
    for sep in (" at ", " - ", " | ", " – ", " — ", " @ "):
        if sep in title:
            role, company = title.split(sep, 1)
            return role.strip(), re.split(r" [-|–—] ", company)[0].strip()
    return title, ""


def _frames(page: Page) -> list[Frame]:
    return [page.main_frame, *[f for f in page.frames if f is not page.main_frame and f.url.startswith("http")]]


def extract_fields(page: Page) -> tuple[list[Field], bool]:
    """(fields across the page and its iframes, captcha present)."""
    fields: list[Field] = []
    for index, frame in enumerate(_frames(page)):
        try:
            raw = frame.evaluate(EXTRACT_JS, f"jp{index}_")
        except Exception:  # noqa: BLE001 - cross-origin or detached frames are skipped
            continue
        for r in raw:
            fields.append(Field(id=r["id"], frame=index, kind=r["kind"], label=r["label"] or r["name"], name=r["name"],
                                required=bool(r["required"]), options=r["options"] or [], maxlength=r["maxlength"],
                                current=r["current"] or ""))
    return fields, captcha_visible(page)


# --- what JobPilot may fill ---

SENSITIVE = re.compile(
    r"gender|g[eé]nero|sex\b|sexual|pronoun|race|raza|ra[cç]a|ethnic|etnia|veteran|disab|discapacidad|defici[eê]ncia|"
    r"religio|date of birth|fecha de nacimiento|data de nascimento|age\b|edad|idade|marital|estado civil|nationality|"
    r"citizenship|social security|ssn|cpf|rg\b|passport|pasaporte|passaporte|dni\b|identidad|identity",
    re.I,
)
CONSENT = re.compile(r"agree|accept|consent|acepto|aceito|privacy|privacidad|privacidade|terms|t[eé]rminos|termos|gdpr|policy|pol[ií]tica", re.I)

CONTACT_RULES: list[tuple[str, re.Pattern]] = [
    ("first_name", re.compile(r"first.?name|given.?name|^nombre$|^nome$|primeiro nome|forename", re.I)),
    ("last_name", re.compile(r"last.?name|surname|family.?name|apellido|sobrenome", re.I)),
    ("full_name", re.compile(r"^(full )?name\b|nombre completo|nome completo|your name|^nombre y apellido", re.I)),
    ("email", re.compile(r"e-?mail|correo", re.I)),
    ("phone", re.compile(r"phone|tel[eé]fono|telefone|celular|mobile|whats ?app", re.I)),
    ("linkedin", re.compile(r"linked ?in", re.I)),
    ("github", re.compile(r"git ?hub", re.I)),
    ("website", re.compile(r"website|portfolio|portafolio|portf[oó]lio|personal (site|url)|blog", re.I)),
    ("location", re.compile(r"^location|current location|city|ciudad|cidade|where are you (based|located)|ubicaci[oó]n|localiza[cç][aã]o", re.I)),
]


def _contact_key(f: Field) -> str | None:
    if f.kind == "email":
        return "email"
    if f.kind == "tel":
        return "phone"
    text = f"{f.label} {f.name}".strip()
    for key, pattern in CONTACT_RULES:
        if pattern.search(f.label) or pattern.search(f.name.replace("_", " ")):
            return key
    return "website" if f.kind == "url" and not re.search(r"other|otro|outro", text, re.I) else None


def plan_fields(fields: list[Field], cand: Candidate, cv_pdf: Path | None, cover_pdf: Path | None) -> list[Field]:
    """Decide each field's value and source; fields left with source "unknown" go to the AI."""
    contact = asdict(cand)
    file_inputs = [f for f in fields if f.kind == "file"]
    for f in fields:
        text = f"{f.label} {f.name}"
        if f.kind == "file":
            is_cover = re.search(r"cover|carta|motivation|motiva", text, re.I)
            is_resume = re.search(r"resume|résumé|\bcv\b|curr[ií]cul", text, re.I)
            if is_cover and cover_pdf:
                f.value, f.source = str(cover_pdf), "document"
            elif (is_resume or f is file_inputs[0]) and cv_pdf and not is_cover:
                f.value, f.source = str(cv_pdf), "document"
            else:
                f.source, f.note = "manual", "Attach this file yourself"
            continue
        if f.kind == "password":
            f.source, f.note = "manual", "Password: type it yourself"
            continue
        if SENSITIVE.search(text):
            f.source, f.note = "sensitive", "Personal or demographic question: answer it yourself"
            continue
        if f.kind == "checkbox":
            if CONSENT.search(text):
                f.source, f.note = "consent", "Read and accept the terms yourself if you agree"
            else:
                f.source = "unknown"
            continue
        key = _contact_key(f)
        if key and contact.get(key):
            f.value, f.source = contact[key], "contact"
            continue
        f.source = "unknown"
    return fields


# --- filling ---


def _locator(page: Page, f: Field, suffix: str = ""):
    return _frames(page)[f.frame].locator(f'[data-jobpilot-id="{f.id}{suffix}"]')


def _match_option(options: list[str], value: str) -> int | None:
    low = value.strip().casefold()
    for i, o in enumerate(options):
        if o.strip().casefold() == low:
            return i
    for i, o in enumerate(options):
        if low and (low in o.casefold() or o.casefold() in low):
            return i
    return None


def fill_field(page: Page, f: Field) -> str | None:
    """Fill one field; returns an error message or None. Never touches sensitive/consent fields."""
    if not f.value or f.source in ("sensitive", "consent", "manual"):
        return None
    try:
        if f.kind == "file":
            _locator(page, f).set_input_files(f.value, timeout=10000)
        elif f.kind == "select":
            index = _match_option(f.options, f.value)
            if index is None:
                return f"'{f.value}' is not an option"
            _locator(page, f).select_option(label=f.options[index], timeout=10000)
        elif f.kind == "radio":
            index = _match_option(f.options, f.value)
            if index is None:
                return f"'{f.value}' is not an option"
            _locator(page, f, f"-{index}").check(timeout=10000, force=True)
        elif f.kind == "checkbox":
            target = _locator(page, f)
            if f.value.lower() in ("true", "yes", "sí", "si", "1"):
                target.check(timeout=10000, force=True)
            else:
                target.uncheck(timeout=10000, force=True)
        else:
            value = f.value[: f.maxlength] if f.maxlength else f.value
            _locator(page, f).fill(value, timeout=10000)
        f.filled = True
        return None
    except Exception as e:  # noqa: BLE001 - one stubborn widget must not stop the rest
        return str(e).splitlines()[0][:200]


SUBMIT_JS = r"""
() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const candidates = [...document.querySelectorAll('button, input[type=submit], [role=button]')].filter(visible);
  const text = (el) => (el.innerText || el.value || el.getAttribute('aria-label') || '').trim();
  const strong = candidates.find((el) => /^(submit|send|apply|enviar|postular|candidatar|aplicar)/i.test(text(el)) && !/linkedin|indeed|save|guardar/i.test(text(el)));
  const typed = candidates.find((el) => el.type === 'submit');
  const el = strong || typed;
  if (!el) return null;
  el.setAttribute('data-jobpilot-submit', '1');
  return text(el) || 'submit';
}
"""

CONFIRMATION = re.compile(
    r"thank you|thanks for applying|application (has been )?(received|submitted)|we('ve| have) received|"
    r"gracias|postulaci[oó]n (fue )?(recibida|enviada)|obrigad|candidatura (foi )?(recebida|enviada)",
    re.I,
)

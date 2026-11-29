"""Deterministic checks behind the optimizer: no AI, no network. Pure functions over text and API data.

- LinkedIn: parse the "Save to PDF" export into sections and score each one against a rule catalogue, weighted for
  a job search. Sections the export does not carry (Featured, photo and banner, recommendations) are scored only
  from the candidate's own answers, and are "not assessed" otherwise, never scored as zero. The method (section
  scorecard, severity penalties, goal weights, priority-ordered fixes) follows the LinkedIn Profile Optimizer skill
  by Amin Borghei (github.com/borghei/Claude-Skills, MIT + Commons Clause: no selling a product whose value derives
  substantially from it). This is an independent implementation, not a copy of its code.
- ATS: what an applicant tracking system can parse from a CV and which target keywords it finds
  (resume-ats-optimizer, github.com/Paramchoudhary/ResumeSkills, MIT).
- GitHub: four categories x 10 (profile README, metadata, pinned repos, activity), after jdevalk/skills'
  github-profile (MIT).
- Truth: numbers and skills in a rewrite that the master profile never states.
"""

import re
from datetime import UTC, datetime

# --- shared text helpers ---

WEAK_OPENERS = (
    "responsible for", "worked on", "helped", "assisted", "participated in", "handled", "duties included",
    "tasked with", "involved in", "supported", "in charge of", "was part of", "contributed to",
    "responsable de", "encargado de", "encargada de", "participé", "participe en", "ayudé", "apoyé", "colaboré",
    "responsável por", "participei", "auxiliei", "ajudei", "apoiei",
)
FILLER = (
    "passionate", "results-driven", "results-oriented", "thought leader", "visionary", "guru", "ninja", "rockstar",
    "dynamic", "seasoned", "proven track record", "detail-oriented", "go-getter", "synergy", "self-starter",
    "world-class", "team player", "hard-working", "hardworking",
    "apasionado", "apasionada", "proactivo", "proactiva", "orientado a resultados", "orientada a resultados",
    "apaixonado", "apaixonada", "proativo", "proativa", "focado em resultados",
)
GREETINGS = ("welcome", "hello", "hi ", "hi,", "hey", "thanks for visiting", "hola", "bienvenid", "olá", "ola,")
NEXT_STEP = ("email", "message me", "reach me", "get in touch", "contact", "@", "http", "escríbeme", "escribeme",
             "contáctame", "contactame", "contato", "fale comigo", "mande", "dm")


def has_term(text: str, term: str) -> bool:
    term = term.strip().lower()
    if not term:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text.lower()) is not None


def count_term(text: str, term: str) -> int:
    term = term.strip().lower()
    return len(re.findall(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text.lower())) if term else 0


def numbers(text: str) -> list[str]:
    """Numeric tokens, normalized: '1,200' and '1.200' -> '1200'; '3.5' stays."""
    out = []
    for tok in re.findall(r"\d+(?:[.,]\d+)*", text):
        out.append(re.sub(r"[.,](?=\d{3}\b)", "", tok).replace(",", "."))
    return out


def weak_opener(line: str) -> bool:
    lowered = line.strip().lower().lstrip("-*•· ")
    return any(lowered.startswith(o) for o in WEAK_OPENERS)


def filler(text: str) -> list[str]:
    return [f for f in FILLER if has_term(text, f)]


# --- LinkedIn ---

SEVERITY_PENALTY = {"high": 34, "medium": 17, "low": 8}
# A job search: recruiters read the work history and search by role terms (the skill's job_search weights)
WEIGHTS = {"headline": 15, "about": 15, "experience": 25, "skills": 15, "featured": 10, "visuals": 10, "credibility": 10}
LIMITS = {"headline": 220, "about": 2600, "about_preview": 260}

RULES: dict[str, tuple[str, str, str, str]] = {
    # id: (section, severity, problem, fix) - user-facing, Spanish like the rest of the UI
    "HL-1": ("headline", "high", "El titular está vacío", "Escribe uno: el puesto que buscas, para quién trabajas y una prueba."),
    "HL-2": ("headline", "high", "El titular es solo un cargo y una empresa",
             "Mantén el cargo como ancla y añade especialidad, dominio o una prueba (escala, resultado)."),
    "HL-3": ("headline", "medium", "Ninguno de tus términos objetivo aparece en el titular",
             "Pon uno o dos términos que buscan los reclutadores en la primera mitad."),
    "HL-4": ("headline", "low", "El titular usa poco del espacio disponible", "Añade un segundo bloque: especialidad, stack o resultado."),
    "HL-5": ("headline", "high", "El titular supera el límite de caracteres", "Recorta el bloque más débil."),
    "HL-6": ("headline", "medium", "El titular usa autodescripciones vacías", "Sustituye cada adjetivo por el hecho que intenta sugerir."),
    "HL-7": ("headline", "low", "El titular grita (mayúsculas o cadena de emojis)", "Usa mayúsculas normales y un solo separador."),
    "AB-1": ("about", "high", "El «Acerca de» está vacío", "Escríbelo en cinco movimientos: gancho, encaje, pruebas, método y siguiente paso."),
    "AB-2": ("about", "medium", "El «Acerca de» está en tercera persona", "Reescríbelo en primera persona."),
    "AB-3": ("about", "high", "La vista previa (antes de «ver más») no dice nada concreto",
             "Abre con un resultado, una cifra o el problema que resuelves; no con un saludo ni una biografía."),
    "AB-4": ("about", "medium", "El «Acerca de» es demasiado corto para aportar pruebas", "Añade encaje, pruebas y método: varios párrafos breves."),
    "AB-5": ("about", "high", "El «Acerca de» supera el límite de caracteres", "Recorta biografía primero; conserva las pruebas."),
    "AB-6": ("about", "medium", "El «Acerca de» afirma sin pruebas concretas", "Añade al menos dos datos: una cifra, una escala, un artefacto con nombre."),
    "AB-7": ("about", "low", "El «Acerca de» es un único bloque de texto", "Divídelo en párrafos cortos."),
    "AB-8": ("about", "medium", "El «Acerca de» termina sin siguiente paso", "Cierra con una acción: cómo contactarte y qué enviarte."),
    "AB-9": ("about", "medium", "El «Acerca de» usa autodescripciones vacías", "Quita cada adjetivo y comprueba si la frase sigue diciendo algo."),
    "AB-10": ("about", "low", "Faltan la mayoría de tus términos objetivo en el «Acerca de»",
              "Úsalos dentro de frases normales; no añadas una lista de palabras clave al final."),
    "EX-1": ("experience", "high", "No se encontró ninguna experiencia", "Añade al menos el puesto actual y el anterior."),
    "EX-2": ("experience", "high", "El puesto actual no tiene descripción", "Añade una línea de alcance y tres logros al puesto que más se lee."),
    "EX-3": ("experience", "medium", "Puestos anteriores sin descripción", "Da a cada puesto de los últimos diez años una línea de alcance y uno o dos logros."),
    "EX-4": ("experience", "medium", "Las viñetas describen tareas, no resultados",
             "Empieza por el verbo de lo que cambió; luego cuánto, en qué alcance y en cuánto tiempo."),
    "EX-5": ("experience", "medium", "Pocas viñetas tienen un resultado medible", "Al menos una de cada tres con cifra, escala o antes/después."),
    "SK-1": ("skills", "medium", "No hay aptitudes principales fijadas", "Fija tres aptitudes principales: son las únicas que ve la mayoría."),
    "SK-2": ("skills", "medium", "Las aptitudes principales no reflejan tus términos objetivo",
             "Cambia las tres principales por las que coinciden con lo que buscan para tus puestos."),
    "FT-1": ("featured", "high", "La sección Destacado está vacía", "Añade un proyecto o caso de estudio y una pieza que muestre criterio (post, charla)."),
    "FT-2": ("featured", "medium", "Destacado no incluye ningún proyecto o muestra de trabajo", "Añade un proyecto, repositorio o caso de estudio."),
    "VS-1": ("visuals", "high", "Sin foto de perfil", "Añade una foto reciente, bien iluminada, solo tú."),
    "VS-2": ("visuals", "medium", "El banner falta o es el de por defecto", "Cámbialo: el de por defecto parece un perfil sin terminar."),
    "VS-3": ("visuals", "low", "El banner no dice nada", "Pon una línea: qué haces o qué hacer a continuación."),
    "CR-1": ("credibility", "low", "La URL del perfil es la de por defecto", "Reclama una URL con tu nombre en la configuración del perfil público."),
    "CR-2": ("credibility", "medium", "Sin recomendaciones", "Pide dos a personas que vieron trabajo concreto, indicándoles el proyecto."),
    "CR-3": ("credibility", "low", "Ninguna recomendación reciente y concreta", "Pide una del trabajo actual que nombre un proyecto y un resultado."),
}

_HEADINGS = {
    "contact": ("contact", "contactar", "contato", "información de contacto"),
    "skills": ("top skills", "aptitudes principales", "principales competencias", "principais competências"),
    "languages": ("languages", "idiomas", "languages:"),
    "certifications": ("certifications", "licencias y certificaciones", "certificaciones", "certificações"),
    "honors": ("honors-awards", "reconocimientos y premios", "premios", "prêmios"),
    "publications": ("publications", "publicaciones", "publicações"),
    "summary": ("summary", "extracto", "resumen", "acerca de", "resumo", "sobre"),
    "experience": ("experience", "experiencia", "experiência"),
    "education": ("education", "educación", "formación académica", "formação acadêmica", "educação"),
}
_SIDEBAR = ("contact", "skills", "languages", "certifications", "honors", "publications")
_MONTH = (r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|ene|abr|ago|dic|fev|mai|set|out|dez|"
          r"january|february|march|april|june|july|august|september|october|november|december|enero|febrero|marzo|"
          r"abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|janeiro|fevereiro|março|maio|junho|"
          r"julho|setembro|outubro|novembro|dezembro)\.?")
_DATE_LINE = re.compile(rf"^(?:{_MONTH}\s+(?:de\s+)?)?\d{{4}}\s*[-–]\s*(?:(?:{_MONTH}\s+(?:de\s+)?)?\d{{4}}|present|presente|actualidad|"
                        rf"momento|atual|hoy)\b", re.I)
_PAGE = re.compile(r"^(?:page|página|pagina)\s+\d+\s+(?:of|de)\s+\d+$", re.I)


def _heading(line: str) -> str | None:
    lowered = line.strip().lower()
    return next((k for k, names in _HEADINGS.items() if lowered in names), None)


def parse_linkedin(text: str, name: str = "") -> dict:
    """Sections of a LinkedIn PDF export. Keys are present only when the section was found."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not _PAGE.match(ln.strip())]
    marks = [(i, h) for i, ln in enumerate(lines) if (h := _heading(ln))]
    out: dict = {}
    url = re.search(r"linkedin\.com/in/([A-Za-z0-9_%-]+)", text)
    if url:
        out["custom_url"] = url.group(1)

    def body(i: int) -> list[str]:
        nxt = next((j for j, _ in marks if j > i), len(lines))
        return lines[i + 1:nxt]

    first = {h: i for i, h in reversed(marks)}
    if "skills" in first:
        skills = body(first["skills"])
        # The sidebar ends where the name starts: keep at most the three pinned skills
        out["top_skills"] = [s for s in skills if not name or s.lower() != name.lower()][:3]
    main_start = first.get("summary", first.get("experience"))
    if main_start is not None:
        # Name, headline and location sit just before the first main section, after the sidebar
        before = lines[: main_start]
        sidebar_end = max((i for i, h in marks if h in _SIDEBAR and i < main_start), default=-1)
        head = before[sidebar_end + 1:]
        if name:
            at = next((i for i, ln in enumerate(head) if ln.lower() == name.lower()), None)
            head = head[at + 1:] if at is not None else head[-3:]
        else:
            head = head[-3:][1:] if len(head) >= 3 else head
        # The last line is the location; everything between the name and it is the (wrapped) headline
        if len(head) >= 2:
            out["headline"] = " ".join(head[:-1])
        elif head:
            out["headline"] = head[0]
    if "summary" in first:
        out["about"] = "\n".join(body(first["summary"]))
    if "experience" in first:
        exp = body(first["experience"])
        dates = [i for i, ln in enumerate(exp) if _DATE_LINE.match(ln)]
        roles = []
        for n, d in enumerate(dates):
            end = dates[n + 1] - 2 if n + 1 < len(dates) else len(exp)
            desc = exp[d + 1:max(d + 1, end)]
            # A short line right after the dates without a full stop is the location
            if desc and len(desc[0]) < 60 and not desc[0].endswith(".") and not desc[0].startswith(("-", "•")):
                desc = desc[1:]
            roles.append({"title": exp[d - 1] if d else "", "dates": exp[d], "current": bool(re.search(
                r"present|presente|actualidad|momento|atual|hoy", exp[d], re.I)), "lines": desc})
        out["experience"] = roles
    return out


def _hit(rule: str, evidence: str) -> dict:
    section, severity, problem, fix = RULES[rule]
    return {"id": rule, "section": section, "severity": severity, "problem": problem, "evidence": evidence, "fix": fix}


def _audit_headline(text: str, keywords: list[str]) -> list[dict]:
    text = text.strip()
    if not text:
        return [_hit("HL-1", "titular en blanco")]
    out = []
    if re.match(r"^[^|•·:–—]{2,50}\s(?:at|@|en|na|no)\s[^|•·:–—]{2,40}$", text, re.I) or len(text.split()) <= 4:
        out.append(_hit("HL-2", f"«{text}»"))
    if keywords and not any(has_term(text, k) for k in keywords):
        out.append(_hit("HL-3", "buscados: " + ", ".join(keywords[:8])))
    if len(text) > LIMITS["headline"]:
        out.append(_hit("HL-5", f"{len(text)} de {LIMITS['headline']} caracteres"))
    elif len(text) < 0.4 * LIMITS["headline"]:
        out.append(_hit("HL-4", f"{len(text)} de {LIMITS['headline']} caracteres"))
    if found := filler(text):
        out.append(_hit("HL-6", ", ".join(found)))
    letters = [c for c in text if c.isalpha()]
    emoji = sum(1 for c in text if 0x1F300 <= ord(c) <= 0x1FAFF or 0x2600 <= ord(c) <= 0x27BF)
    if (letters and sum(c.isupper() for c in letters) > 0.7 * len(letters)) or emoji > 2:
        out.append(_hit("HL-7", "mayoría en mayúsculas o más de dos emojis"))
    return out


def _audit_about(text: str, keywords: list[str], name: str) -> list[dict]:
    text = text.strip()
    if not text:
        return [_hit("AB-1", "sección en blanco")]
    out = []
    words = len(text.split())
    first = name.split(" ")[0] if name else ""
    third = re.search(r"\b(?:he|she|él|ella|ele)\s+(?:is|has|was|leads|works|es|tiene|lidera|é|tem)\b", text, re.I)
    named = first and re.search(rf"\b{re.escape(first)}\s+(?:is|has|was|es|tiene|é|tem)\b", text)
    # Spanish and Portuguese drop the pronoun, so a missing "I" only counts in English text
    english = len(re.findall(r"\b(?:the|and|with)\b", text, re.I)) >= 3
    no_first_person = english and not re.search(r"\b(?:I|I'm|I've|my|me)\b", text)
    if third or named or no_first_person:
        out.append(_hit("AB-2", "no se detecta primera persona"))
    preview = text[: LIMITS["about_preview"]]
    if preview.lower().startswith(GREETINGS) or not (numbers(preview) or any(has_term(preview, k) for k in keywords)):
        out.append(_hit("AB-3", f"«{preview[:90].strip()}…»"))
    if len(text) > LIMITS["about"]:
        out.append(_hit("AB-5", f"{len(text)} de {LIMITS['about']} caracteres"))
    if words < 80:
        out.append(_hit("AB-4", f"{words} palabras"))
    if len(numbers(text)) < 2:
        out.append(_hit("AB-6", f"{len(numbers(text))} datos numéricos"))
    # The PDF export loses blank lines; a long About on very few lines is one block
    if words > 100 and len([ln for ln in text.splitlines() if ln.strip()]) < 3:
        out.append(_hit("AB-7", f"{words} palabras en un bloque"))
    if not any(cue in text[-300:].lower() for cue in NEXT_STEP):
        out.append(_hit("AB-8", "el cierre no tiene contacto ni acción"))
    if found := filler(text):
        out.append(_hit("AB-9", ", ".join(found)))
    found_kw = [k for k in keywords if has_term(text, k)]
    if keywords and len(found_kw) < len(keywords) / 2:
        out.append(_hit("AB-10", f"{len(found_kw)} de {len(keywords)} términos"))
    return out


def _audit_experience(roles: list[dict]) -> list[dict]:
    if not roles:
        return [_hit("EX-1", "sin entradas")]
    out = []
    current = next((r for r in roles if r["current"]), roles[0])
    if not current["lines"]:
        out.append(_hit("EX-2", current["title"] or "puesto actual"))
    bare = [r for r in roles if r is not current and not r["lines"]]
    if bare:
        out.append(_hit("EX-3", f"{len(bare)} de {len(roles)}: " + ", ".join(r["title"] for r in bare[:4])))
    lines = [ln for r in roles for ln in r["lines"]]
    weak = [ln for ln in lines if weak_opener(ln)]
    if weak:
        out.append(_hit("EX-4", f"{len(weak)} de {len(lines)} líneas, p. ej. «{weak[0][:70]}»"))
    measured = sum(1 for ln in lines if numbers(ln))
    if lines and measured < len(lines) / 3:
        out.append(_hit("EX-5", f"{measured} de {len(lines)} líneas con cifra"))
    return out


def _audit_skills(top: list[str], keywords: list[str]) -> list[dict]:
    if not top:
        return [_hit("SK-1", "sin aptitudes principales en la exportación")]
    if keywords and not any(has_term(" | ".join(top), k) or any(has_term(k, s) for s in top) for k in keywords):
        return [_hit("SK-2", "principales: " + ", ".join(top))]
    return []


def score_linkedin(parsed: dict, answers: dict | None, keywords: list[str], name: str = "") -> dict:
    """Section scorecard and priority-ordered fixes. `answers` holds what the export cannot show (photo, banner,
    Featured, recommendations); a None answer leaves its section out of the score."""
    answers = answers or {}
    keywords = [k for k in keywords if k.strip()]
    found: dict[str, list[dict]] = {}
    if "headline" in parsed:
        found["headline"] = _audit_headline(parsed["headline"], keywords)
    if "about" in parsed:
        found["about"] = _audit_about(parsed["about"], keywords, name)
    elif "experience" in parsed or "headline" in parsed:
        # The export always prints Summary when the About has text
        found["about"] = [_hit("AB-1", "la exportación no tiene «Summary»")]
    if "experience" in parsed:
        found["experience"] = _audit_experience(parsed["experience"])
    if "top_skills" in parsed or "headline" in parsed:
        found["skills"] = _audit_skills(parsed.get("top_skills") or [], keywords)
    if answers.get("featured_count") is not None:
        if not answers["featured_count"]:
            found["featured"] = [_hit("FT-1", "0 elementos")]
        else:
            found["featured"] = [] if answers.get("featured_has_project") else [_hit("FT-2", "ninguno es un proyecto")]
    if answers.get("photo") is not None or answers.get("banner_custom") is not None:
        found["visuals"] = []
        if answers.get("photo") is False:
            found["visuals"].append(_hit("VS-1", "respuesta: sin foto"))
        if answers.get("banner_custom") is False:
            found["visuals"].append(_hit("VS-2", "respuesta: banner por defecto"))
        elif answers.get("banner_custom") and answers.get("banner_states_value") is False:
            found["visuals"].append(_hit("VS-3", "respuesta: banner sin mensaje"))
    if "custom_url" in parsed or answers.get("recommendations") is not None:
        found["credibility"] = []
        if re.search(r"-[0-9a-z]*\d[0-9a-z]{4,}$", parsed.get("custom_url") or "", re.I):
            found["credibility"].append(_hit("CR-1", parsed["custom_url"]))
        recs = answers.get("recommendations")
        if recs == 0:
            found["credibility"].append(_hit("CR-2", "0 recomendaciones"))
        elif recs and answers.get("recent_specific_recommendation") is False:
            found["credibility"].append(_hit("CR-3", f"{recs} recomendaciones, ninguna reciente y concreta"))
    scorecard, fixes = [], []
    for section, weight in WEIGHTS.items():
        if section not in found:
            continue
        hits = found[section]
        score = max(0, 100 - sum(SEVERITY_PENALTY[h["severity"]] for h in hits))
        scorecard.append({"section": section, "score": score, "weight": weight, "findings": len(hits),
                          "status": "pass" if score >= 80 else "needs_work" if score >= 50 else "fail"})
        fixes += [{**h, "priority": SEVERITY_PENALTY[h["severity"]] * weight} for h in hits]
    fixes.sort(key=lambda f: (-f["priority"], f["id"]))
    total = sum(s["weight"] for s in scorecard)
    return {
        "overall": round(sum(s["score"] * s["weight"] for s in scorecard) / total) if total else 0,
        "scorecard": scorecard,
        "fixes": fixes,
        "not_assessed": [s for s in WEIGHTS if s not in found],
        "keywords": keywords,
    }


def apply_linkedin_changes(parsed: dict, changes: list[dict]) -> dict:
    """The parsed profile with a plan's replacements applied, to score the "after" state."""
    after = {**parsed, "experience": [dict(r) for r in parsed.get("experience", [])]}
    for c in changes:
        if c.get("action") == "remove" or not c.get("proposed"):
            continue
        if c["area"] == "headline":
            after["headline"] = c["proposed"]
        elif c["area"] == "about":
            after["about"] = c["proposed"]
        elif c["area"] == "skills":
            items = [s.strip() for s in re.split(r"[,\n·•|]", c["proposed"]) if s.strip()]
            after["top_skills"] = items[:3]
        elif c["area"] == "experience":
            target = (c.get("target") or "").lower()
            role = next((r for r in after["experience"] if target and (target in r["title"].lower() or r["title"].lower() in target)), None)
            lines = [ln.strip() for ln in c["proposed"].splitlines() if ln.strip()]
            if role is not None:
                role["lines"] = lines
            elif c["action"] == "add":
                after["experience"].append({"title": c.get("target") or "", "dates": "", "current": False, "lines": lines})
    return after


# --- ATS ---

SECTIONS = {
    "experience": ("experience", "work experience", "professional experience", "employment", "experiencia", "experiencia profesional",
                   "experiencia laboral", "experiência", "experiência profissional"),
    "education": ("education", "educación", "formación", "formación académica", "educação", "formação", "formação acadêmica"),
    "skills": ("skills", "technical skills", "core competencies", "competencies", "habilidades", "competencias",
               "aptitudes", "conocimientos", "competências", "habilidades técnicas"),
    "summary": ("summary", "professional summary", "profile", "about", "resumen", "perfil", "perfil profesional",
                "sobre mí", "resumo", "perfil profissional"),
}
_DATE_FORMATS = {
    "Mes AAAA": re.compile(rf"\b{_MONTH}\s+\d{{4}}\b", re.I),
    "MM/AAAA": re.compile(r"\b(?:0?[1-9]|1[0-2])/(?:19|20)\d{2}\b"),
    "AAAA-MM": re.compile(r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])\b"),
}


def _section_lines(text: str) -> dict[str, bool]:
    heads = {ln.strip().lower().rstrip(":") for ln in text.splitlines() if 0 < len(ln.strip()) < 40}
    return {k: any(h in heads for h in names) for k, names in SECTIONS.items()}


def keyword_match(text: str, keywords: list[str]) -> dict:
    rows = [{"term": k, "count": count_term(text, k)} for k in dict.fromkeys(k.strip() for k in keywords) if k]
    matched = sum(1 for r in rows if r["count"])
    return {"rows": rows, "matched": matched, "total": len(rows), "score": round(100 * matched / len(rows)) if rows else None}


def ats_report(text: str, source: str, keywords: list[str], pages: int | None = None) -> dict:
    """What an ATS parser finds in the CV. Each check: pass / warn / fail, with a detail."""
    checks = []

    def check(cid: str, status: str, label: str, detail: str = "") -> None:
        checks.append({"id": cid, "status": status, "label": label, "detail": detail})

    suffix = source.lower().rsplit(".", 1)[-1]
    if suffix in ("pdf", "docx"):
        check("format", "pass", "Formato que los ATS leen", suffix.upper())
    elif suffix == "tex":
        check("format", "warn", "Se analiza el .tex, no el PDF", "Los ATS reciben el PDF compilado; analiza ese si lo tienes")
    else:
        check("format", "warn", "Formato poco habitual para un CV", suffix)
    check("text", "pass" if len(text) > 800 else "fail", "Texto extraíble", f"{len(text)} caracteres")
    private = sum(1 for c in text if 0xE000 <= ord(c) <= 0xF8FF)
    check("glyphs", "pass" if private < 3 else "warn", "Sin iconos de fuente",
          f"{private} glifos de iconos (los ATS los leen como basura)" if private >= 3 else "")
    found = _section_lines(text)
    missing = [k for k, ok in found.items() if not ok]
    labels = {"experience": "Experiencia", "education": "Formación", "skills": "Habilidades", "summary": "Resumen"}
    check("sections", "pass" if not missing else "warn" if missing == ["summary"] else "fail", "Secciones reconocibles",
          "faltan o tienen un nombre no estándar: " + ", ".join(labels[m] for m in missing) if missing else "")
    contact = {
        "email": bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)),
        "teléfono": bool(re.search(r"\+?\d[\d\s().-]{7,}\d", text)),
        "LinkedIn": "linkedin.com/in/" in text.lower() or bool(re.search(r"\blinkedin\b", text, re.I)),
        "GitHub": "github.com/" in text.lower() or bool(re.search(r"\bgithub\b", text, re.I)),
    }
    lacking = [k for k, ok in contact.items() if not ok]
    check("contact", "pass" if not lacking else "fail" if "email" in lacking else "warn", "Contacto en el cuerpo",
          "falta: " + ", ".join(lacking) if lacking else "")
    formats = [name for name, rx in _DATE_FORMATS.items() if rx.search(text)]
    check("dates", "pass" if len(formats) <= 1 else "warn", "Fechas en un único formato", ", ".join(formats))
    words = len(text.split())
    if pages is not None:
        check("length", "pass" if pages <= 2 else "warn", "Longitud", f"{pages} páginas, {words} palabras")
    else:
        check("length", "pass" if 300 <= words <= 1100 else "warn", "Longitud", f"{words} palabras")
    bullets = [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 30 and re.match(r"^[-•*·▪◦]|^\d+\.", ln.strip())]
    if not bullets:
        bullets = [ln.strip() for ln in text.splitlines() if len(ln.strip().split()) >= 8]
    weak = [b for b in bullets if weak_opener(b)]
    check("verbs", "pass" if len(weak) <= max(1, len(bullets) // 10) else "warn", "Viñetas con verbo de logro",
          f"{len(weak)} de {len(bullets)} empiezan con tareas, p. ej. «{weak[0][:60]}»" if weak else "")
    measured = sum(1 for b in bullets if numbers(b))
    check("metrics", "pass" if bullets and measured >= len(bullets) / 3 else "warn", "Resultados medibles",
          f"{measured} de {len(bullets)} viñetas con cifra")
    kw = keyword_match(text, keywords)
    penalty = {"pass": 0, "warn": 6, "fail": 15}
    format_score = max(0, 100 - sum(penalty[c["status"]] for c in checks))
    overall = round(0.6 * format_score + 0.4 * kw["score"]) if kw["score"] is not None else format_score
    return {"source": source, "checks": checks, "keywords": kw, "format_score": format_score, "overall": overall}


# --- GitHub ---

def score_github(data: dict, now: datetime | None = None) -> dict:
    """Four categories x 10 from the API data importers.github_data() returns."""
    now = now or datetime.now(UTC)
    u, repos = data["user"], data["repos"]
    findings: list[dict] = []

    def miss(category: str, problem: str, fix: str, severity: str = "medium") -> None:
        findings.append({"category": category, "problem": problem, "fix": fix, "severity": severity})

    readme = data.get("profile_readme") or ""
    r_score = 0
    if not readme:
        miss("readme", "No tienes README de perfil", f"Crea el repositorio {u.get('login')}/{u.get('login')} con un README.md", "high")
    else:
        r_score += 4
        words = len(re.sub(r"<[^>]+>|!\[[^\]]*\]\([^)]*\)", " ", readme).split())
        if 400 <= words <= 800:
            r_score += 3
        elif 200 <= words <= 2000:
            r_score += 2
            miss("readme", f"El README tiene {words} palabras", "Apunta a 400-800: se lee en diez segundos", "low")
        else:
            miss("readme", f"El README tiene {words} palabras", "Demasiado " + ("corto" if words < 200 else "largo") + ": apunta a 400-800")
        if len(re.findall(r"(?m)^#{1,3}\s", readme)) >= 2:
            r_score += 1
        else:
            miss("readme", "El README no tiene secciones", "Estructura: quién eres → en qué trabajas → stack → proyectos → contacto", "low")
        if re.search(r"https?://", readme):
            r_score += 1
        else:
            miss("readme", "El README no enlaza nada", "Enlaza tu portafolio, LinkedIn y tus proyectos destacados", "low")
        if "is a ✨ _special_ ✨ repository" in readme or "Hi there" in readme[:80]:
            miss("readme", "El README conserva la plantilla de GitHub", "Sustitúyela por contenido tuyo", "medium")
        else:
            r_score += 1

    m_score = 0
    bio = (u.get("bio") or "").strip()
    if u.get("name"):
        m_score += 1
    else:
        miss("metadata", "Sin nombre", "Pon tu nombre real", "medium")
    if bio and len(bio) <= 160:
        m_score += 3
    else:
        miss("metadata", "Bio vacía" if not bio else "Bio demasiado larga", "Rol + stack principal + rasgo distintivo, hasta 160 caracteres", "high")
    for field, label, points in (("company", "empresa", 1), ("location", "ubicación", 1), ("blog", "web", 2)):
        if u.get(field):
            m_score += points
        else:
            miss("metadata", f"Sin {label}", f"Rellena el campo {label} del perfil", "low" if points == 1 else "medium")
    if any("linkedin.com" in (s.get("url") or "") for s in data.get("social") or []) or u.get("twitter_username"):
        m_score += 2
    else:
        miss("metadata", "No enlazas LinkedIn", "Añádelo en «Social accounts»: los perfiles se avalan entre sí", "medium")

    by_name = {r["name"]: r for r in repos}
    pinned = data.get("pinned")
    shown = [by_name[n] for n in (pinned or []) if n in by_name] if pinned is not None else repos[:6]
    p_score = 0
    if pinned is not None:
        p_score += round(4 * min(len(pinned), 6) / 6)
        if len(pinned) < 6:
            miss("pinned", f"{len(pinned)} de 6 repositorios fijados", "Fija seis: tus mejores proyectos para tus puestos objetivo",
                 "high" if not pinned else "medium")
    else:
        p_score += 2
        miss("pinned", "No se pueden leer los repos fijados", "Añade GITHUB_TOKEN a .env para comprobarlos (se evalúan tus 6 repos principales)", "low")
    if shown:
        described = sum(1 for r in shown if r.get("description"))
        documented = sum(1 for r in shown if (data.get("readmes") or {}).get(r["name"]))
        p_score += round(3 * described / len(shown)) + round(3 * documented / len(shown))
        if described < len(shown):
            miss("pinned", f"{len(shown) - described} repos destacados sin descripción", "Escribe una línea: qué hace y con qué", "medium")
        if documented < len(shown):
            miss("pinned", f"{len(shown) - documented} repos destacados sin README", "Qué hace, stack, cómo ejecutarlo, captura o demo", "medium")

    a_score = 0
    recent = [r for r in repos if r.get("pushed_at") and (now - datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00"))).days <= 90]
    a_score += 5 if len(recent) >= 3 else 3 if recent else 0
    if len(recent) < 3:
        miss("activity", f"{len(recent)} repos con actividad en 90 días", "Activa «Include private contributions» o retoma un proyecto", "low")
    if len(repos) >= 6:
        a_score += 2
    top = repos[:6]
    if top and sum(1 for r in top if r.get("topics")) >= len(top) / 2:
        a_score += 2
    else:
        miss("activity", "Tus repos principales casi no tienen topics", "Añade 3-5 topics por repo (lenguaje, framework, dominio)", "low")
    if any(r.get("homepage") for r in top):
        a_score += 1
    else:
        miss("activity", "Ningún repo principal enlaza una demo", "Pon la URL de la demo en «homepage»", "low")
    scores = {"readme": min(10, r_score), "metadata": min(10, m_score), "pinned": min(10, p_score), "activity": min(10, a_score)}
    rank = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: rank[f["severity"]])
    return {"scores": scores, "total": sum(scores.values()), "findings": findings, "pinned_known": pinned is not None,
            "evaluated_repos": [r["name"] for r in shown]}


# --- truth ---

def unsupported(source: str, rewrite: str, skills: list[str] | None = None) -> list[str]:
    """Numbers (and listed skills) in `rewrite` that `source` never states: likely invented."""
    known = set(numbers(source))
    out = [f"La cifra «{n}» no aparece en tu perfil" for n in dict.fromkeys(numbers(rewrite)) if n not in known]
    lowered = source.lower()
    out += [f"«{s}» no aparece en tu perfil" for s in dict.fromkeys(skills or []) if s.strip() and s.strip().lower() not in lowered]
    return out

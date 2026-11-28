"""Gather the candidate's channels as text for the audit: CV, LinkedIn export, GitHub, portfolio.

Everything fetched from the web is third-party data: it goes through tools/posting_guard.py and
reaches the model wrapped as untrusted content.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from pypdf import PdfReader
from selectolax.lexbor import LexborHTMLParser

from app.core.config import settings
from app.core.errors import AppError
from app.features.sources.engine import USER_AGENT, robots_allows
from app.workspace import files

LIMITS = {"cv": 16000, "linkedin": 16000, "github": 14000, "portfolio": 12000}
DOC_SUFFIXES = (".pdf", ".tex", ".md", ".txt", ".docx")


@dataclass
class Channel:
    channel: str
    available: bool
    source: str = ""
    text: str = ""
    error: str | None = None
    meta: dict = field(default_factory=dict)
    raw: dict | None = field(default=None, repr=False)  # structured source data (GitHub API), never sent to the UI

    def preview(self) -> dict:
        return {
            "channel": self.channel, "available": self.available, "source": self.source, "chars": len(self.text),
            "excerpt": self.text[:600], "error": self.error, "meta": self.meta,
        }


# --- documents ---


def _pdf_text(path: Path) -> str:
    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _docx_text(path: Path) -> str:
    import zipfile

    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)


def _tex_text(text: str) -> str:
    """Rough LaTeX -> text: enough for reading a CV, not for typesetting."""
    text = re.sub(r"(?m)%.*$", "", text)
    text = re.sub(r"\\(documentclass|usepackage|newcommand|renewcommand|definecolor|geometry|setlength)\b[^\n]*", "", text)
    text = re.sub(r"\\(textbf|textit|emph|href\{[^}]*\})\{([^}]*)\}", r"\2", text)
    text = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", text)
    text = text.replace("{", " ").replace("}", " ").replace("\\\\", "\n").replace("~", " ")
    return re.sub(r"[ \t]+", " ", text)


def read_document(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = _pdf_text(path)
    elif suffix == ".docx":
        text = _docx_text(path)
    elif suffix == ".tex":
        text = _tex_text(path.read_text(encoding="utf-8", errors="replace"))
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def list_documents() -> dict[str, list[str]]:
    """CV candidates (master .tex + documents/cv/) and LinkedIn exports (documents/linkedin/)."""
    root = files.root()

    def rel(paths):
        return [str(p.relative_to(root)).replace("\\", "/") for p in sorted(paths) if p.suffix.lower() in DOC_SUFFIXES]

    cv = rel((root / "documents" / "cv").glob("*")) if (root / "documents" / "cv").is_dir() else []
    if (root / "cv" / "main_example.tex").is_file():
        cv.insert(0, "cv/main_example.tex")
    linkedin = rel((root / "documents" / "linkedin").glob("*")) if (root / "documents" / "linkedin").is_dir() else []
    return {"cv": cv, "linkedin": linkedin}


def document_channel(channel: str, relative: str | None) -> Channel:
    if not relative:
        return Channel(channel, False, error="Sin archivo seleccionado")
    path = files.resolve_inside(relative)
    if not path.is_file():
        return Channel(channel, False, relative, error="Archivo no encontrado")
    try:
        text = read_document(path)
    except Exception as e:  # noqa: BLE001 - a broken PDF must not stop the other channels
        return Channel(channel, False, relative, error=f"No se pudo leer: {e}")
    if len(text) < 200:
        return Channel(channel, False, relative, error="El archivo casi no tiene texto (¿un PDF escaneado?)")
    return Channel(channel, True, relative, text[: LIMITS[channel]])


def save_linkedin_pdf(filename: str, data: bytes) -> str:
    """Store a LinkedIn "Save to PDF" export where /expand also looks (documents/linkedin/)."""
    if not data.startswith(b"%PDF"):
        raise AppError("El archivo no es un PDF", 422)
    if len(data) > 10 * 1024 * 1024:
        raise AppError("El PDF supera 10 MB", 413)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name) or "linkedin.pdf"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    target_dir = files.root() / "documents" / "linkedin"
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / name).write_bytes(data)
    return f"documents/linkedin/{name}"


# --- profile links (CLAUDE.md contact line) ---


def detect_links() -> dict[str, str | None]:
    text = ""
    for rel in ("CLAUDE.md", ".claude/skills/job-application-assistant/01-candidate-profile.md"):
        path = files.root() / rel
        if path.is_file():
            text += path.read_text(encoding="utf-8", errors="replace") + "\n"
    github = re.search(r"github\.com/([A-Za-z0-9-]{1,39})(?![A-Za-z0-9-])", text)
    linkedin = re.search(r"(linkedin\.com/in/[A-Za-z0-9_%-]+)", text)
    portfolio = None
    for m in re.finditer(r"(?<![@\w.])((?:https?://)?(?:www\.)?[a-z0-9-]+\.(?:me|dev|io|com|net|org|app|site|xyz|tech)(?:/[^\s)·,]*)?)", text):
        host = m.group(1).lower()
        if not any(x in host for x in ("github.com", "linkedin.com", "gmail.com", "google.com", "claude", "anthropic", ".md")):
            portfolio = m.group(1) if m.group(1).startswith("http") else f"https://{m.group(1)}"
            break
    return {
        "github": github.group(1) if github else None,
        "linkedin_url": f"https://www.{linkedin.group(1)}" if linkedin else None,
        "portfolio": portfolio,
    }


# --- GitHub ---


def _gh_client() -> httpx.Client:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return httpx.Client(base_url="https://api.github.com", headers=headers, timeout=20)


PINNED_QUERY = """query($login: String!) { user(login: $login) { pinnedItems(first: 6, types: REPOSITORY) { nodes {
  ... on Repository { name } } } } }"""


def github_data(username: str, top_readmes: int = 5) -> dict:
    """Profile, own repos (most starred / recent first), social accounts, the profile README, the top READMEs and,
    with GITHUB_TOKEN (GraphQL needs one), the pinned repos. Raises AppError with a user-facing message."""
    try:
        with _gh_client() as gh:
            user = gh.get(f"/users/{username}")
            if user.status_code == 404:
                raise AppError("Usuario de GitHub no encontrado", 404)
            if user.status_code == 403:
                raise AppError("Límite de la API de GitHub; añade GITHUB_TOKEN a .env", 429)
            user.raise_for_status()
            repos = gh.get(f"/users/{username}/repos", params={"per_page": 100, "sort": "pushed"}).json()
            repos = repos if isinstance(repos, list) else []
            own = [r for r in repos if isinstance(r, dict) and not r.get("fork")]
            ranked = sorted(own, key=lambda r: (r.get("stargazers_count", 0), r.get("pushed_at") or ""), reverse=True)
            social = gh.get(f"/users/{username}/social_accounts")
            pinned = None
            if settings.github_token:
                res = gh.post("/graphql", json={"query": PINNED_QUERY, "variables": {"login": username}})
                nodes = (((res.json().get("data") or {}).get("user") or {}).get("pinnedItems") or {}).get("nodes") if res.status_code == 200 else None
                pinned = [n["name"] for n in nodes if n] if nodes is not None else None

            def readme(full_name: str) -> str | None:
                res = gh.get(f"/repos/{full_name}/readme", headers={"Accept": "application/vnd.github.raw"})
                return res.text if res.status_code == 200 else None

            readme_names = list(dict.fromkeys([*(pinned or []), *(r["name"] for r in ranked[:top_readmes])]))
            by_name = {r["name"]: r for r in own}
            return {
                "user": user.json(),
                "repos": ranked,
                "forks": len(repos) - len(own),
                "social": [s for s in social.json() if isinstance(s, dict)] if social.status_code == 200 else [],
                "pinned": pinned,
                "profile_readme": readme(f"{username}/{username}"),
                "readmes": {n: readme(by_name[n]["full_name"]) for n in readme_names if n in by_name},
            }
    except httpx.HTTPError as e:
        raise AppError(f"No se pudo consultar GitHub: {e}", 502) from e


def github_channel(username: str | None, top_readmes: int = 5) -> Channel:
    if not username:
        return Channel("github", False, error="Sin usuario de GitHub")
    try:
        data = github_data(username, top_readmes)
    except AppError as e:
        return Channel("github", False, username, error=e.message)
    return Channel("github", True, f"https://github.com/{username}", github_text(data)[: LIMITS["github"]],
                   meta={"repos": len(data["repos"]), "has_profile_readme": bool(data["profile_readme"])}, raw=data)


def github_text(data: dict) -> str:
    u, own, profile_readme = data["user"], data["repos"], data["profile_readme"]
    username = u.get("login")
    languages: dict[str, int] = {}
    for r in own:
        if r.get("language"):
            languages[r["language"]] = languages.get(r["language"], 0) + 1
    lines = [
        f"GitHub user: {u.get('login')} · name: {u.get('name')} · bio: {(u.get('bio') or '').strip() or '(empty)'}",
        f"Company: {u.get('company') or '-'} · location: {u.get('location') or '-'} · blog: {u.get('blog') or '-'} · "
        f"followers: {u.get('followers')} · public repos: {u.get('public_repos')} ({data['forks']} forks)",
        "Social accounts: " + (", ".join(s.get("url", "") for s in data["social"]) or "-"),
        "Languages by repo count: " + ", ".join(f"{k} {v}" for k, v in sorted(languages.items(), key=lambda x: -x[1])),
        "Pinned repos: " + ((", ".join(data["pinned"]) or "(none)") if data["pinned"] is not None else "unknown (needs GITHUB_TOKEN)"),
        f"Profile README ({username}/{username}): " + ("present" if profile_readme else "MISSING"),
    ]
    if profile_readme:
        lines.append(profile_readme[:2500])
    lines.append("\nRepositories (own, not forks), most starred / recent first:")
    for r in own[:20]:
        lines.append(
            f"- {r['name']} [{r.get('language') or '-'}] ★{r.get('stargazers_count', 0)} · "
            f"pushed {str(r.get('pushed_at') or '')[:10]} · topics: {', '.join(r.get('topics') or []) or '-'} · "
            f"description: {r.get('description') or '(none)'} · homepage: {r.get('homepage') or '-'}"
        )
    for name, text in data["readmes"].items():
        lines.append(f"\n## README of {name}\n" + (text[:2500] if text else "(no README)"))
    return "\n".join(lines)


# --- portfolio ---

PROJECT_HINT = re.compile(r"(project|proyecto|work|portfolio|case|about|sobre)", re.I)


def _page_text(html: str) -> tuple[str, str, list[str]]:
    tree = LexborHTMLParser(html)
    for node in tree.css("script, style, noscript, svg"):
        node.decompose()
    title = tree.css_first("title")
    desc = tree.css_first('meta[name="description"]')
    head = f"Title: {title.text() if title else '-'} · description: {desc.attributes.get('content') if desc else '-'}"
    links = [a.attributes.get("href") or "" for a in tree.css("a[href]")]
    body = tree.body.text(separator="\n") if tree.body else ""
    return head, re.sub(r"\n\s*\n+", "\n", body).strip(), links


def portfolio_channel(url: str | None, max_pages: int = 4) -> Channel:
    if not url:
        return Channel("portfolio", False, error="Sin URL de portafolio")
    if urlsplit(url).scheme not in ("http", "https"):
        url = f"https://{url}"
    try:
        with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            if not robots_allows(url, client):
                return Channel("portfolio", False, url, error="robots.txt no permite leer el portafolio")
            res = client.get(url)
            if res.status_code >= 400:
                return Channel("portfolio", False, url, error=f"HTTP {res.status_code}")
            head, body, links = _page_text(res.text)
            parts = [f"# {url}\n{head}\n{body}"]
            if len(body) < 300:
                parts.append("(Very little text in the HTML: the site may render with JavaScript, which recruiters' "
                             "crawlers and ATS link previews may not see either.)")
            host = urlsplit(str(res.url)).netloc
            internal = []
            for href in links:
                full = urljoin(str(res.url), href).split("#")[0]
                if urlsplit(full).netloc == host and full.rstrip("/") != str(res.url).rstrip("/") and PROJECT_HINT.search(full):
                    if full not in internal:
                        internal.append(full)
            for page in internal[: max_pages - 1]:
                if not robots_allows(page, client):
                    continue
                sub = client.get(page)
                if sub.status_code < 400 and "html" in sub.headers.get("content-type", ""):
                    h, b, _ = _page_text(sub.text)
                    parts.append(f"# {page}\n{h}\n{b[:3000]}")
            external = sorted({urljoin(str(res.url), h) for h in links if h.startswith("http") and host not in h})[:25]
            parts.append("External links: " + ", ".join(external))
    except httpx.HTTPError as e:
        return Channel("portfolio", False, url, error=f"No se pudo leer el portafolio: {e}")
    text = "\n\n".join(parts)
    return Channel("portfolio", True, url, text[: LIMITS["portfolio"]], meta={"pages": 1 + min(len(internal), max_pages - 1)})

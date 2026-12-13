"""No-code job sources: one declarative config drives JSON APIs, RSS feeds and HTML pages.

Config (all kinds):
    url            request URL; may contain {query} and {location} (URL-encoded); without {query}
                   the feed is fetched once per run and filtered by the queries client-side
    format         "json" | "rss" | "html"
    items          JSON: dotted path to the result list ("" = the root); HTML: CSS selector per result
    fields         {title, company, url, location, posted_date, description} -> JSON dotted path,
                   RSS tag name, or HTML "css selector" / "selector@attr" (relative to the item)
    title_regex    optional, with named groups (?P<company>...) / (?P<title>...) applied to the title
    company        optional constant company name (company boards)
    skip_first     optional, results to drop at the start (e.g. RemoteOK's legal notice)
    remote_hint    optional, a field whose truthy value means remote (filters when the profile is remote-only)

Company boards (greenhouse / lever / ashby / workable) expand to that same config per company.
"""

import email.utils
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from defusedxml import ElementTree
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from app.core.errors import AppError

USER_AGENT = "JobPilot/0.1 (personal job search; low volume)"
MAX_BYTES = 8 * 1024 * 1024
MAX_ITEMS = 300
TIMEOUT = 30

ATS_KINDS = ("greenhouse", "lever", "ashby", "workable")
KINDS = ("json", "rss", "html", *ATS_KINDS)

ATS_TEMPLATES: dict[str, dict] = {
    "greenhouse": {
        "url": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
        "format": "json", "items": "jobs",
        "fields": {"title": "title", "url": "absolute_url", "location": "location.name", "posted_date": "first_published",
                   "company": "company_name"},
    },
    "lever": {
        "url": "https://api.lever.co/v0/postings/{slug}?mode=json",
        "format": "json", "items": "",
        "fields": {"title": "text", "url": "hostedUrl", "location": "categories.location", "posted_date": "createdAt",
                   "remote": "workplaceType"},
    },
    "ashby": {
        "url": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "format": "json", "items": "jobs",
        "fields": {"title": "title", "url": "jobUrl", "location": "location", "posted_date": "publishedAt", "remote": "isRemote"},
    },
    "workable": {
        "url": "https://apply.workable.com/api/v1/widget/accounts/{slug}",
        "format": "json", "items": "jobs",
        "fields": {"title": "title", "url": "url", "location": "country", "posted_date": "published_on", "remote": "telecommuting"},
    },
}


# --- value helpers ---


def dig(obj: Any, path: str) -> Any:
    if not path:
        return obj
    for part in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(part)
        elif isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        else:
            return None
    return obj


def to_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        parts = [to_text(v) for v in value]
        return ", ".join(p for p in parts if p) or None
    if isinstance(value, dict):
        return to_text(value.get("name") or value.get("location") or value.get("text"))
    text = " ".join(str(value).split())
    return text or None


def to_date(value: Any) -> str | None:
    """ISO date from unix seconds/ms, ISO strings or RFC 822 (RSS)."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        number = float(value)
        if number > 1e12:
            number /= 1000
        try:
            return datetime.fromtimestamp(number, UTC).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    try:
        return email.utils.parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError):
        return None


def strip_html(text: str | None, limit: int = 4000) -> str | None:
    if not text:
        return None
    if "<" in text:
        text = HTMLParser(text).text(separator=" ")
    return " ".join(text.split())[:limit] or None


# --- fetching ---

_robots_cache: dict[str, RobotFileParser | None] = {}


def robots_allows(url: str, client: httpx.Client) -> bool:
    """HTML pages honor robots.txt (APIs and feeds are published for programmatic use)."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        try:
            res = client.get(f"{base}/robots.txt")
            parser = RobotFileParser()
            parser.parse(res.text.splitlines() if res.status_code == 200 else [])
            _robots_cache[base] = parser
        except httpx.HTTPError:
            _robots_cache[base] = None
    parser = _robots_cache[base]
    return parser is None or parser.can_fetch(USER_AGENT, url)


def fetch(url: str, client: httpx.Client, check_robots: bool) -> str:
    if urlsplit(url).scheme not in ("http", "https"):
        raise AppError(f"Invalid URL: {url}", 422)
    if check_robots and not robots_allows(url, client):
        raise AppError(f"robots.txt no permite leer {url}", 403)
    try:
        with client.stream("GET", url) as res:
            if res.status_code >= 400:
                raise AppError(f"HTTP {res.status_code} en {url}", 502)
            chunks, size = [], 0
            for chunk in res.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise AppError(f"Respuesta demasiado grande en {url}", 502)
                chunks.append(chunk)
            return b"".join(chunks).decode(res.encoding or "utf-8", errors="replace")
    except httpx.HTTPError as e:
        raise AppError(f"No se pudo leer {url}: {e}", 502) from e


def new_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT})


# --- parsing ---


def parse_json(body: str, config: dict) -> list[dict]:
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        raise AppError("The source did not return JSON", 502) from e
    items = dig(data, config.get("items", ""))
    if not isinstance(items, list):
        raise AppError(f"There is no list at '{config.get('items') or '(root)'}'", 422)
    items = items[int(config.get("skip_first") or 0):][:MAX_ITEMS]
    fields = config.get("fields", {})
    return [{name: dig(item, path) for name, path in fields.items()} for item in items if isinstance(item, dict)]


def parse_rss(body: str, config: dict) -> list[dict]:
    try:
        root = ElementTree.fromstring(body.encode("utf-8"))
    except Exception as e:  # noqa: BLE001 - defusedxml raises several types for hostile XML
        raise AppError("The feed is not valid XML", 502) from e
    fields = config.get("fields") or {"title": "title", "url": "link", "posted_date": "pubDate", "description": "description"}
    out = []
    # RSS <item> or Atom <entry>, any namespace
    for item in [el for el in root.iter() if el.tag.rsplit("}", 1)[-1] in ("item", "entry")][:MAX_ITEMS]:
        children = {}
        for child in item:
            name = child.tag.rsplit("}", 1)[-1]
            value = child.text or child.get("href")
            if value and name not in children:
                children[name] = value.strip()
        out.append({name: children.get(tag) for name, tag in fields.items()})
    return out


def parse_html(body: str, config: dict, base_url: str) -> list[dict]:
    selector = config.get("items")
    if not selector:
        raise AppError("The CSS selector for each result (items) is missing", 422)
    tree = HTMLParser(body)
    out = []
    for node in tree.css(selector)[:MAX_ITEMS]:
        row = {}
        for name, spec in config.get("fields", {}).items():
            css, _, attr = spec.partition("@")
            target = node.css_first(css) if css else node
            if target is None:
                row[name] = None
            elif attr:
                value = target.attributes.get(attr)
                row[name] = urljoin(base_url, value) if attr in ("href", "src") and value else value
            else:
                row[name] = target.text(separator=" ")
        out.append(row)
    return out


def normalize(row: dict, config: dict, source_id: str) -> dict | None:
    title = to_text(row.get("title"))
    company = to_text(row.get("company")) or config.get("company")
    if title and config.get("title_regex"):
        match = re.match(config["title_regex"], title)
        if match:
            groups = match.groupdict()
            title = (groups.get("title") or title).strip()
            company = company or (groups.get("company") or "").strip() or None
    url = to_text(row.get("url"))
    if not (title and company and url and url.startswith("http")):
        return None
    remote = row.get("remote")
    return {
        "title": title,
        "company": company,
        "url": url,
        "location": to_text(row.get("location")),
        "posted_date": to_date(row.get("posted_date")),
        "deadline": None,
        "portal": source_id,
        "description": strip_html(to_text(row.get("description"))),
        "remote": None if remote is None else str(remote).lower() in ("true", "1", "remote", "yes"),
    }


def matches_any(job: dict, queries: list[str]) -> bool:
    """Client-side query filter for feeds without a search parameter: every word of some query
    appears in the title (descriptions mention every stack under the sun, so they are not searched)."""
    title = job["title"].casefold()
    for q in queries:
        words = [w for w in re.split(r"\s+", q.casefold()) if w]
        if words and all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", title) for w in words):
            return True
    return False


# --- running a source ---


def expand(kind: str, config: dict) -> list[dict]:
    """The concrete fetch configs of a source (a company board yields one per company)."""
    if kind in ATS_KINDS:
        companies = [c for c in config.get("companies", []) if c.get("slug")]
        if not companies:
            raise AppError("Add at least one company (ATS slug)", 422)
        out = []
        for c in companies:
            template = ATS_TEMPLATES[kind]
            out.append({
                **template,
                "url": template["url"].format(slug=quote(c["slug"].strip(), safe="")),
                "company": c.get("name") or c["slug"],
            })
        return out
    if kind not in ("json", "rss", "html"):
        raise AppError(f"Tipo de fuente desconocido: {kind}", 422)
    if not config.get("url"):
        raise AppError("The URL is missing", 422)
    return [{**config, "format": kind}]


def run(source_id: str, kind: str, config: dict, queries: list[str], location: str | None = None,
        remote_only: bool = False, client: httpx.Client | None = None) -> tuple[list[dict], list[str]]:
    """(jobs, errors). Templated URLs are fetched once per query; others once, filtered client-side."""
    own_client = client is None
    client = client or new_client()
    jobs: list[dict] = []
    errors: list[str] = []
    try:
        for cfg in expand(kind, config):
            templated = "{query}" in cfg["url"]
            for q in (queries if templated else [None]):
                url = cfg["url"].replace("{query}", quote(q or "")).replace("{location}", quote(location or ""))
                try:
                    body = fetch(url, client, check_robots=cfg["format"] == "html")
                    if cfg["format"] == "json":
                        rows = parse_json(body, cfg)
                    elif cfg["format"] == "rss":
                        rows = parse_rss(body, cfg)
                    else:
                        rows = parse_html(body, cfg, url)
                except AppError as e:
                    errors.append(e.message)
                    continue
                found = [j for j in (normalize(r, cfg, source_id) for r in rows) if j]
                if not templated and queries:
                    found = [j for j in found if matches_any(j, queries)]
                if remote_only:
                    # Only drop what the feed explicitly marks as not remote
                    found = [j for j in found if j["remote"] is not False]
                jobs.extend(found)
    finally:
        if own_client:
            client.close()
    return jobs, errors


def detect_board(url: str) -> dict | None:
    """A careers URL -> {kind, slug} for the company-board kinds."""
    parts = urlsplit(url if "://" in url else f"https://{url}")
    host, path = parts.netloc.lower(), [p for p in parts.path.split("/") if p]
    if "greenhouse.io" in host:
        slug = path[0] if path and path[0] not in ("v1", "embed") else dict(
            p.split("=", 1) for p in parts.query.split("&") if "=" in p).get("for")
        return {"kind": "greenhouse", "slug": slug} if slug else None
    if host == "jobs.lever.co" and path:
        return {"kind": "lever", "slug": path[0]}
    if host == "jobs.ashbyhq.com" and path:
        return {"kind": "ashby", "slug": path[0]}
    if host == "apply.workable.com" and path and path[0] != "j":
        return {"kind": "workable", "slug": path[0]}
    return None

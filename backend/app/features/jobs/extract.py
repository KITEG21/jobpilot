"""Reading a posting from its link, cheapest and most reliable source first; each step only fills what is still missing.

1. The ATS's public API for that one posting (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday): clean JSON,
   no JavaScript needed, so Workday and other script-only pages read like any other.
2. The page's HTML: schema.org JobPosting (description, salary, contract type and work mode included), else its main
   text without navigation and footers. A bot check (403/429/503) gets one retry with browser headers.
3. The workspace portal's CLI `detail` (LinkedIn and the installed portals), before rendering: it knows its site.
4. A headless browser render, only for pages that came back as an empty JavaScript shell or a bot check.
5. tools/fetch_page.py (curl with browser headers) when nothing above produced text.

The AI only fills what is left afterwards (intake.add), and robots.txt is honored for every HTML page.
"""

import html as htmlmod
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import parse_qs, quote, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser

from app.core.config import settings
from app.features.applications import forms
from app.features.ranking import service as ranking
from app.features.sources.engine import MAX_BYTES, USER_AGENT, robots_allows, to_date

log = logging.getLogger(__name__)

META_FIELDS = ("title", "company", "location", "posted_date", "deadline", "salary", "remote", "employment_type")
# Enough text to rank the posting; less and the page is a shell, a sign-in wall or a bot check
MIN_BODY = 200
# A page without JobPosting data and less main text than this was probably drawn by JavaScript
SHELL_TEXT = 500
TIMEOUT = 20
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass
class Extracted:
    title: str = ""
    company: str = ""
    location: str = ""
    posted_date: str | None = None
    deadline: str | None = None
    salary: str | None = None
    remote: str | None = None  # "remote" | "hybrid" | "onsite"
    employment_type: str | None = None
    text: str = ""
    # Weak guesses (an ATS account slug as the company): used only when nothing better turns up, the AI included
    hints: dict = field(default_factory=dict)
    via: list[str] = field(default_factory=list)
    error: str | None = None

    def fill(self, found: dict | None, via: str) -> None:
        if not found:
            return
        used = False
        for name in META_FIELDS:
            if not getattr(self, name) and found.get(name):
                value = found[name]
                if name == "company":
                    # Workday and some JSON-LD name the legal entity behind an accounting code: "2100 NVIDIA USA"
                    value = re.sub(r"^\d{3,}\s+", "", str(value)).strip()
                setattr(self, name, value)
                used = True
        if len(self.text) < MIN_BODY and len(found.get("text") or "") > len(self.text):
            self.text = found["text"]
            used = True
        self.hints = {**found.get("hints", {}), **self.hints}
        if used:
            self.via.append(via)

    def complete(self, want_text: bool = True) -> bool:
        return bool(self.title and self.company and (not want_text or len(self.text) >= MIN_BODY))

    def meta(self) -> dict:
        return {name: getattr(self, name) for name in META_FIELDS if getattr(self, name)}


# --- normalizing ---


def html_to_text(markup: str | None) -> str:
    """Readable text that keeps the posting's paragraphs and bullets (the ranking reads requirements line by line)."""
    if not markup:
        return ""
    if "<" not in markup and "&lt;" in markup:
        markup = htmlmod.unescape(markup)
    markup = re.sub(r"<li\b[^>]*>", "\n- ", markup, flags=re.IGNORECASE)
    markup = re.sub(r"<br\s*/?>|</(?:p|div|h[1-6]|tr|ul|ol|section|article|header|blockquote)>", "\n", markup, flags=re.IGNORECASE)
    text = LexborHTMLParser(f"<body>{markup}</body>").body.text(deep=True) if "<" in markup else markup
    lines = (" ".join(line.split()) for line in text.splitlines())
    # An empty bullet (an icon or an image in the <li>) leaves a lone dash
    lines = (line for line in lines if line != "-")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def work_mode(value) -> str | None:
    text = str(value or "").casefold().replace("-", "").replace("_", "").replace(" ", "")
    if value is True or text in ("remote", "telecommute", "fullyremote", "true"):
        return "remote"
    if text == "hybrid":
        return "hybrid"
    if text in ("onsite", "office", "inoffice", "inperson"):
        return "onsite"
    return None


EMPLOYMENT = {"fulltime": "Full-time", "full": "Full-time", "parttime": "Part-time", "part": "Part-time",
              "contractor": "Contract", "contract": "Contract", "temporary": "Temporary", "temp": "Temporary",
              "intern": "Internship", "internship": "Internship", "volunteer": "Volunteer", "permanent": "Full-time"}


def employment(value) -> str | None:
    if isinstance(value, list):
        return ", ".join(dict.fromkeys(e for v in value if (e := employment(v)))) or None
    if not value or not isinstance(value, str):
        return None
    return EMPLOYMENT.get(re.sub(r"[^a-z]", "", value.casefold()), " ".join(value.replace("_", " ").split()).capitalize())


def _amount(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:,.0f}" if number >= 1000 else f"{number:g}"


def salary_text(low, high, currency: str | None = None, unit: str | None = None) -> str | None:
    if low in (None, "", 0) and high in (None, "", 0):
        return None
    span = _amount(low) if high in (None, "", 0) or high == low else (
        _amount(high) if low in (None, "", 0) else f"{_amount(low)}–{_amount(high)}")
    unit = {"year": "year", "yearly": "year", "annual": "year", "peryear": "year", "month": "month", "monthly": "month",
            "permonth": "month", "hour": "hour", "hourly": "hour", "perhour": "hour", "week": "week", "day": "day",
            "daily": "day"}.get(re.sub(r"[^a-z]", "", (unit or "").casefold()), "")
    return " ".join(x for x in (span, currency or "") if x) + (f"/{unit}" if unit else "")


def _posted_ago(value: str | None) -> str | None:
    """Workday's "Posted Today" / "Posted 3 Days Ago" ("30+ Days Ago" is no date)."""
    text = (value or "").casefold()
    if "today" in text:
        return date.today().isoformat()
    if "yesterday" in text:
        return (date.today() - timedelta(days=1)).isoformat()
    match = re.search(r"(\d+) days? ago", text)
    return (date.today() - timedelta(days=int(match.group(1)))).isoformat() if match and "+" not in text else None


def _place(parts) -> str:
    return ", ".join(dict.fromkeys(p for p in parts if isinstance(p, str) and p.strip()))


# --- 1. ATS APIs, one posting each ---


def _get_json(client: httpx.Client, url: str):
    res = client.get(url)
    res.raise_for_status()
    return res.json()


def _greenhouse(client: httpx.Client, url: str) -> dict | None:
    parts = urlsplit(url)
    match = re.search(r"/([\w-]+)/jobs/(\d+)", parts.path)
    query = parse_qs(parts.query)
    slug, job_id = (match.groups() if match else ((query.get("for") or [""])[0], (query.get("token") or [""])[0]))
    if not slug or not job_id:
        return None
    eu = ".eu" if ".eu.greenhouse.io" in parts.netloc else ""
    job = _get_json(client, f"https://boards-api{eu}.greenhouse.io/v1/boards/{slug}/jobs/{job_id}")
    location = (job.get("location") or {}).get("name") or ""
    return {
        "title": job.get("title"), "company": job.get("company_name"), "location": location,
        "posted_date": to_date(job.get("first_published")), "deadline": to_date(job.get("application_deadline")),
        "remote": "remote" if "remote" in location.casefold() else None,
        "text": html_to_text(job.get("content")), "hints": {"company": slug.replace("-", " ").title()},
    }


def _lever(client: httpx.Client, url: str) -> dict | None:
    parts = urlsplit(url)
    match = re.match(r"/([\w.-]+)/([0-9a-f]{8}-[0-9a-f-]{27})", parts.path)
    if not match:
        return None
    slug, job_id = match.groups()
    eu = ".eu" if parts.netloc.startswith("jobs.eu.") else ""
    job = _get_json(client, f"https://api{eu}.lever.co/v0/postings/{slug}/{job_id}")
    categories = job.get("categories") or {}
    pay = job.get("salaryRange") or {}
    sections = [job.get("openingPlain"), job.get("descriptionPlain") or html_to_text(job.get("description"))]
    for item in job.get("lists") or []:
        sections.append(f"{item.get('text', '')}\n{html_to_text(item.get('content'))}")
    sections.append(job.get("additionalPlain"))
    return {
        "title": job.get("text"), "location": categories.get("location"), "posted_date": to_date(job.get("createdAt")),
        "remote": work_mode(job.get("workplaceType")), "employment_type": employment(categories.get("commitment")),
        "salary": salary_text(pay.get("min"), pay.get("max"), pay.get("currency"), pay.get("interval")),
        "text": "\n\n".join(s.strip() for s in sections if s and s.strip()), "hints": {"company": slug.replace("-", " ").title()},
    }


def _ashby(client: httpx.Client, url: str) -> dict | None:
    match = re.match(r"/([^/]+)/([0-9a-f]{8}-[0-9a-f-]{27})", urlsplit(url).path)
    if not match:
        return None
    slug, job_id = match.groups()
    board = _get_json(client, f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    job = next((j for j in board.get("jobs") or [] if j.get("id") == job_id), None)
    if not job:
        return None
    pay = job.get("compensation") or {}
    return {
        "title": job.get("title"), "location": job.get("location"), "posted_date": to_date(job.get("publishedAt")),
        "remote": work_mode(job.get("workplaceType")) or ("remote" if job.get("isRemote") else None),
        "employment_type": employment(job.get("employmentType")),
        "salary": pay.get("scrapeableCompensationSalarySummary") or pay.get("compensationTierSummary"),
        "text": job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml")),
        "hints": {"company": slug.replace("-", " ").title()},
    }


def _workable(client: httpx.Client, url: str) -> dict | None:
    match = re.match(r"/([\w-]+)/j/([0-9A-Za-z]+)", urlsplit(url).path)
    if not match:
        return None
    slug, code = match.groups()
    job = _get_json(client, f"https://apply.workable.com/api/v1/accounts/{slug}/jobs/{code}")
    place = job.get("location") or {}
    try:
        company = _get_json(client, f"https://apply.workable.com/api/v1/widget/accounts/{slug}").get("name")
    except (httpx.HTTPError, ValueError):
        company = None
    sections = [html_to_text(job.get(k)) for k in ("description", "requirements", "benefits")]
    return {
        "title": job.get("title"), "company": company, "location": _place((place.get("city"), place.get("country"))),
        "posted_date": to_date(job.get("published")), "remote": work_mode(job.get("workplace")) or work_mode(job.get("remote")),
        "employment_type": employment(job.get("type")), "text": "\n\n".join(s for s in sections if s),
        "hints": {"company": slug.replace("-", " ").title()},
    }


def _smartrecruiters(client: httpx.Client, url: str) -> dict | None:
    match = re.match(r"/([\w-]+)/(\d+)", urlsplit(url).path)
    if not match:
        return None
    company, job_id = match.groups()
    job = _get_json(client, f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{job_id}")
    place = job.get("location") or {}
    sections = (job.get("jobAd") or {}).get("sections") or {}
    return {
        "title": job.get("name"), "company": (job.get("company") or {}).get("name"),
        "location": place.get("fullLocation") or _place((place.get("city"), place.get("country"))),
        "posted_date": to_date(job.get("releasedDate")),
        "remote": "remote" if place.get("remote") else "hybrid" if place.get("hybrid") else None,
        "employment_type": employment((job.get("typeOfEmployment") or {}).get("label")),
        "text": "\n\n".join(f"{s.get('title', '')}\n{html_to_text(s.get('text'))}".strip()
                            for s in sections.values() if isinstance(s, dict) and s.get("text")),
    }


def _workday(client: httpx.Client, url: str) -> dict | None:
    parts = urlsplit(url)
    host = re.match(r"([\w-]+)\.wd\d+\.myworkdayjobs\.com$", parts.netloc, re.IGNORECASE)
    path = re.match(r"/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)/job/(.+?)(?:/apply.*)?/?$", parts.path)
    if not host or not path:
        return None
    tenant, (site, rest) = host.group(1), path.groups()
    data = _get_json(client, f"https://{parts.netloc}/wday/cxs/{tenant}/{site}/job/{quote(rest, safe='/')}")
    job = data.get("jobPostingInfo") or {}
    return {
        "title": job.get("title"), "location": job.get("location"),
        "posted_date": to_date(job.get("startDate")) or _posted_ago(job.get("postedOn")),
        "deadline": to_date(job.get("endDate")), "employment_type": employment(job.get("timeType")),
        "remote": "remote" if "remote" in str(job.get("remoteType") or job.get("location") or "").casefold() else None,
        "text": html_to_text(job.get("jobDescription")),
        # hiringOrganization is the legal entity ("2100 NVIDIA USA"): the tenant reads better and the AI does better still
        "hints": {"company": tenant.replace("-", " ").title()},
    }


ATS_FETCHERS: dict[str, Callable[[httpx.Client, str], dict | None]] = {
    "greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "workable": _workable,
    "smartrecruiters": _smartrecruiters, "workday": _workday,
}


def from_ats(client: httpx.Client, url: str) -> tuple[str, dict | None]:
    ats = forms.detect_ats(url)
    fetcher = ATS_FETCHERS.get(ats)
    if not fetcher:
        return ats, None
    try:
        return ats, fetcher(client, url)
    except (httpx.HTTPError, ValueError, AttributeError, TypeError) as e:
        log.info("%s API failed for %s: %s", ats, url, e)
        return ats, None


# --- 2. the page's HTML ---


def _job_posting(node) -> dict | None:
    if isinstance(node, list):
        return next((found for n in node if (found := _job_posting(n))), None)
    if not isinstance(node, dict):
        return None
    kind = node.get("@type")
    if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
        return node
    return _job_posting(node.get("@graph")) if "@graph" in node else None


def _first(value):
    return value[0] if isinstance(value, list) and value else value


def _salary(pay) -> str | None:
    pay = _first(pay)
    if isinstance(pay, (str, int, float)):
        return str(pay) or None
    if not isinstance(pay, dict):
        return None
    value = pay.get("value")
    if isinstance(value, dict):
        return salary_text(value.get("minValue", value.get("value")), value.get("maxValue"), pay.get("currency"), value.get("unitText"))
    return salary_text(value, None, pay.get("currency"), pay.get("unitText"))


def from_jsonld(tree: LexborHTMLParser) -> dict | None:
    """Everything schema.org JobPosting carries: most job sites and every major ATS publish one."""
    for script in tree.css('script[type="application/ld+json"]'):
        try:
            posting = _job_posting(json.loads(script.text(deep=True) or "null"))
        except ValueError:
            continue
        if not posting:
            continue
        org = _first(posting.get("hiringOrganization"))
        place = _first(posting.get("jobLocation"))
        address = place.get("address", {}) if isinstance(place, dict) else {}
        address = address if isinstance(address, dict) else {}
        country = address.get("addressCountry")
        country = country.get("name") if isinstance(country, dict) else country
        location = _place((address.get("addressLocality"), country))
        remote = "remote" if _first(posting.get("jobLocationType")) == "TELECOMMUTE" else None
        if remote:
            location = f"{location} (remote)".strip()
        return {
            "title": " ".join(str(posting.get("title") or "").split()),
            "company": (org.get("name") if isinstance(org, dict) else org or "") or "",
            "location": location,
            "posted_date": to_date(posting.get("datePosted")),
            "deadline": to_date(posting.get("validThrough")),
            "remote": remote,
            "employment_type": employment(posting.get("employmentType")),
            "salary": _salary(posting.get("baseSalary") or posting.get("estimatedSalary")),
            "text": html_to_text(str(posting.get("description") or "")),
        }
    return None


DROP = "script, style, noscript, template, svg, nav, header, footer, aside, form, iframe, [role=navigation], [aria-hidden=true]"


def main_text(tree: LexborHTMLParser) -> str:
    """The page's main content: <main>/<article> when there is one, else the body, without navigation and footers."""
    for node in tree.css(DROP):
        node.decompose()
    candidates = [n for n in tree.css("main, article, [role=main]") if n.text(strip=True)]
    node = max(candidates, key=lambda n: len(n.text(strip=True)), default=None)
    if node is None or len(node.text(strip=True)) < MIN_BODY:
        node = tree.body
    return html_to_text(node.html) if node is not None else ""


def from_html(markup: str) -> tuple[dict, bool]:
    """(fields, has JobPosting data)."""
    tree = LexborHTMLParser(markup)
    found = from_jsonld(tree)
    has_ld = bool(found)
    found = found or {}
    if not found.get("title"):
        # Only a guess ("Careers | Acme" on a JavaScript shell): a render, the AI or the candidate do better
        title = tree.css_first('meta[property="og:title"]')
        title = title.attributes.get("content") if title else (tree.css_first("title").text() if tree.css_first("title") else "")
        role, company = forms.title_parts(title or "")
        found["hints"] = {k: v for k, v in (("title", role.strip()), ("company", company)) if v}
    body = main_text(tree)
    if len(body) > len(found.get("text") or "") and len(found.get("text") or "") < MIN_BODY:
        found["text"] = body
    return found, has_ld


def fetch_html(client: httpx.Client, url: str) -> tuple[str | None, int | None, str | None]:
    """(html, status, error). robots.txt is checked by the caller."""
    status = None
    for headers in ({"User-Agent": USER_AGENT}, BROWSER_HEADERS):
        try:
            with client.stream("GET", url, headers=headers) as res:
                status = res.status_code
                if status in (403, 429, 503) and headers is not BROWSER_HEADERS:
                    continue
                if status >= 400:
                    return None, status, f"HTTP {status}"
                if "html" not in res.headers.get("content-type", ""):
                    return None, status, f"not a web page ({res.headers.get('content-type') or 'no type'})"
                chunks, size = [], 0
                for chunk in res.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        return None, status, "page too large"
                    chunks.append(chunk)
                return b"".join(chunks).decode(res.encoding or "utf-8", errors="replace"), status, None
        except httpx.HTTPError as e:
            return None, status, f"could not connect ({type(e).__name__})"
    return None, status, f"HTTP {status}"


# --- the cascade ---


def extract(url: str, portal: str = "manual", say: Callable[[str], None] = lambda _: None, want_text: bool = True) -> Extracted:
    """`want_text` False: the candidate pasted the posting, only its metadata is wanted (no slow fallbacks for the text)."""
    out = Extracted()
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        ats, found = from_ats(client, url)
        if ats in ATS_FETCHERS:
            say(f"Reading the posting from the {ats.title()} API…")
            out.fill(found, f"ats:{ats}")
        if out.complete(want_text):
            return out

        say(f"Reading the page ({urlsplit(url).netloc})…")
        allowed = robots_allows(url, client)
        shell = blocked = False
        if not allowed:
            out.error = "robots.txt does not allow reading this page"
        else:
            markup, status, out.error = fetch_html(client, url)
            blocked = status in (403, 429, 503)
            if markup:
                found, has_ld = from_html(markup)
                out.fill(found, "jsonld" if has_ld else "html")
                shell = not has_ld and len(found.get("text") or "") < SHELL_TEXT
        if out.complete(want_text):
            return out

    tried_fetch_page = False
    if portal != "manual" and want_text:
        say(f"Reading the posting with the {portal} CLI…")
        text, error = ranking.fetch_posting({"url": url, "portal": portal})
        tried_fetch_page = True
        out.fill({"text": text or ""}, f"portal:{portal}")
        out.error = error if not text else out.error
        if out.complete(want_text):
            return out

    if allowed and (shell or blocked) and settings.intake_render and not out.complete(want_text):
        from app.features.jobs import render

        say("Rendering the page in a headless browser (" + ("bot check" if blocked else "drawn with JavaScript") + ")…")
        markup, error = render.render_html(url)
        if markup:
            found, has_ld = from_html(markup)
            out.fill(found, "render")
        else:
            out.error = error or out.error

    if want_text and len(out.text) < MIN_BODY and not tried_fetch_page and allowed:
        text, error = ranking.fetch_posting({"url": url, "portal": portal})
        out.fill({"text": text or ""}, "fetch_page")
        out.error = error if not text else out.error
    return out

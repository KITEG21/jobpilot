"""Portal-search skills under .agents/skills/*/SKILL.md (the contract /scrape and /add-portal follow).

Each portal documents its own flags in SKILL.md; /scrape reads them there instead of guessing, and
so does this module: it only passes a flag the portal documents.
"""

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.core.config import settings
from app.core.errors import AppError, NotFound
from app.workspace import files

_FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)
_FLAG = re.compile(r"`(--[a-z][a-z0-9-]*)")
_REQUIRED = re.compile(r"^-\s*`(--[a-z][a-z0-9-]*)[^`]*`[^\n]*\*\*required", re.M)


@dataclass
class Portal:
    id: str
    name: str
    description: str
    enabled: bool
    version: str | None
    flags: list[str] = field(default_factory=list)
    required_flags: list[str] = field(default_factory=list)
    has_cli: bool = False

    @property
    def cli(self) -> Path:
        return files.skills_dir() / self.id / "cli" / "src" / "cli.ts"


def _read_skill(skill_md: Path) -> Portal:
    text = skill_md.read_text(encoding="utf-8")
    match = _FRONTMATTER.match(text)
    meta = {}
    if match:
        try:
            meta = yaml.safe_load(match.group(1)) or {}
        except yaml.YAMLError:
            meta = {}
    body = text[match.end():] if match else text
    portal_id = skill_md.parent.name
    enabled = meta.get("enabled", True)
    return Portal(
        id=portal_id,
        name=str(meta.get("name") or portal_id),
        description=" ".join(str(meta.get("description") or "").split()),
        # A missing key means enabled (job-scraper SKILL.md, "Honor the enabled toggle")
        enabled=enabled is not False,
        version=str(meta["version"]) if meta.get("version") is not None else None,
        flags=sorted(set(_FLAG.findall(body))),
        required_flags=sorted(set(_REQUIRED.findall(body))),
        has_cli=(skill_md.parent / "cli" / "src" / "cli.ts").is_file(),
    )


def list_portals() -> list[Portal]:
    base = files.skills_dir()
    if not base.is_dir():
        return []
    return [_read_skill(p) for p in sorted(base.glob("*/SKILL.md"))]


def get_portal(portal_id: str) -> Portal:
    for portal in list_portals():
        if portal.id == portal_id:
            return portal
    raise NotFound(f"Portal not installed: {portal_id}")


def set_enabled(portal_id: str, enabled: bool) -> Portal:
    """Edit only the `enabled:` line of the frontmatter, keeping its comment."""
    get_portal(portal_id)
    path = files.skills_dir() / portal_id / "SKILL.md"
    with files.workspace_lock():
        text = path.read_text(encoding="utf-8")
        match = _FRONTMATTER.match(text)
        if not match:
            raise AppError("The portal's SKILL.md has no frontmatter", 422)
        front = match.group(1)
        value = "true" if enabled else "false"
        if re.search(r"^enabled:", front, re.M):
            front = re.sub(r"^enabled:\s*(true|false)\b", f"enabled: {value}", front, count=1, flags=re.M)
        else:
            front += f"\nenabled: {value}"
        newline = "\r\n" if "\r\n" in match.group(0) else "\n"
        text = f"---{newline}{front}{newline}---{newline}" + text[match.end():]
        files.write_atomic(path, text)
    return get_portal(portal_id)


@dataclass
class SearchParams:
    query: str
    location: str | None = None
    jobage_days: int | None = 14
    remote: bool = False
    limit: int = 20


def build_args(portal: Portal, params: SearchParams) -> list[str]:
    args = ["search"]
    supported = set(portal.flags)
    if "--query" in supported:
        args += ["--query", params.query]
    if "--location" in supported and (params.location or "--location" in portal.required_flags):
        args += ["--location", params.location or "Remote"]
    if params.jobage_days and "--jobage" in supported:
        args += ["--jobage", str(params.jobage_days)]
    if params.remote and "--remote" in supported:
        args += ["--remote", "remote"]
    if "--limit" in supported:
        args += ["--limit", str(params.limit)]
    args += ["--format", "json"]
    return args


def search(portal: Portal, params: SearchParams) -> list[dict]:
    if not portal.has_cli:
        raise AppError(f"{portal.id} has no CLI (cli/src/cli.ts)", 422)
    cmd = [settings.bun_cmd, "run", str(portal.cli.relative_to(files.root())), *build_args(portal, params)]
    try:
        proc = subprocess.run(
            cmd,
            cwd=files.root(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=settings.portal_timeout_seconds,
        )
    except FileNotFoundError as e:
        raise AppError("bun not found. Install it (https://bun.sh) or set BUN_CMD.", 503) from e
    except subprocess.TimeoutExpired as e:
        raise AppError(f"{portal.id} took more than {settings.portal_timeout_seconds}s", 504) from e
    if proc.returncode != 0:
        raise AppError(f"{portal.id}: {(proc.stderr or proc.stdout).strip()[-500:]}", 502)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise AppError(f"{portal.id} did not return JSON", 502) from e
    results = data.get("results", []) if isinstance(data, dict) else data
    return [normalize(r, portal.id) for r in results if isinstance(r, dict)]


def normalize(raw: dict, portal_id: str) -> dict:
    """Map a portal result onto the fields /scrape stores; keep extras for the UI."""
    salary = None
    if raw.get("salaryMin") or raw.get("salaryMax"):
        salary = f"{raw.get('salaryMin') or '?'}-{raw.get('salaryMax') or '?'}"
    return {
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company") or "").strip(),
        "url": str(raw.get("url") or "").strip(),
        "location": raw.get("location"),
        "posted_date": raw.get("date") or raw.get("posted_date"),
        "deadline": raw.get("deadline"),
        "portal": portal_id,
        "extra": {k: v for k, v in raw.items() if k in ("remoteModality", "seniority", "modality", "countries", "regions", "work_mode", "skills") and v}
        # The relevance check reads it when the portal returns it; it is never stored
        | ({"description": str(raw["description"])[:4000]} if raw.get("description") else {})
        | ({"salary": salary} if salary else {}),
    }


def detail(portal: Portal, url: str) -> str:
    """The portal's `detail` command in plain text (the full posting)."""
    cmd = [settings.bun_cmd, "run", str(portal.cli.relative_to(files.root())), "detail", url, "--format", "plain"]
    proc = subprocess.run(
        cmd, cwd=files.root(), capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=settings.portal_timeout_seconds,
    )
    if proc.returncode != 0:
        raise AppError(f"{portal.id} detail: {(proc.stderr or proc.stdout).strip()[-400:]}", 502)
    return proc.stdout

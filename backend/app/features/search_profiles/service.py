"""Running a search profile: the deterministic half of /scrape (search, dedup, store), so it can be
scheduled and costs no tokens. Ranking is a separate, optional step (features/ranking)."""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.errors import AppError, NotFound
from app.features.ranking import service as ranking
from app.features.runs import manager
from app.features.runs.manager import LiveRun
from app.features.search_profiles.models import ProfileJob, SearchProfile
from app.features.sources import engine as source_engine
from app.features.sources.models import CustomSource
from app.workspace import files, portals, seen_jobs, tools

MAX_WORKERS = 4
# What scrape_state.py sees of a hit; display-only extras stay out of seen_jobs.json
SCRAPE_FIELDS = ("title", "company", "url", "location", "posted_date", "deadline", "portal")


def _matches(text: str, keywords: list[str]) -> bool:
    text = text.casefold()
    return any(re.search(rf"(?<!\w){re.escape(k.casefold())}(?!\w)", text) for k in keywords)


def _fit(job: dict, profile: SearchProfile) -> str:
    """Quick title-level fit, the same three levels /scrape stores (high/medium/low)."""
    title = job["title"]
    if profile.title_keywords and _matches(title, profile.title_keywords):
        return "high"
    if _matches(title, profile.queries):
        return "medium"
    return "low"


def portals_for(profile: SearchProfile) -> list[portals.Portal]:
    installed = [p for p in portals.list_portals() if p.has_cli]
    if profile.portals:
        return [p for p in installed if p.id in profile.portals]
    return [p for p in installed if p.enabled]


def sources_for(db: Session, profile: SearchProfile) -> list[CustomSource]:
    """No-code sources share the profile's `portals` list (their slugs never collide with portal ids)."""
    sources = db.query(CustomSource).all()
    if profile.portals:
        return [s for s in sources if s.slug in profile.portals]
    return [s for s in sources if s.enabled]


def _search_tasks(db: Session, profile: SearchProfile) -> list[tuple[str, str, Callable[[], list[dict]]]]:
    """(source id, label, fn) per call: one per portal and query; one per no-code source (it
    handles the queries itself, fetching a feed without a search parameter only once)."""
    tasks = []
    for portal in portals_for(profile):
        for q in profile.queries:
            params = portals.SearchParams(
                query=q, location=profile.location, jobage_days=profile.jobage_days,
                remote=profile.remote_only, limit=profile.limit_per_query,
            )
            tasks.append((portal.id, f"«{q}»", lambda portal=portal, params=params: portals.search(portal, params)))
    for src in sources_for(db, profile):
        def run_source(src=src):
            jobs, errors = source_engine.run(
                src.slug, src.kind, src.config, profile.queries, profile.location, profile.remote_only
            )
            if errors and not jobs:
                raise AppError("; ".join(errors[:3]), 502)
            return jobs
        tasks.append((src.slug, "", run_source))
    return tasks


def run_profile(profile_id: int, lr: LiveRun) -> dict:
    with SessionLocal() as db:
        profile = db.get(SearchProfile, profile_id)
        if not profile:
            raise NotFound("Perfil de búsqueda no encontrado")
        if not profile.queries:
            raise AppError("El perfil no tiene queries", 422)
        tasks = _search_tasks(db, profile)
        if not tasks:
            raise AppError("No hay portales ni fuentes activas para este perfil", 422)
        lr.emit("info", f"{len(tasks)} búsquedas en {', '.join(sorted({t[0] for t in tasks}))}")

        hits: list[dict] = []
        errors: list[str] = []
        per_source: dict[str, tuple[int, str | None]] = {}
        with ThreadPoolExecutor(MAX_WORKERS) as pool:
            futures = {pool.submit(fn): (sid, label) for sid, label, fn in tasks}
            for future in as_completed(futures):
                sid, label = futures[future]
                name = f"{sid} {label}".strip()
                try:
                    found = future.result()
                    lr.emit("text", f"{name}: {len(found)} resultados")
                    hits.extend(found)
                    count, err = per_source.get(sid, (0, None))
                    per_source[sid] = (count + len(found), err)
                except AppError as e:
                    errors.append(f"{name}: {e.message}")
                    lr.emit("error", errors[-1])
                    per_source[sid] = (per_source.get(sid, (0, None))[0], e.message)
                if lr.cancel.is_set():
                    break
        for src in sources_for(db, profile):
            if src.slug in per_source:
                src.last_count, src.last_error = per_source[src.slug]
                src.last_run_at = datetime.now()

        # Drop results older than the window even if the portal has no recency flag (scrape SKILL.md 1b.3)
        cutoff = date.today().toordinal() - profile.jobage_days
        def recent(job: dict) -> bool:
            try:
                return date.fromisoformat(str(job.get("posted_date"))[:10]).toordinal() >= cutoff
            except ValueError:
                return True
        valid = [j for j in hits if j["title"] and j["company"] and j["url"].startswith("http") and recent(j)]

        selection = tools.scrape_candidates([{k: v for k, v in j.items() if k in SCRAPE_FIELDS} for j in valid]) if valid else {"selected": []}
        selected = selection.get("selected", [])
        today = date.today().isoformat()
        to_store, skipped = [], 0
        for job in selected:
            excluded = profile.exclude_keywords and _matches(job["title"], profile.exclude_keywords)
            entry = {
                "title": job["title"], "company": job["company"], "url": job["url"],
                "location": job.get("location"),
                "first_seen": today,
                "posted_date": job.get("posted_date"),
                "deadline": job.get("deadline"),
                "fit": "low" if excluded else _fit(job, profile),
                "status": "skipped" if excluded else "new",
                "portal": job["portal"],
                # Live structured output (portal CLI or a no-code feed), never a stale search
                # index: "cli" in the job-scraper SKILL.md's sense of the field
                "source": "cli",
            }
            if excluded:
                entry["skip_reason"] = f"excluded by JobPilot profile '{profile.name}'"
                skipped += 1
            to_store.append(entry)

        added = tools.scrape_store(to_store).get("added", []) if to_store else []
        stored = seen_jobs.all_jobs()
        new_keys = [k for k in added if stored.get(k, {}).get("status") == "new"]
        for key in added:
            if not db.query(ProfileJob).filter_by(profile_id=profile.id, job_key=key).first():
                db.add(ProfileJob(profile_id=profile.id, job_key=key))
        profile.last_run_at = datetime.now()
        db.commit()

        summary = {
            "hits": len(hits), "new": len(new_keys), "skipped": skipped,
            "already_seen": selection.get("already_seen", 0), "already_applied": selection.get("already_applied", 0),
            "errors": errors,
        }
        lr.emit("result", f"{len(new_keys)} ofertas nuevas ({skipped} excluidas, "
                          f"{summary['already_seen']} ya vistas, {summary['already_applied']} ya aplicadas)")

        if profile.auto_rank and new_keys and not lr.cancel.is_set():
            lr.emit("info", f"Autorank de hasta {profile.auto_rank_limit} ofertas…")
            summary["rank"] = ranking.triage(db, new_keys, profile.auto_rank_limit, lr)
        return summary


def start_run(profile: SearchProfile) -> int:
    return manager.start_task(
        "search", f"Búsqueda: {profile.name}", lambda lr: run_profile(profile.id, lr), search_profile_id=profile.id
    )


def profile_job_keys(db: Session, profile_id: int) -> set[str]:
    return {k for (k,) in db.query(ProfileJob.job_key).filter_by(profile_id=profile_id)}


# --- search-queries.md ---

BEGIN = "<!-- JOBPILOT:BEGIN - generated from JobPilot search profiles; edit them in the app -->"
END = "<!-- JOBPILOT:END -->"


def render_queries_section(profiles: list[SearchProfile], sources: list | None = None) -> str:
    lines = [BEGIN, "", "## JobPilot search profiles", ""]
    lines.append("Saved searches managed in JobPilot. `/scrape` may use these as query categories too.")
    for p in profiles:
        if not p.active:
            continue
        lines += ["", f"### {p.name}", ""]
        if p.description:
            lines += [p.description, ""]
        lines.append("Queries: " + "; ".join(f"`{q}`" for q in p.queries))
        if p.exclude_keywords:
            lines.append("Exclude titles with: " + ", ".join(p.exclude_keywords))
        lines.append(f"Location: {p.location or 'any'} · remote only: {'yes' if p.remote_only else 'no'} · "
                     f"last {p.jobage_days} days · portals: {', '.join(p.portals) or 'all enabled'}")
    enabled = [src for src in sources or [] if src.enabled]
    if enabled:
        lines += ["", "### JobPilot no-code sources", "",
                  "Feeds JobPilot reads directly. In a terminal `/scrape`, use them as WebSearch fallback boards:"]
        for src in enabled:
            target = src.config.get("url") or ", ".join(c.get("slug", "") for c in src.config.get("companies", []))
            lines.append(f"- **{src.name}** ({src.kind}): {target}")
    lines += ["", END]
    return "\n".join(lines)


def sync_search_queries(db: Session) -> None:
    """Replace (or append) the JobPilot block in search-queries.md; the rest of the file is untouched."""
    path = files.search_queries_path()
    if not path.is_file():
        return
    profiles = db.query(SearchProfile).order_by(SearchProfile.name).all()
    sources = db.query(CustomSource).order_by(CustomSource.name).all()
    with files.workspace_lock():
        text = path.read_text(encoding="utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"
        block = render_queries_section(profiles, sources).replace("\n", newline)
        if BEGIN in text and END in text:
            start, end = text.index(BEGIN), text.index(END) + len(END)
            text = text[:start] + block + text[end:]
        elif profiles or sources:
            text = text.rstrip() + newline + newline + block + newline
        else:
            return
        files.write_atomic(path, text)

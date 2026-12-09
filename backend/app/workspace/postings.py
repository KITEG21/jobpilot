"""documents/postings/: posting text the candidate pasted for pages that cannot be fetched (sign-in walls, bot checks,
JavaScript-only pages). The engine's own drop folder (documents/README.md), linked from the seen_jobs.json entry as
`posting_file`, so every step that needs the posting (ranking, the fit analysis, assisted applying, /apply) reads it
instead of failing on the page again.
"""

import re

from app.workspace import files, seen_jobs

FOLDER = "documents/postings"


def save(company: str, title: str, text: str) -> str:
    """Write the text as `<Company> - <Job Title>.txt` (documents/README.md's naming); returns the workspace path."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", f"{company} - {title}")
    name = " ".join(name.split()).strip(" .")[:120] or "posting"
    folder = files.root() / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    files.write_atomic(folder / f"{name}.txt", text.strip() + "\n")
    return f"{FOLDER}/{name}.txt"


def read(job: dict) -> str | None:
    rel = job.get("posting_file")
    if not rel:
        return None
    try:
        path = files.resolve_inside(rel)
    except Exception:  # noqa: BLE001 - a bad path is just no saved text
        return None
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def for_url(url: str) -> dict | None:
    wanted = (url or "").strip().rstrip("/")
    return next(({**job, "key": key} for key, job in seen_jobs.all_jobs().items()
                 if isinstance(job, dict) and (job.get("url") or "").rstrip("/") == wanted and job.get("posting_file")), None)


def workflow_arguments(command: str, arguments: str) -> str:
    """/apply with the URL of a posting whose text was pasted gets that text instead (its Step 0 takes "a URL or
    pasted text"), so the agent does not spend a run failing to fetch the page."""
    if command != "apply" or not re.fullmatch(r"https?://\S+", arguments.strip()):
        return arguments
    job = for_url(arguments)
    text = read(job) if job else None
    if not text:
        return arguments
    return f"{text.strip()}\n\nSource URL (not fetchable, the text above is the posting): {arguments.strip()}"

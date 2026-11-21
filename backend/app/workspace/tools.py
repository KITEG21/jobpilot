"""Thin wrappers over the workspace's tools/*.py, run as subprocesses inside the workspace.

They own the state rules (dedup keys, ranking bands, expiry); JobPilot never re-implements them.
"""

import json
import os
import subprocess
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

from app.core.config import settings
from app.core.errors import AppError
from app.workspace import files


def _run(args: list[str], timeout: int = 120, stdin: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            [settings.python_cmd, *args],
            cwd=files.root(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            input=stdin,
            # The tools print non-ASCII titles; Windows consoles default to cp1252
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        )
    except FileNotFoundError as e:
        raise AppError(f"No se encontró Python ({settings.python_cmd}). Ajusta PYTHON_CMD en .env.", 503) from e
    except subprocess.TimeoutExpired as e:
        raise AppError(f"{args[0]} tardó demasiado", 504) from e


def _json_or_error(proc: subprocess.CompletedProcess, tool: str):
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise AppError(f"{tool} falló: {message}", 502)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise AppError(f"{tool} no devolvió JSON: {proc.stdout[:300]}", 502) from e


def _with_results_file(payload, fn):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
        path = Path(fh.name)
    try:
        return fn(path)
    finally:
        path.unlink(missing_ok=True)


def job_key(company: str, title: str, url: str = "") -> str:
    proc = _run(["tools/job_key.py", "--company", company, "--title", title, "--url", url])
    if proc.returncode != 0:
        raise AppError(f"job_key.py falló: {proc.stderr.strip()}", 502)
    return proc.stdout.strip()


def scrape_candidates(jobs: list[dict]) -> dict:
    """Dedup search hits against seen_jobs.json and the tracker, without writing."""
    return _with_results_file(
        jobs, lambda p: _json_or_error(_run(["tools/scrape_state.py", "candidates", "--results", str(p)]), "scrape_state.py")
    )


def scrape_store(jobs: list[dict]) -> dict:
    """Write new entries (each needs first_seen, posted_date, deadline, fit, status, portal, source)."""
    with files.workspace_lock():
        return _with_results_file(
            jobs, lambda p: _json_or_error(_run(["tools/scrape_state.py", "store", "--results", str(p)]), "scrape_state.py")
        )


def rank_candidates(limit: int = 10, focus: str | None = None, all_: bool = False) -> dict:
    args = ["tools/rank_state.py", "candidates", "--limit", str(limit)]
    if focus:
        args += ["--focus", focus]
    if all_:
        args.append("--all")
    return _json_or_error(_run(args), "rank_state.py")


def rank_apply(results: list[dict], dry_run: bool = False) -> dict:
    with files.workspace_lock():
        def run(p: Path):
            args = ["tools/rank_state.py", "apply", "--results", str(p)]
            if dry_run:
                args.append("--dry-run")
            return _json_or_error(_run(args), "rank_state.py")

        return _with_results_file(results, run)


def rank_sweep(exclude: list[str] | None = None) -> dict:
    with files.workspace_lock():
        args = ["tools/rank_state.py", "sweep", "--write"]
        if exclude:
            args += ["--exclude", ",".join(exclude)]
        return _json_or_error(_run(args), "rank_state.py")


def posting_guard(text: str) -> dict:
    """Strip hidden text and flag instruction-like lines before any AI sees a posting.

    Returns {"verdict", "clean": bool, "findings": {...}, "text": cleaned text}.
    """
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
        fh.write(text)
        path = Path(fh.name)
    try:
        proc = _run(["tools/posting_guard.py", "--in", str(path), "--text", "--json"])
    finally:
        path.unlink(missing_ok=True)
    out = proc.stdout
    if "--- findings ---" not in out:
        raise AppError(f"posting_guard.py falló: {(proc.stderr or out).strip()[-500:]}", 502)
    verdict, rest = out.split("--- findings ---", 1)
    findings_raw, _, cleaned = rest.partition("--- text ---")
    try:
        findings = json.loads(findings_raw)
    except json.JSONDecodeError:
        findings = {}
    verdict = verdict.strip().removeprefix("posting_guard:").strip()
    return {
        "verdict": verdict,
        "clean": verdict.lower().startswith("clean"),
        "findings": findings,
        "text": cleaned.strip("\n"),
    }


def today() -> str:
    return date.today().isoformat()


def norm(text) -> str:
    """rank_state.norm: ignore case and separators without discarding non-Latin identity."""
    text = unicodedata.normalize("NFC", str(text or "").casefold())
    return "".join(c for c in text if c.isalnum() or unicodedata.category(c).startswith("M"))

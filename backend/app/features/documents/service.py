"""An application's CV and cover letter: preview, version history and redrafting with /redraft.

The tracker row names the source files `/apply` wrote (`cv/main_<company>_<role>.tex`); the compiled PDF sits
next to each. Before a redraft or a restore, the current files are copied to `<folder>/.versions/<stem>/`.
"""

import shutil
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.ai import registry
from app.core.errors import AppError, NotFound
from app.features.runs import manager
from app.workspace import files, tracker

DOCS = {"cv": ("cv_file", "CV"), "cover": ("cover_letter_file", "Carta de presentación")}
VERSION_FORMAT = "%Y%m%d-%H%M%S"
# Redraft runs per tracker row, so the UI can pick a running one up again after closing the dialog
_active: dict[int, int] = {}


def _row(row_id: int) -> dict:
    rows = tracker.read_rows()
    if not 0 <= row_id < len(rows):
        raise NotFound("Fila del tracker no encontrada")
    return rows[row_id]


def _rel(path: Path) -> str:
    return str(path.relative_to(files.root())).replace("\\", "/")


def _versions_dir(source: Path) -> Path:
    return source.parent / ".versions" / source.stem


def _info(source_rel: str | None) -> dict | None:
    if not source_rel:
        return None
    source = files.resolve_inside(source_rel)
    pdf = source.with_suffix(".pdf")
    if not source.is_file() and not pdf.is_file():
        return None
    versions = []
    folder = _versions_dir(source)
    if folder.is_dir():
        stamps = sorted({p.stem for p in folder.iterdir() if p.is_file()}, reverse=True)
        for stamp in stamps:
            try:
                when = datetime.strptime(stamp, VERSION_FORMAT)
            except ValueError:
                continue
            vpdf = folder / f"{stamp}.pdf"
            versions.append({"id": stamp, "created_at": when.isoformat(timespec="minutes"),
                             "pdf": _rel(vpdf) if vpdf.is_file() else None})
    return {
        "source": _rel(source) if source.is_file() else None,
        "pdf": _rel(pdf) if pdf.is_file() else None,
        "updated_at": datetime.fromtimestamp(pdf.stat().st_mtime).isoformat(timespec="minutes") if pdf.is_file() else None,
        "versions": versions,
    }


def _posting(row: dict) -> str | None:
    """documents/applications/<company>_<role>/job_posting.md: /apply names it like the CV (main_<company>_<role>)."""
    stem = Path(row.get("cv_file") or "").stem
    if stem.startswith("main_"):
        path = files.root() / "documents" / "applications" / stem.removeprefix("main_") / "job_posting.md"
        if path.is_file():
            return _rel(path)
    return None


def _running(row_id: int) -> int | None:
    run_id = _active.get(row_id)
    lr = manager.live(run_id) if run_id else None
    return run_id if lr and not lr.done else None


def documents(row_id: int) -> dict:
    row = _row(row_id)
    return {
        "row": {k: row.get(k) for k in ("id", "company", "role", "status", "source", "date")},
        "cv": _info(row.get("cv_file")),
        "cover": _info(row.get("cover_letter_file")),
        "posting": _posting(row),
        "run_id": _running(row_id),
    }


def snapshot(source: Path) -> str | None:
    """Copy the current source + PDF into the version history. Returns the version id, or None if nothing to keep."""
    present = [p for p in (source, source.with_suffix(".pdf")) if p.is_file()]
    if not present:
        return None
    stamp = datetime.now().strftime(VERSION_FORMAT)
    folder = _versions_dir(source)
    folder.mkdir(parents=True, exist_ok=True)
    for p in present:
        shutil.copy2(p, folder / f"{stamp}{p.suffix}")
    return stamp


def _sources(row: dict, docs: str) -> list[tuple[str, Path]]:
    wanted = ["cv", "cover"] if docs == "both" else [docs]
    out = []
    for doc in wanted:
        rel = row.get(DOCS[doc][0])
        if not rel:
            raise AppError(f"Esta aplicación no tiene {DOCS[doc][1].lower()}: prepárala antes con /apply", 409)
        out.append((doc, files.resolve_inside(rel)))
    return out


def redraft(db: Session, row_id: int, docs: str, instructions: str, review: bool, provider: str | None) -> dict:
    if docs not in ("cv", "cover", "both"):
        raise AppError("docs debe ser cv, cover o both", 422)
    if _running(row_id):
        raise AppError("Ya se están regenerando los documentos de esta aplicación", 409)
    row = _row(row_id)
    sources = _sources(row, docs)
    agent = registry.agent_for_workflows(db, provider)
    for _, source in sources:
        snapshot(source)
    text = " ".join((instructions or "").split()) or "(none)"
    arguments = (
        f"row={row_id} docs={docs} review={'yes' if review else 'no'} "
        f"cv={row.get('cv_file') or '-'} cover={row.get('cover_letter_file') or '-'} "
        f"posting={_posting(row) or '-'} url={row.get('source') or '-'} -- {text}"
    )
    run_id = manager.start_workflow(agent, "redraft", arguments)
    _active[row_id] = run_id
    return {"run_id": run_id}


def restore(row_id: int, doc: str, version: str) -> dict:
    """Bring back an earlier version; the current one goes to the history first, so nothing is lost."""
    if doc not in DOCS:
        raise AppError("doc debe ser cv o cover", 422)
    if _running(row_id):
        raise AppError("Espera a que termine la regeneración en curso", 409)
    [(_, source)] = _sources(_row(row_id), doc)
    folder = _versions_dir(source)
    saved = [p for p in folder.glob(f"{version}.*")] if folder.is_dir() and version.replace("-", "").isdigit() else []
    if not saved:
        raise NotFound("Versión no encontrada")
    snapshot(source)
    for p in saved:
        shutil.copy2(p, source.with_suffix(p.suffix))
    return documents(row_id)

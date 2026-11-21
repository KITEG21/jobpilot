from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.errors import NotFound
from app.workspace import files, tracker

router = APIRouter(prefix="/api/tracker", tags=["tracker"])


@router.get("")
def list_rows():
    rows = tracker.read_rows()
    return {"statuses": tracker.STATUSES, "final": sorted(tracker.FINAL), "rows": rows}


class RowUpdate(BaseModel):
    status: str | None = None
    note: str | None = None


@router.put("/{row_id}")
def update_row(row_id: int, body: RowUpdate):
    return tracker.update_row(row_id, body.status, body.note)


@router.get("/file")
def workspace_file(path: str):
    """Download a CV / cover letter / PDF the framework produced (paths from the tracker)."""
    target = files.resolve_inside(path)
    if not target.is_file():
        # The tracker names the .tex; the compiled PDF sits next to it
        pdf = target.with_suffix(".pdf")
        if pdf.is_file():
            target = pdf
        else:
            raise NotFound("Archivo no encontrado")
    # PDFs open in the browser (the in-app preview); anything else downloads
    inline = target.suffix.lower() == ".pdf"
    return FileResponse(target, filename=target.name, content_disposition_type="inline" if inline else "attachment",
                        headers={"Cache-Control": "no-store"})

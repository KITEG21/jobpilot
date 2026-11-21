"""job_search_tracker.csv, following /outcome's rules (.claude/commands/outcome.md):

- canonical status spellings; legacy "no response" / "offer declined" accepted on read
- an update touches only `status` and `notes` (and `date` when a row leaves `drafted`)
- notes never contain commas, double quotes or line breaks
- other rows are never touched: the file is rewritten line by line, byte for byte except the edited row
"""

import csv
import io
import re
from datetime import date

from app.core.errors import AppError, NotFound
from app.workspace import files

STATUSES = ("drafted", "applied", "interview", "offer", "hired", "rejected", "no_response", "offer_declined", "withdrawn")
FINAL = {"hired", "rejected", "no_response", "offer_declined", "withdrawn"}
LEGACY = {"no response": "no_response", "offer declined": "offer_declined"}


def canonical_status(value: str) -> str:
    value = (value or "").strip()
    return LEGACY.get(value, value)


def _split_lines(text: str) -> tuple[list[str], str]:
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.split(newline), newline


def read_rows() -> list[dict]:
    path = files.tracker_path()
    if not path.is_file():
        return []
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for index, row in enumerate(csv.DictReader(fh)):
            row = {k: (v or "") for k, v in row.items() if k is not None}
            row["id"] = index
            row["status"] = canonical_status(row.get("status", ""))
            row["is_final"] = row["status"] in FINAL
            rows.append(row)
    return rows


def clean_note(note: str) -> str:
    """Commas shift later columns and quotes/line breaks end the row (outcome.md Step 4)."""
    note = re.sub(r"[\r\n]+", " ", note).replace(",", " -").replace('"', "'")
    return " ".join(note.split())


def update_row(row_id: int, status: str | None = None, note: str | None = None, today: date | None = None) -> dict:
    if status is not None and status not in STATUSES:
        raise AppError(f"Estado no válido: {status}", 422)
    today = today or date.today()
    path = files.tracker_path()
    with files.workspace_lock():
        text = path.read_text(encoding="utf-8-sig")
        had_bom = path.read_bytes().startswith(b"\xef\xbb\xbf")
        lines, newline = _split_lines(text)
        header = next(csv.reader([lines[0]]))
        # Data rows are single lines (line breaks are forbidden in every field); skip blank lines
        data_indexes = [i for i in range(1, len(lines)) if lines[i].strip()]
        if row_id < 0 or row_id >= len(data_indexes):
            raise NotFound("Fila del tracker no encontrada")
        line_index = data_indexes[row_id]
        values = next(csv.reader([lines[line_index]]))
        values += [""] * (len(header) - len(values))
        row = dict(zip(header, values))

        old_status = canonical_status(row.get("status", ""))
        if status is not None and status != old_status:
            row["status"] = status
            if old_status == "drafted" and "date" in row:
                # A drafted row carries the drafting date; once sent, `date` means "applied on"
                row["date"] = today.isoformat()
        if note:
            entry = f"{clean_note(note)} ({today.isoformat()})"
            existing = row.get("notes", "").strip()
            row["notes"] = f"{existing}; {entry}" if existing else entry

        out = io.StringIO()
        csv.writer(out, lineterminator="").writerow([row[h] for h in header] + values[len(header):])
        lines[line_index] = out.getvalue()
        files.write_atomic(path, ("﻿" if had_bom else "") + newline.join(lines))
    return {**row, "id": row_id, "status": canonical_status(row["status"])}


def append_row(values: dict) -> None:
    """New row at the end, in the file's own column order (used when a submission is confirmed)."""
    path = files.tracker_path()
    with files.workspace_lock():
        text = path.read_text(encoding="utf-8-sig")
        lines, newline = _split_lines(text)
        header = next(csv.reader([lines[0]]))
        if "notes" in values:
            values["notes"] = clean_note(values["notes"])
        out = io.StringIO()
        csv.writer(out, lineterminator="").writerow([values.get(h, "") for h in header])
        while lines and not lines[-1].strip():
            lines.pop()
        lines.append(out.getvalue())
        raw = path.read_bytes()
        files.write_atomic(path, ("﻿" if raw.startswith(b"\xef\xbb\xbf") else "") + newline.join(lines) + newline)

"""Applying the LinkedIn plan (Mi perfil → LinkedIn) on the profile itself, with Claude in the browser.

The plan and its texts come from the code (candidate.linkedin_plan, grounded on the profile and the scorecard); the
agent only types them in. Each change's outcome is kept, so a re-run skips what is already applied.
"""

import hashlib
import json
from datetime import datetime

from app.core.database import SessionLocal
from app.core.errors import AppError
from app.features.applications import browser
from app.features.browser_agent import agent, briefs
from app.features.browser_agent import config as automation
from app.features.candidate import service as candidate
from app.features.runs.manager import LiveRun

STATE = "linkedin_applied.json"
# JobPilot's own window gets a tab of its own for LinkedIn, apart from application sessions
LINKEDIN_TAB = -1


def _fingerprint(plan: dict) -> str:
    return hashlib.sha256(json.dumps(plan.get("changes", []), sort_keys=True).encode()).hexdigest()[:16]


def state() -> dict:
    plan = candidate.saved_plan("linkedin") or {}
    path = candidate._dir() / STATE
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    # A new plan starts clean
    if data.get("plan") != _fingerprint(plan):
        data = {"plan": _fingerprint(plan), "applied": {}, "runs": []}
    return data


def _save(data: dict) -> None:
    (candidate._dir() / STATE).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def apply_plan(lr: LiveRun, backend: agent.Backend = "chrome", indexes: list[int] | None = None) -> dict:
    plan = candidate.saved_plan("linkedin")
    if not plan or not plan.get("changes"):
        raise AppError("Primero genera el plan de LinkedIn («Proponer cambios»)", 409)
    data = state()
    done = {int(k) for k, v in data["applied"].items() if v["status"] in ("applied", "skipped")}
    todo = [(i, c) for i, c in enumerate(plan["changes"]) if i not in done and (indexes is None or i in indexes)]
    if not todo:
        lr.emit("result", "No queda ningún cambio pendiente en el plan.")
        return {"applied": 0}
    profile = candidate.load()
    url = profile.identity.linkedin if profile else ""
    with SessionLocal() as db:
        cfg = automation.load(db)
    cdp = None
    if backend == "agent":
        target = url or "https://www.linkedin.com/in/me/"
        cdp, _ = browser.run(lambda w: w.cdp_url_for(LINKEDIN_TAB, target), timeout=90)
    lr.emit("info", f"{len(todo)} cambios para LinkedIn")
    # Editing several sections takes more steps than one form: double the per-pass budget
    report, cost = agent.run(backend, briefs.linkedin_changes(url, todo), lr, cfg.agent_model, cfg.max_budget_usd * 2, cdp)
    now = datetime.now().isoformat(timespec="seconds")
    wanted = {i for i, _ in todo}
    for r in report.results:
        if r.index in wanted:
            data["applied"][str(r.index)] = {"status": r.status, "note": r.note, "at": now}
    data["runs"] = [*data["runs"], {"at": now, "backend": backend, "status": report.status, "summary": report.summary,
                                    "cost": cost, "pending": report.pending}][-20:]
    _save(data)
    applied = sum(1 for r in report.results if r.status == "applied")
    lr.emit("result", f"LinkedIn: {applied} de {len(todo)} cambios aplicados" + (f" · ${cost:.3f}" if cost else "")
            + (" · exporta de nuevo el PDF para volver a puntuar el perfil" if applied else ""))
    return {"applied": applied, "status": report.status}

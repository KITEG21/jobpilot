"""Background runs in threads (asyncio subprocesses are unavailable under uvicorn's reload loop on
Windows). Events live in memory while a run is active, for the SSE stream, and are saved to the DB."""

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import datetime

from app.ai.providers.cli import CliAgent
from app.core.config import settings
from app.core.database import SessionLocal
from app.features.runs.models import Run
from app.workspace import files, postings

log = logging.getLogger(__name__)

MAX_EVENTS = 5000


class LiveRun:
    def __init__(self, run_id: int):
        self.id = run_id
        self.events: list[dict] = []
        self.done = False
        self.cancel = threading.Event()
        self.process: subprocess.Popen | None = None
        self.session_id: str | None = None
        self.summary: dict | None = None

    def emit(self, kind: str, text: str = "", **extra) -> None:
        event = {"kind": kind, "text": text, "t": time.time(), **{k: v for k, v in extra.items() if v is not None}}
        if len(self.events) < MAX_EVENTS:
            self.events.append(event)
        if extra.get("session_id"):
            self.session_id = extra["session_id"]


_live: dict[int, LiveRun] = {}
_lock = threading.Lock()


def live(run_id: int) -> LiveRun | None:
    return _live.get(run_id)


def _create(kind: str, title: str, **fields) -> int:
    with SessionLocal() as db:
        run = Run(kind=kind, title=title, status="running", events=[], **fields)
        db.add(run)
        db.commit()
        return run.id


def _finish(lr: LiveRun, status: str) -> None:
    with SessionLocal() as db:
        run = db.get(Run, lr.id)
        if run:
            run.status = status
            run.events = lr.events
            run.session_id = lr.session_id
            run.summary = lr.summary
            run.finished_at = datetime.now()
            db.commit()
    lr.done = True
    # Keep finished runs briefly so a late SSE client still gets the tail from memory
    threading.Timer(120, lambda: _live.pop(lr.id, None)).start()


def start_task(kind: str, title: str, fn: Callable[[LiveRun], dict | None], **fields) -> int:
    """Run fn(live_run) in a thread; its return value becomes the run summary."""
    run_id = _create(kind, title, **fields)
    lr = LiveRun(run_id)
    with _lock:
        _live[run_id] = lr

    def target():
        status = "succeeded"
        try:
            lr.summary = fn(lr)
            if lr.cancel.is_set():
                status = "cancelled"
        except Exception as e:  # noqa: BLE001 - every failure must end the run visibly
            log.exception("run %s failed", run_id)
            lr.emit("error", getattr(e, "message", None) or str(e))
            status = "failed"
        _finish(lr, status)

    threading.Thread(target=target, name=f"run-{run_id}", daemon=True).start()
    return run_id


def stream_agent(lr: LiveRun, agent: CliAgent, argv: list[str]) -> dict:
    """Run a CLI agent in the workspace, emitting its output as run events; returns {"result", "cost_usd"}."""
    proc = subprocess.Popen(
        argv,
        cwd=files.root(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    lr.process = proc
    deadline = time.time() + settings.agent_timeout_seconds
    result: dict = {}
    assert proc.stdout is not None
    for line in proc.stdout:
        event = agent.format_line(line)
        if event:
            items = event.pop("items", None) if event.get("kind") == "multi" else None
            for item in items or [event]:
                lr.emit(item.pop("kind"), item.pop("text", ""), **item)
            if event.get("kind") in ("result", "error"):
                result = {"result": event.get("text"), "cost_usd": event.get("cost_usd")}
        if lr.cancel.is_set() or time.time() > deadline:
            proc.kill()
            lr.emit("error", "Cancelled" if lr.cancel.is_set() else "Maximum time exceeded")
            break
    code = proc.wait()
    if code != 0 and not lr.cancel.is_set():
        raise RuntimeError(f"{agent.label} exited with code {code}")
    return result


def start_workflow(agent: CliAgent, command: str, arguments: str, resume: str | None = None) -> int:
    argv = agent.agent_command(command, postings.workflow_arguments(command, arguments), resume)

    def fn(lr: LiveRun) -> dict:
        lr.emit("info", f"{agent.label}: /{command} {arguments}".strip())
        return stream_agent(lr, agent, argv)

    return start_task("workflow", f"/{command} {arguments}".strip(), fn,
                      provider=agent.id, command=command, arguments=arguments)


def cancel(run_id: int) -> bool:
    lr = _live.get(run_id)
    if not lr or lr.done:
        return False
    lr.cancel.set()
    if lr.process and lr.process.poll() is None:
        lr.process.kill()
    return True


def mark_orphans() -> None:
    """Runs left 'running' by a previous process (e.g. a dev reload) cannot finish any more."""
    with SessionLocal() as db:
        for run in db.query(Run).filter(Run.status == "running"):
            run.status = "failed"
            run.events = [*(run.events or []), {"kind": "error", "text": "The backend restarted during the run", "t": time.time()}]
            run.finished_at = datetime.now()
        db.commit()

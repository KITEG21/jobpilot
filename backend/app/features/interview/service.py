"""Interview preparation as a conversation. The first turn runs the framework's /interview workflow; every later
message continues the same agent session (or, for agents that cannot resume, replays the transcript), so the candidate
can ask follow-ups, practise a mock interview, or fill in their STAR stories. The agent's tool-by-tool log is not shown:
the chat has the replies and a one-line "what it is doing now"."""

import json
import re
import threading
from datetime import datetime

from sqlalchemy.orm import Session

from app.ai import registry
from app.core.config import settings
from app.core.errors import AppError, NotFound
from app.features.jobs import pipeline
from app.features.runs import manager
from app.features.runs.manager import LiveRun
from app.workspace import tools

HISTORY = 16
_lock = threading.RLock()  # a turn may finish before its run id is saved

# What the agent is doing, in plain words, from its tool calls
PROGRESS = {
    "Read": "Reading your profile and the posting…", "Grep": "Searching your files…", "Glob": "Searching your files…",
    "Bash": "Checking the posting…", "WebSearch": "Researching the company…", "WebFetch": "Researching the company…",
    "Write": "Writing your prep notes…", "Edit": "Writing your prep notes…",
}


def _dir():
    path = settings.data_dir / "interview"
    path.mkdir(parents=True, exist_ok=True)
    return path


def slug(company: str, role: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", f"{tools.norm(company)} {tools.norm(role)}".casefold()).strip("-")
    return text[:100] or "interview"


def _load(chat_id: str) -> dict | None:
    path = _dir() / f"{chat_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _save(chat: dict) -> None:
    chat["messages"] = chat["messages"][-200:]
    (_dir() / f"{chat['id']}.json").write_text(json.dumps(chat, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _busy(chat: dict) -> LiveRun | None:
    lr = manager.live(chat["run_id"]) if chat.get("run_id") else None
    return lr if lr and not lr.done else None


def _progress(lr: LiveRun | None) -> str | None:
    if not lr:
        return None
    for event in reversed(lr.events):
        if event["kind"] == "tool":
            return PROGRESS.get(event["text"].split(" ", 1)[0], "Working on it…")
    return "Getting started…"


def _out(chat: dict) -> dict:
    lr = _busy(chat)
    return {"id": chat["id"], "company": chat["company"], "role": chat["role"], "messages": chat["messages"][-80:],
            "busy": lr is not None, "progress": _progress(lr), "run_id": chat.get("run_id")}


def list_chats() -> list[dict]:
    chats = [json.loads(p.read_text(encoding="utf-8")) for p in _dir().glob("*.json")]
    chats.sort(key=lambda c: c["messages"][-1]["at"] if c["messages"] else "", reverse=True)
    return [{"id": c["id"], "company": c["company"], "role": c["role"], "busy": _busy(c) is not None,
             "last": (c["messages"][-1]["text"][:120] if c["messages"] else ""), "at": c["messages"][-1]["at"] if c["messages"] else ""}
            for c in chats]


def state(chat_id: str) -> dict:
    chat = _load(chat_id)
    if not chat:
        raise NotFound("Interview chat not found")
    return _out(chat)


def _transcript(chat: dict, message: str) -> str:
    history = "\n".join(f"{'Candidate' if m['role'] == 'user' else 'You'}: {m['text']}" for m in chat["messages"][-HISTORY:])
    return (f"You are continuing the interview preparation for {chat['role']} at {chat['company']} (the /interview workflow "
            f"already ran and its notes are in documents/applications/). Conversation so far:\n{history}\n\n"
            f"The candidate now says: {message}\n\nAnswer them directly, in their language.")


def _turn(db: Session, chat: dict, message: str | None) -> None:
    """Start the agent's next turn: the /interview workflow when `message` is None, else a reply to the candidate."""
    agent = registry.agent_for_workflows(db)
    resume = chat.get("session_id") if agent.resumable and chat.get("agent") == agent.id else None
    if message is None:
        argv = agent.agent_command("interview", f"{chat['company']} {chat['role']}")
    else:
        argv = agent.chat_command(message if resume else _transcript(chat, message), resume)

    def fn(lr: LiveRun) -> dict:
        lr.emit("info", f"{agent.label}: interview chat")
        try:
            result = manager.stream_agent(lr, agent, argv)
            text = (result.get("result") or "").strip() or "\n".join(
                e["text"] for e in lr.events if e["kind"] == "text").strip()
            error = lr.cancel.is_set() or not text
            entry = {"role": "assistant", "text": text or "I could not get an answer; try again.", "at": _now(),
                     "cost": result.get("cost_usd"), "error": error or None}
        except Exception as e:  # noqa: BLE001 - the candidate must see why the turn failed, in the chat
            entry = {"role": "assistant", "text": getattr(e, "message", None) or str(e), "at": _now(), "error": True}
        with _lock:
            latest = _load(chat["id"]) or chat
            latest["messages"].append({k: v for k, v in entry.items() if v is not None})
            latest["session_id"] = lr.session_id or latest.get("session_id")
            latest["agent"] = agent.id
            _save(latest)
        return {"chat": latest["id"]}

    with _lock:
        _save(chat)
        run_id = manager.start_task("interview", f"Interview: {chat['role']} · {chat['company']}", fn, provider=agent.id)
        latest = _load(chat["id"]) or chat
        latest["run_id"] = run_id
        _save(latest)


def open_chat(db: Session, company: str, role: str, job_key: str | None = None) -> dict:
    """The preparation chat for a posting; its first turn starts when it does not exist yet."""
    if job_key:
        row = pipeline.ensure_row(job_key)
        company, role = row["company"], row["role"]
    if not company.strip() or not role.strip():
        raise AppError("Company and role are needed", 422)
    chat_id = slug(company, role)
    chat = _load(chat_id)
    if chat is None:
        chat = {"id": chat_id, "company": company.strip(), "role": role.strip(), "messages": [], "session_id": None, "agent": None}
        _turn(db, chat, None)
    return _out(_load(chat_id) or chat)


def send(db: Session, chat_id: str, message: str) -> dict:
    chat = _load(chat_id)
    if not chat:
        raise NotFound("Interview chat not found")
    if _busy(chat):
        raise AppError("Wait for the answer before sending another message", 409)
    chat["messages"].append({"role": "user", "text": message, "at": _now()})
    _turn(db, chat, message)
    return _out(_load(chat_id) or chat)


def retry(db: Session, chat_id: str) -> dict:
    """After a failed turn: drop the error and run it again (the first turn, or the candidate's last message)."""
    chat = _load(chat_id)
    if not chat:
        raise NotFound("Interview chat not found")
    if _busy(chat):
        raise AppError("It is already working on it", 409)
    chat["messages"] = [m for m in chat["messages"] if not m.get("error")]
    last = chat["messages"][-1] if chat["messages"] else None
    _turn(db, chat, last["text"] if last and last["role"] == "user" else None)
    return _out(_load(chat_id) or chat)


def cancel(chat_id: str) -> None:
    chat = _load(chat_id)
    if chat and chat.get("run_id"):
        manager.cancel(chat["run_id"])


def delete(chat_id: str) -> None:
    cancel(chat_id)
    path = _dir() / f"{chat_id}.json"
    if path.is_file():
        path.unlink()

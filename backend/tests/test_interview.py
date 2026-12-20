"""Interview preparation as a chat: the first turn runs /interview, later messages continue the same agent session."""

import threading

import pytest

from app.core.errors import AppError
from app.features.interview import service
from app.features.runs import manager
from app.features.runs.manager import LiveRun


class FakeAgent:
    id, label, resumable = "claude_code", "Fake", True

    def __init__(self):
        self.calls = []

    def agent_command(self, command, arguments, resume=None):
        self.calls.append(("workflow", f"/{command} {arguments}", resume))
        return ["x"]

    def chat_command(self, prompt, resume=None):
        self.calls.append(("chat", prompt, resume))
        return ["x"]


@pytest.fixture
def agent(workspace, monkeypatch):
    fake = FakeAgent()
    monkeypatch.setattr(service.settings, "data_dir", workspace / "data")
    monkeypatch.setattr(service.registry, "agent_for_workflows", lambda db, provider=None: fake)
    monkeypatch.setattr(manager, "live", lambda run_id: None)

    def start_task(kind, title, fn, **fields):  # synchronously, with no database
        lr = LiveRun(1)
        lr.cancel = threading.Event()
        fn(lr)
        return 1

    def stream(lr, ag, argv):
        lr.session_id = "sess-1"
        return {"result": f"answer {len(fake.calls)}", "cost_usd": 0.1}

    monkeypatch.setattr(manager, "start_task", start_task)
    monkeypatch.setattr(manager, "stream_agent", stream)
    return fake


def test_first_turn_runs_the_workflow_and_stores_the_answer(agent):
    chat = service.open_chat(None, "Acme", "Backend Dev")
    assert agent.calls == [("workflow", "/interview Acme Backend Dev", None)]
    assert [(m["role"], m["text"]) for m in chat["messages"]] == [("assistant", "answer 1")]
    assert service.open_chat(None, "Acme", "Backend Dev")["id"] == chat["id"]
    assert len(agent.calls) == 1  # opening an existing chat does not run it again


def test_messages_continue_the_same_session(agent):
    chat = service.open_chat(None, "Acme", "Backend Dev")
    chat = service.send(None, chat["id"], "Let's do a mock interview")
    assert agent.calls[1] == ("chat", "Let's do a mock interview", "sess-1")
    assert [m["role"] for m in chat["messages"]] == ["assistant", "user", "assistant"]


def test_agents_that_cannot_resume_get_the_transcript(agent):
    agent.resumable = False
    chat = service.open_chat(None, "Acme", "Backend Dev")
    service.send(None, chat["id"], "Ask me the first question")
    kind, prompt, resume = agent.calls[1]
    assert resume is None and "answer 1" in prompt and "Ask me the first question" in prompt


def test_a_failed_turn_shows_in_the_chat_and_can_be_retried(agent, monkeypatch):
    def boom(lr, ag, argv):
        raise RuntimeError("agent exited with code 1")

    monkeypatch.setattr(manager, "stream_agent", boom)
    chat = service.open_chat(None, "Acme", "Backend Dev")
    assert chat["messages"][0]["error"] and "code 1" in chat["messages"][0]["text"]
    monkeypatch.setattr(manager, "stream_agent", lambda lr, ag, argv: {"result": "ok now"})
    chat = service.retry(None, chat["id"])
    assert [m["text"] for m in chat["messages"]] == ["ok now"]


def test_chat_listing_state_and_delete(agent):
    chat = service.open_chat(None, "Acme", "Backend Dev")
    assert service.list_chats()[0]["role"] == "Backend Dev"
    service.delete(chat["id"])
    assert service.list_chats() == []
    with pytest.raises(AppError):
        service.state(chat["id"])
    with pytest.raises(AppError):
        service.open_chat(None, "", "")

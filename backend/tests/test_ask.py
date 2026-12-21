"""Ask about selected text: the model gets the selection, the page block, the profile and the conversation."""

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.features.ask import service
from app.main import app


def test_prompt_carries_selection_context_profile_and_history(monkeypatch):
    seen = {}

    def fake(db, task, system, prompt, schema, provider=None):
        seen.update(task=task, system=system, prompt=prompt)
        return service.AskReply(reply="  # README\n  "), "test-model"

    monkeypatch.setattr(service.registry, "complete_json", fake)
    monkeypatch.setattr(service.candidate, "load", lambda: None)
    reply, model = service.ask(None, "README should be 400-600 words", "Generate it", "GitHub audit · repo jobpilot", "/profile",
                               [service.Turn(role="user", text="hi"), service.Turn(role="assistant", text="hello")])
    assert (reply, model) == ("# README", "test-model")
    p = seen["prompt"]
    assert "<selected_text>\nREADME should be 400-600 words\n</selected_text>" in p
    assert "GitHub audit · repo jobpilot" in p and "PAGE: /profile" in p and "(no profile yet)" in p
    assert "user: hi\nassistant: hello" in p and p.rstrip().endswith("CANDIDATE: Generate it")


def test_endpoint_rejects_empty_selection_or_question(monkeypatch):
    app.dependency_overrides[get_db] = lambda: None
    try:
        client = TestClient(app)
        assert client.post("/api/ask", json={"selection": " ", "question": "x"}).status_code == 422
        assert client.post("/api/ask", json={"selection": "x", "question": " "}).status_code == 422
        monkeypatch.setattr(service.registry, "complete_json", lambda *a, **k: (service.AskReply(reply="ok"), "m"))
        monkeypatch.setattr(service.candidate, "load", lambda: None)
        r = client.post("/api/ask", json={"selection": "x", "question": "y", "history": [{"role": "user", "text": "a"}]})
        assert r.json() == {"reply": "ok", "model": "m"}
    finally:
        app.dependency_overrides.clear()

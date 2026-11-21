import json

from app.ai.providers.cli import ClaudeCode, workflow_file


def test_claude_stream_json_lines():
    agent = ClaudeCode()
    init = agent.format_line(json.dumps({"type": "system", "subtype": "init", "session_id": "s1", "model": "m"}))
    assert init["kind"] == "info" and init["session_id"] == "s1"

    msg = agent.format_line(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "Fetching the posting"},
        {"type": "tool_use", "name": "Bash", "input": {"command": "bun run x"}},
    ]}}))
    assert msg["kind"] == "multi"
    assert [i["kind"] for i in msg["items"]] == ["text", "tool"]

    result = agent.format_line(json.dumps({"type": "result", "result": "done", "session_id": "s1", "total_cost_usd": 0.5}))
    assert result == {"kind": "result", "text": "done", "session_id": "s1", "cost_usd": 0.5}
    assert agent.format_line("not json") == {"kind": "text", "text": "not json"}
    assert agent.format_line(json.dumps({"type": "user"})) is None


def test_workflow_files():
    assert workflow_file("scrape") == ".claude/skills/job-scraper/SKILL.md"
    assert workflow_file("apply") == ".claude/commands/apply.md"

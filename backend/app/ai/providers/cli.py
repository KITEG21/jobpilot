"""CLI agents: Claude Code, Codex, Gemini CLI and OpenCode, using the user's own subscriptions.

Two uses:
- complete_json(): a one-shot answer, run in a temp directory with tools disabled where the CLI allows
- agent_command(): the argv for running one of the framework's workflows (/scrape, /rank, /apply...)
  inside the workspace; the run manager streams its output and `format_line()` makes it readable
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.ai.base import AIError, ProviderInfo, T, json_instructions, json_schema_of, parse_output
from app.core.config import settings

# Where each framework workflow lives, for agents that do not load .claude/commands natively
WORKFLOW_FILES = {
    "scrape": ".claude/skills/job-scraper/SKILL.md",
    "upskill": ".claude/skills/upskill/SKILL.md",
}


def workflow_file(command: str) -> str:
    return WORKFLOW_FILES.get(command, f".claude/commands/{command}.md")


def resolve_exe(name: str) -> str | None:
    found = shutil.which(name)
    if found and found.lower().endswith(".cmd"):
        # npm shims go through cmd.exe, which mangles quotes and % in long prompts: call the real exe
        for candidate in Path(found).parent.glob(f"node_modules/*/bin/{Path(name).stem}.exe"):
            return str(candidate)
    return found


def _run(argv: list[str], stdin: str | None, cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv, input=stdin, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise AIError(f"{Path(argv[0]).stem} did not respond within {timeout}s", 504) from e


def _generic_prompt(command: str, arguments: str) -> str:
    return (
        f"Run this workspace's `/{command}` workflow. Read `{workflow_file(command)}` and follow it exactly, "
        f"step by step, as AGENTS.md describes, with $ARGUMENTS = {arguments or '(none)'}. "
        "You are running non-interactively: where the workflow would ask the user a question, choose the "
        "documented default if there is one, otherwise stop and print the question clearly."
    )


# A headless run cannot ask for approval, so the web tools the workflows rely on (company research, reading a posting)
# are allowed explicitly; CLAUDE_ALLOW_WEB=false turns this off
WEB_TOOLS = ["WebSearch", "WebFetch"]


def workspace_rules(kind: str = "allow") -> list[str]:
    """permissions.<kind> of the workspace's .claude/settings.json. Claude Code ignores a project's permissions until the
    folder is trusted interactively, which a headless run never is; passed as --allowedTools / --disallowedTools the same
    entries apply, so the workflows can run the workspace's own tools (fetch_page.py, lualatex...) and its deny rules
    (no .env reads, no uploads, no LaTeX shell escape) still hold."""
    from app.workspace import files

    try:
        data = json.loads((files.root() / ".claude" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rules = (data.get("permissions") or {}).get(kind) or []
    return [a for a in rules if isinstance(a, str) and a.strip()]


def workspace_allowlist() -> list[str]:
    return workspace_rules("allow")


class CliAgent:
    id: str
    label: str
    binary_attr: str

    @property
    def exe(self) -> str | None:
        return resolve_exe(getattr(settings, self.binary_attr))

    def info(self) -> ProviderInfo:
        exe = self.exe
        return ProviderInfo(self.id, self.label, "cli", None, exe is not None, exe or "Not installed")

    def _require(self) -> str:
        exe = self.exe
        if not exe:
            raise AIError(f"{self.label} is not installed or not on the PATH.", 503)
        return exe

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        raise NotImplementedError

    def agent_command(self, command: str, arguments: str, resume: str | None = None) -> list[str]:
        raise NotImplementedError

    # Can a later message continue the same conversation (agent_command's `resume`, chat_command's `resume`)?
    resumable = False

    def chat_command(self, prompt: str, resume: str | None = None) -> list[str]:
        """A free-form message to the agent in the workspace (continuing session `resume` when it supports that)."""
        raise NotImplementedError

    def format_line(self, line: str) -> dict | None:
        """One output line -> {"kind": text|tool|info|result|error, "text", "session_id"?}"""
        line = line.rstrip()
        return {"kind": "text", "text": line} if line else None


class ClaudeCode(CliAgent):
    id, label, binary_attr = "claude_code", "Claude Code (CLI)", "claude_cli"

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        exe = self._require()
        with tempfile.TemporaryDirectory() as tmp:
            # In a file: the profile + rubric outgrow Windows' 32k-character command line
            system_file = Path(tmp) / "system.md"
            system_file.write_text(system, encoding="utf-8")
            argv = [
                exe, "-p", "--output-format", "json", "--json-schema", json.dumps(json_schema_of(schema)),
                "--tools", "", "--no-session-persistence", "--system-prompt-file", str(system_file),
            ]
            if settings.claude_cli_model:
                argv += ["--model", settings.claude_cli_model]
            proc = _run(argv, prompt, Path(tmp), settings.agent_timeout_seconds)
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as e:
            raise AIError(f"Claude Code: {(proc.stderr or proc.stdout).strip()[-400:]}", 502) from e
        if data.get("is_error"):
            raise AIError(f"Claude Code: {data.get('result') or data.get('subtype')}", 502)
        if isinstance(data.get("structured_output"), dict):
            return schema.model_validate(data["structured_output"]), "Claude Code"
        return parse_output(data.get("result") or "", schema, "Claude Code"), "Claude Code"

    resumable = True

    def agent_command(self, command: str, arguments: str, resume: str | None = None) -> list[str]:
        return self.chat_command(f"/{command} {arguments}".strip(), resume)

    def chat_command(self, prompt: str, resume: str | None = None) -> list[str]:
        argv = [
            self._require(), "-p", prompt, "--output-format", "stream-json", "--verbose",
            "--permission-mode", settings.claude_permission_mode,
        ]
        allowed = [*workspace_allowlist(), *(WEB_TOOLS if settings.claude_allow_web else [])]
        if allowed:
            argv += ["--allowedTools", *allowed]
        if denied := workspace_rules("deny"):
            argv += ["--disallowedTools", *denied]
        if resume:
            argv += ["--resume", resume]
        return argv

    def format_line(self, line: str) -> dict | None:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            if "permissions.allow entries" in line and "not been trusted" in line:
                # Harmless: agent_command passes the same allowlist as --allowedTools
                return {"kind": "info", "text": "Workspace permissions applied from the command line (no need to mark it as trusted)"}
            return super().format_line(line)
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            return {"kind": "info", "text": f"Session {event.get('session_id')} · {event.get('model')}",
                    "session_id": event.get("session_id")}
        if kind == "assistant":
            parts = []
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "text" and block.get("text", "").strip():
                    parts.append({"kind": "text", "text": block["text"]})
                elif block.get("type") == "tool_use":
                    detail = block.get("input", {})
                    hint = detail.get("command") or detail.get("file_path") or detail.get("description") or detail.get("url") or ""
                    parts.append({"kind": "tool", "text": f"{block.get('name')} {str(hint)[:160]}".strip()})
            if not parts:
                return None
            return parts[0] if len(parts) == 1 else {"kind": "multi", "items": parts}
        if kind == "result":
            return {
                "kind": "error" if event.get("is_error") else "result",
                "text": event.get("result") or event.get("subtype") or "",
                "session_id": event.get("session_id"),
                "cost_usd": event.get("total_cost_usd"),
            }
        return None


class Codex(CliAgent):
    id, label, binary_attr = "codex", "Codex (CLI)", "codex_cli"

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        exe = self._require()
        with tempfile.TemporaryDirectory() as tmp:
            schema_file = Path(tmp) / "schema.json"
            schema_file.write_text(json.dumps(json_schema_of(schema)), encoding="utf-8")
            out_file = Path(tmp) / "last.txt"
            argv = [exe, "exec", "--skip-git-repo-check", "--sandbox", "read-only",
                    "--output-schema", str(schema_file), "--output-last-message", str(out_file), "-"]
            proc = _run(argv, f"{system}\n\n{prompt}", Path(tmp), settings.agent_timeout_seconds)
            text = out_file.read_text(encoding="utf-8") if out_file.is_file() else ""
        if not text.strip():
            raise AIError(f"Codex: {(proc.stderr or proc.stdout).strip()[-400:]}", 502)
        return parse_output(text, schema, "Codex"), "Codex"

    def agent_command(self, command: str, arguments: str, resume: str | None = None) -> list[str]:
        return [self._require(), "exec", "--sandbox", "workspace-write", _generic_prompt(command, arguments)]

    def chat_command(self, prompt: str, resume: str | None = None) -> list[str]:
        return [self._require(), "exec", "--sandbox", "workspace-write", prompt]


class GeminiCli(CliAgent):
    id, label, binary_attr = "gemini_cli", "Gemini CLI", "gemini_cli"

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        exe = self._require()
        with tempfile.TemporaryDirectory() as tmp:
            proc = _run([exe, "-p", "Answer the request on stdin."],
                        f"{system}\n\n{json_instructions(schema)}\n\n{prompt}", Path(tmp), settings.agent_timeout_seconds)
        if proc.returncode != 0:
            raise AIError(f"Gemini CLI: {(proc.stderr or proc.stdout).strip()[-400:]}", 502)
        return parse_output(proc.stdout, schema, "Gemini CLI"), "Gemini CLI"

    def agent_command(self, command: str, arguments: str, resume: str | None = None) -> list[str]:
        return [self._require(), "--approval-mode", "auto_edit", "-p", _generic_prompt(command, arguments)]

    def chat_command(self, prompt: str, resume: str | None = None) -> list[str]:
        return [self._require(), "--approval-mode", "auto_edit", "-p", prompt]


class OpenCodeCli(CliAgent):
    id, label, binary_attr = "opencode_cli", "OpenCode (CLI)", "opencode_cli"

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        exe = self._require()
        with tempfile.TemporaryDirectory() as tmp:
            # Long prompts go in an attached file: Windows caps a command line at 32k characters
            request = Path(tmp) / "request.md"
            request.write_text(f"{system}\n\n{json_instructions(schema)}\n\n{prompt}", encoding="utf-8")
            argv = [exe, "run", "--dir", tmp, "-f", str(request),
                    "Follow the instructions in the attached request.md. Reply with the JSON object only."]
            proc = _run(argv, None, Path(tmp), settings.agent_timeout_seconds)
        if proc.returncode != 0 and not proc.stdout.strip():
            raise AIError(f"OpenCode: {(proc.stderr or proc.stdout).strip()[-400:]}", 502)
        return parse_output(proc.stdout, schema, "OpenCode"), "OpenCode"

    def agent_command(self, command: str, arguments: str, resume: str | None = None) -> list[str]:
        return self.chat_command(_generic_prompt(command, arguments), resume)

    def chat_command(self, prompt: str, resume: str | None = None) -> list[str]:
        argv = [self._require(), "run", prompt]
        if resume:
            argv += ["--session", resume]
        return argv


def cli_agents() -> list[CliAgent]:
    return [ClaudeCode(), Codex(), GeminiCli(), OpenCodeCli()]

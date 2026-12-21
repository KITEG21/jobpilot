"""All providers, plus per-task routing with fallback."""

import logging

from sqlalchemy.orm import Session

from app.ai.base import AIError, ProviderInfo, T
from app.ai.providers.api import api_providers
from app.ai.providers.cli import CliAgent, cli_agents

log = logging.getLogger(__name__)

# task -> (label, can it be served by an agent workflow only?)
TASKS = {
    "rank_triage": "Job triage (rank)",
    "profile_audit": "Profile audit and optimization (CV, LinkedIn, GitHub, vacancies)",
    "form_answers": "Form answers",
    "agent_workflows": "Framework workflows (/scrape, /apply, /interview…)",
    "assistant": "Chat assistant",
    "tutor": "Tutor (growth plan and learning chat)",
}

# Cheap and fast first for triage; strongest first for writing; only CLI agents run workflows
DEFAULT_ROUTES = {
    "rank_triage": ["groq", "gemini", "claude_code", "opencode_cli", "anthropic", "openai", "opencode_api"],
    "profile_audit": ["claude_code", "anthropic", "gemini", "opencode_cli", "codex", "openai", "groq"],
    "form_answers": ["claude_code", "anthropic", "gemini", "openai", "groq", "opencode_cli"],
    "agent_workflows": ["claude_code", "codex", "opencode_cli", "gemini_cli"],
    "assistant": ["claude_code", "anthropic", "gemini", "openai", "groq", "opencode_cli"],
    "tutor": ["claude_code", "anthropic", "gemini", "openai", "groq", "opencode_cli"],
}


def all_providers() -> dict:
    return {p.id: p for p in [*api_providers(), *cli_agents()]}


def provider_infos() -> list[ProviderInfo]:
    return [p.info() for p in all_providers().values()]


def get_route(db: Session, task: str) -> list[str]:
    from app.features.settings.models import TaskRoute

    row = db.get(TaskRoute, task)
    return list(row.providers) if row and row.providers else list(DEFAULT_ROUTES[task])


def set_route(db: Session, task: str, providers: list[str]) -> list[str]:
    from app.features.settings.models import TaskRoute

    if task not in TASKS:
        raise AIError(f"Tarea desconocida: {task}", 422)
    known = all_providers()
    unknown = [p for p in providers if p not in known]
    if unknown:
        raise AIError(f"Proveedores desconocidos: {', '.join(unknown)}", 422)
    if task == "agent_workflows" and any(not isinstance(known[p], CliAgent) for p in providers):
        raise AIError("Los workflows solo pueden ejecutarlos agentes CLI (necesitan herramientas).", 422)
    row = db.get(TaskRoute, task) or TaskRoute(task=task)
    row.providers = providers
    db.add(row)
    db.commit()
    return providers


def complete_json(db: Session, task: str, system: str, prompt: str, schema: type[T], provider: str | None = None) -> tuple[T, str]:
    """Try the task's providers in order (or just `provider`), skipping unconfigured ones."""
    providers = all_providers()
    chain = [provider] if provider else get_route(db, task)
    errors = []
    for pid in chain:
        p = providers.get(pid)
        if p is None or not p.info().configured:
            continue
        try:
            return p.complete_json(system, prompt, schema)
        except AIError as e:
            log.warning("%s failed for %s: %s", pid, task, e.message)
            errors.append(f"{p.info().label}: {e.message}")
            # A bad request for this input fails the same everywhere only if it is ours; keep trying
            continue
    if not errors:
        raise AIError("No AI provider is configured for this task. Check Settings → AI.", 503)
    raise AIError(" | ".join(errors), 502)


def agent_for_workflows(db: Session, provider: str | None = None) -> CliAgent:
    providers = all_providers()
    for pid in [provider] if provider else get_route(db, "agent_workflows"):
        p = providers.get(pid)
        if isinstance(p, CliAgent) and p.info().configured:
            return p
    raise AIError("No CLI agent is installed (Claude Code, Codex, OpenCode or Gemini CLI).", 503)

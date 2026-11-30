"""Automation settings and the per-site strategy: which engine drives which site.

Three engines, cheapest first:
- playwright: JobPilot's own code (navigate.py, forms.py). No agent tokens; only the one-shot `form_answers` call.
- agent: Claude Code attached to JobPilot's Chrome through Playwright MCP (DevTools port). It starts on the tab the
  code already prepared, with the fields already filled, and only does what the code could not.
- chrome: Claude Code with Claude in Chrome, in the candidate's own Chrome and sessions. For sites that fight
  automated browsers (LinkedIn, Indeed) or whose flows the code cannot read (LinkedIn Easy Apply). The code still
  does the cheap part first: fetching the posting, drafting the answers, and handing over a short brief.
"""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.features.settings.models import AppSetting

Mode = Literal["playwright", "agent", "chrome"]
KEY = "browser_agent"


class SiteRule(BaseModel):
    match: str = Field(description="Substring of the host, e.g. 'linkedin.com'")
    mode: Mode
    why: str = ""


DEFAULT_RULES = [
    SiteRule(match="linkedin.com", mode="chrome",
             why="Easy Apply es un modal de varios pasos y LinkedIn restringe navegadores automatizados: Claude en tu Chrome real"),
    SiteRule(match="indeed.", mode="chrome", why="Cloudflare bloquea el Chrome automatizado"),
    SiteRule(match="glassdoor.", mode="chrome", why="Verificaciones anti-bot y cuenta obligatoria"),
    SiteRule(match="myworkdayjobs.com", mode="agent", why="Workday: cuenta y formularios de varios pasos con widgets propios"),
    SiteRule(match="successfactors.", mode="agent", why="Formularios de varios pasos"),
    SiteRule(match="icims.com", mode="agent", why="Formularios de varios pasos"),
    SiteRule(match="taleo.net", mode="agent", why="Formularios de varios pasos"),
]


class AutomationSettings(BaseModel):
    rules: list[SiteRule] = Field(default_factory=lambda: [r.model_copy() for r in DEFAULT_RULES])
    # When the code gets stuck (no form, required fields it cannot fill, a next step): hand over to the agent
    escalate: bool = True
    # Model and spending cap of each agent pass (Claude Code --model / --max-budget-usd)
    agent_model: str = "sonnet"
    max_budget_usd: float = 0.8
    # Submitting without review. Off: the agent and the code stop before the final submit
    auto_submit: bool = False
    # Tick required privacy/terms checkboxes (only those the form marks as required)
    accept_required_consent: bool = False
    # Autopilot: apply to the best-ranked postings on its own
    autopilot: bool = False
    schedule_hours: int = 0
    min_score: int = 70
    per_run: int = 5
    daily_limit: int = 10
    # Without a /apply draft: run /apply first (tailored CV and letter, costs agent tokens) or use the master CV
    prepare_with_apply: bool = False
    pause_seconds: int = 45


def load(db: Session) -> AutomationSettings:
    row = db.get(AppSetting, KEY)
    return AutomationSettings.model_validate(row.value) if row and isinstance(row.value, dict) else AutomationSettings()


def save(db: Session, value: AutomationSettings) -> AutomationSettings:
    row = db.get(AppSetting, KEY) or AppSetting(key=KEY)
    row.value = value.model_dump()
    db.add(row)
    db.commit()
    return value


def mode_for(url: str, rules: list[SiteRule]) -> tuple[Mode, str]:
    host = urlsplit(url or "").netloc.lower()
    for rule in rules:
        if rule.match and rule.match.lower() in host:
            return rule.mode, rule.why
    return "playwright", ""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The workspace JobPilot drives: its files are the source of truth for the pipeline. Created from
    # engine/ on first start; git-ignored because it holds your personal data.
    workspace_path: Path = REPO_ROOT / "workspace"
    # Built-in engine (tools, portal CLIs, agent workflows): the template a new workspace starts from
    engine_path: Path = REPO_ROOT / "engine"
    database_url: str = "sqlite:///./jobpilot.db"
    # Python used to run the workspace's tools/*.py ("python" on Windows, see the workspace's rank.md)
    python_cmd: str = "python"
    bun_cmd: str = "bun"
    portal_timeout_seconds: int = 120
    agent_timeout_seconds: int = 3600
    scheduler_enabled: bool = True

    # --- API providers ---
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-5"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-4-hydrogen"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"

    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    openai_api_key: str | None = None
    openai_model: str = "gpt-5.5-mini"
    openai_base_url: str = "https://api.openai.com/v1"

    opencode_api_key: str | None = None
    opencode_model: str = "kimi-k3"
    opencode_base_url: str = "https://opencode.ai/inference/openai/v1"

    max_output_tokens: int = 16000

    # Optional: raises GitHub's API limit for the profile audit (60 -> 5000 requests/hour)
    github_token: str | None = None
    # Language of the audit's review text (drafts follow each channel's own language)
    report_language: str = "English"

    # --- Assisted applying (Playwright) ---
    # "chrome" uses your installed Chrome (no download); "msedge" or "" (bundled Chromium) also work
    browser_channel: str = "chrome"
    browser_headless: bool = False
    # A separate profile: you sign in to job sites once and JobPilot reuses the session
    browser_profile_dir: Path = REPO_ROOT / "browser-profile"
    data_dir: Path = Path(__file__).resolve().parents[2] / "data"
    # DevTools port of JobPilot's Chrome, on localhost: Claude Code attaches to the same window through Playwright MCP
    # to finish what the deterministic code could not (the "browser agent"). 0 = a free port chosen by Chrome
    # (Windows reserves port ranges that fail to bind)
    browser_cdp_port: int = 0
    browser_agent_mcp: str = "@playwright/mcp@0.0.87"
    # Adding a posting by link: render pages drawn by JavaScript (or behind a bot check) in a headless browser on the
    # same browser_channel, when neither the ATS API nor the plain HTML has the posting
    intake_render: bool = True

    # --- CLI agents (run inside the workspace) ---
    claude_cli: str = "claude"
    codex_cli: str = "codex"
    gemini_cli: str = "gemini"
    opencode_cli: str = "opencode"
    # Claude Code permission mode for headless runs; the workspace's .claude/settings.json still applies
    claude_permission_mode: str = "acceptEdits"
    # Let headless Claude Code runs search and read web pages (company research for /interview, /apply, cover letters):
    # without it a headless run has nobody to approve WebSearch/WebFetch and they are denied
    claude_allow_web: bool = True
    # Model for one-shot JSON tasks through Claude Code (e.g. "sonnet", "haiku"); empty = your default
    claude_cli_model: str | None = None


settings = Settings()

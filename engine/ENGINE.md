# JobPilot engine

This folder is JobPilot's built-in job-search engine: the dedup/ranking tools (`tools/`), the portal
CLIs (`.agents/skills/`), the agent workflows (`.claude/commands/`, `.claude/agents/`,
`.claude/skills/`, `CLAUDE.md`) and the CV / cover-letter templates.

It is the template for a JobPilot workspace and holds no personal data. The backend copies it into
`workspace/` (git-ignored) on first start; your tracker, postings, CVs and profile live there. See
the main README, section "Datos".

## Origin and license

Derived from [ai-job-search](https://github.com/ai-job-search-dev/ai-job-search), commit
`a3ba937be8b01b9414b09f2f85912139dd72be32`, under the MIT License (see `LICENSE`, © Mads Lorentzen).
The `getonbrd-search` portal was added on top. The upstream `.github/`, `tests/` and `assets/` folders
were left out.

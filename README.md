# JobPilot

A self-contained job-search cockpit: a UI, several AI providers, saved and scheduled searches per
target profile, and one-click runs of the agent workflows (`/scrape`, `/rank`, `/apply`…).

Its engine lives in [engine/](engine/) — the dedup/ranking tools, portal CLIs, agent workflows and
CV/cover-letter templates, derived from [ai-job-search](https://github.com/ai-job-search-dev/ai-job-search)
(MIT, see [engine/ENGINE.md](engine/ENGINE.md)). Your data lives in `workspace/`, created from the
engine on first start. The workspace files are the source of truth: JobPilot reads and writes
`job_search_tracker.csv`, `job_scraper/seen_jobs.json`, `search-queries.md` and the portal
`SKILL.md`s, and calls the workspace's own tools for every state rule, so `/scrape`, `/rank` and
`/apply` run from a terminal inside `workspace/` work on the same data.

**Contents:** [Overview](#overview) · [Quick tour](#quick-tour) · [How it fits together](#how-it-fits-together) ·
[Run](#run) · [Data](#data) · [What it does](#what-it-does) · [Safety notes](#safety-notes) ·
[License](#license) · [Acknowledgements](#acknowledgements)

## Overview

JobPilot automates the repetitive parts of a job search and keeps you in control of the decisions:

- **Find**: saved searches run the portal CLIs and no-code sources on a schedule, with no AI tokens spent.
- **Filter**: postings are deduplicated against what you have already seen and applied to, then scored against your
  profile by a cheap model.
- **Prepare**: a canonical profile generates the master CV; each posting gets a fit analysis, a tailored CV and a cover letter.
- **Apply**: a visible Chrome fills the form, stops before submitting (unless you opt in), and logs the result.
- **Track**: everything lands in `job_search_tracker.csv`, shown as a funnel and a kanban.

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Dashboard: tracker funnel, best-ranked postings and upcoming deadlines" width="900">
</p>

## Quick tour

Each page of the UI maps to one step of the search. The sidebar follows the same order.

### Dashboard

The landing page: how many postings are new or ranked, the tracker funnel (drafted → applied → rejected/withdrawn),
the best-ranked open postings, what closes in the next 7 days, and open postings per portal. Every card links to the page
where you act on it.

### Assistant

A chat that sees your open jobs, tracker and search profiles and does what you ask: *"discard the Beta posting"*,
*"move Acme to interview"*, *"prepare the interview for the ML role"*, *"run my search profiles"*, *"open the application
for the best-ranked job"*. Every action it runs is listed under its reply, with a link or live progress. It can open an
application form for review but never submits one. It can also record what you tell it about yourself (new skills, a
certification, an achievement at a company) in your profile as small, validated edits; the previous version is kept and the
CV is only regenerated when you ask. Pick its AI in **AI settings** (task "Chat assistant").

### Tutor

A growth plan built from your profile and from what the postings you ranked asked for (the strengths and gaps the ranking
found, counted so repeated gaps stand out). It lists what to learn (technologies, patterns and practices, each with a
learning path, ways to get real experience and resources) and portfolio projects that would close those gaps, with
milestones and the CV bullet each would earn. Mark every item *To do*, *In progress* or *Done*; the progress survives a
rebuild of the plan. A chat below answers follow-ups with the plan in view. It never edits your profile: when you have
really gained a skill, add it through the Assistant. Pick its AI in **AI settings** (task "Tutor").

### Ask AI on any text

Select a sentence anywhere in the app (an audit finding, a ranking gap, a posting requirement) and press **Ask AI**. A
panel opens with the quote and a chat: ask what it means, how to fix it, or tell it to write what it asks for (*"generate a
README that meets this"*). The AI sees the selection, the part of the page around it and your profile, never invents facts
about you, and leaves placeholders where something is missing. Answers are Markdown with a **Copy** button; the
conversation lives in the browser and changes nothing in the app. It uses the AI of the task "Chat assistant".

### Jobs

<img src="docs/screenshots/jobs.png" alt="Jobs: filterable list of postings with score and portal" width="900">

All postings found so far (`seen_jobs.json`). Filter by status, search profile, portal or minimum score; select several to
**rank with AI** or **discard** in bulk. Each row has an **Apply** button that opens the application form straight away,
and **Manage** opens the posting to set its pipeline status, add a note, prepare the interview or draft the CV and cover
letter (a tracker row is created for it when it has none). **+ Add** adds a posting you found yourself, **by link** (its URL) or **by text** (the
posting pasted, for pages that cannot be read); see [Adding a posting](#adding-a-posting). From a posting you can open `/apply`, the fit analysis, or assisted applying.

### Search profiles

<img src="docs/screenshots/search-profiles.png" alt="Search profiles: a saved search with queries, filters and run button" width="900">

A search profile is a saved search per target role: queries, exclusions, portals, recency window, remote-only, and an
optional schedule. **Run now** runs it immediately; the card shows how many postings are still open. Turn on
autorank to triage new postings as soon as they arrive. See [How a saved search runs](#how-a-saved-search-runs-no-tokens).

### Pipeline

<img src="docs/screenshots/pipeline.png" alt="Pipeline: kanban of tracker rows by status" width="900">

A kanban over the tracker: **Borrador** (drafted), **Enviada** (applied) and the later states. Moving a card follows
`/outcome`'s rules (only `status`, `notes` and, when a row leaves `drafted`, `date` change). From a card you can open the
CV and cover-letter PDFs, redraft them, launch `/interview`, or start assisted applying.

### Apply

<img src="docs/screenshots/apply.png" alt="Apply: autopilot summary, queue and the application ready for review" width="900">

Two ways to apply:

- **Assisted**: pick a drafted application; JobPilot opens the form in a visible Chrome, fills what it can justify, and
  shows a screenshot plus a table with the source of every value. You review and press **Enviar ahora**.
- **Autopilot**: applies to your best-ranked postings on a schedule, within daily limits, using the cheapest
  engine that works (see [Browser agent and autopilot](#browser-agent-and-autopilot)).

### Interview

Interview preparation as a conversation. **Prepare interview** (from a job or a Pipeline card) opens a chat whose first
answer is the `/interview` prep pack (what to decide, your 30-second pitch, gaps, questions to ask); you then reply in
the same session to run a mock interview, ask for the likely technical questions or write up your STAR stories. Only the
agent's answers are shown, with a one-line "what it is doing now" instead of its tool log (the full log stays in Agents).
Follow-ups continue the same Claude Code session; agents that cannot resume get the transcript instead. The prep notes
are still saved under `documents/applications/`.

### Portals

<img src="docs/screenshots/portals.png" alt="Portals: portal CLIs with enable toggle and supported flags" width="900">

The portal CLIs of the workspace (`.agents/skills/*`): enable or disable each one, see which flags it supports, and run
a **test search**. **Add portal with an agent** has an agent write a new one (`/add-portal`). No-code sources
(JSON APIs, RSS, HTML pages, company boards) live on the same page.

### Agents

<img src="docs/screenshots/agents.png" alt="Agents: workflow launcher and run history" width="900">

Runs any framework workflow (`/scrape`, `/rank`, `/apply`, `/outcome`, `/interview`…) with the CLI agent you choose, with
live output. Every run, including the background tasks of the other pages, is kept in the history.

### AI settings

<img src="docs/screenshots/ai-settings.png" alt="AI settings: provider status and models" width="900">

Shows which providers are configured (API keys in `backend/.env`, CLI agents detected on `PATH`), lets you send a test
call, and sets the provider order, with fallback, for each kind of task.

### My profile

Not pictured, since it shows personal data. It holds your canonical profile, the CV studio (preview, chat and design
bar), the LinkedIn, GitHub and portfolio optimizers, the vacancy analyzer and the cross-channel audit. See
[Profile and CV optimizer](#profile-and-cv-optimizer).

## How it fits together

### The job search, end to end

```mermaid
flowchart LR
    subgraph Find
        P["Search profiles<br/>(queries, schedule)"] --> S["Scrape<br/>portal CLIs + sources<br/>(no tokens)"]
        L["Add by link or text"] --> N
        S --> D["Dedup against<br/>seen_jobs + tracker"] --> N["Jobs<br/>status: new"]
    end
    subgraph Filter
        N --> R["Rank / triage<br/>(cheap AI)"] --> RK["Ranked jobs<br/>score + fit"]
    end
    subgraph Prepare
        RK --> A["/apply<br/>tailored CV + cover letter"] --> DR["Pipeline: drafted"]
    end
    subgraph Apply
        DR --> AP["Apply<br/>assisted or autopilot"] --> AD["Pipeline: applied"]
    end
    AD --> O["/outcome · /interview"]
```

1. **Search.** A search profile runs every enabled portal and source for each query. Results older than the recency window
   are dropped, then deduplicated against `seen_jobs.json` and the tracker, so you never see the same posting twice.
2. **Rank.** New postings are fetched (portal CLI first, then `fetch_page.py`, which honors `robots.txt`), cleaned of
   injection attempts and scored 0–100 against your profile. The model only gets the text as untrusted data.
3. **Prepare.** For the postings worth it, `/apply` writes a tailored CV and cover letter and creates a `drafted` row in
   the tracker. The files are the ones assisted applying uploads later.
4. **Apply.** You review the filled form (or let the autopilot do it within its limits). A confirmed submission moves the
   row to `applied`.
5. **Follow up.** `/outcome` records rejections, interviews and withdrawals; `/interview` prepares for the next round.

### Architecture

```mermaid
flowchart TB
    UI["Frontend<br/>React + Vite · :5173"] -- "/api proxy" --> API["Backend<br/>FastAPI · :8000"]
    API --> DB[("jobpilot.db<br/>profiles, runs, audits")]
    API --> WS["workspace/<br/>tracker, seen_jobs, CVs, profile"]
    API --> AI["AI providers<br/>APIs + CLI agents"]
    API --> BR["Playwright + Chrome<br/>assisted applying"]
    ENG["engine/<br/>tools, portal CLIs, workflows"] -. "copied on first start" .-> WS
    API -- "calls the workspace's own tools" --> WS
```

The workspace files are the source of truth. JobPilot reads and writes them through the engine's own tools, so a terminal
session inside `workspace/` and the UI always see the same data. The database only stores what the framework has no
file for: search profiles, sources, audits, run history and application sessions.

### Which engine applies to a form

```mermaid
flowchart TD
    S["Start application"] --> Q{"Site in the per-site table?"}
    Q -- "LinkedIn, Indeed, Glassdoor" --> CC["Claude in Chrome<br/>your own Chrome and sessions"]
    Q -- "Workday, iCIMS, Taleo…" --> AG["Agent<br/>Claude Code + Playwright MCP"]
    Q -- "everything else" --> CO["Code<br/>JobPilot's Playwright code"]
    CO --> G{"Stuck?"}
    G -- "yes" --> AG
    G -- "no" --> RV["Stop for review"]
    AG --> RV
    CC --> RV
    CO -. "CAPTCHA / sign-in" .-> H["You solve it, the run resumes"]
```

The defaults are editable in Apply → Autopilot → Settings. The code path costs no agent tokens; the agent receives
a short brief with the fields already decided and has a hard spending cap.

## Run

Requirements: [uv](https://docs.astral.sh/uv/), [pnpm](https://pnpm.io/), [bun](https://bun.sh) (portal
CLIs) and Python on PATH (the engine's tools). At least one AI: an API key, or a CLI agent on PATH.

```bash
cd backend
cp .env.example .env          # set any API keys
uv sync
uv run fastapi dev app/main.py   # http://127.0.0.1:8000/docs

cd ../frontend
pnpm install
pnpm dev                      # http://localhost:5173 (proxies /api to :8000)
```

On Windows, `run.bat` starts both.

## Data

| Where | What | In git |
|---|---|---|
| `engine/` | Engine template: tools, portal CLIs, workflows, templates. No personal data | yes |
| `workspace/` | Your data: tracker, postings, CVs, cover letters, candidate profile (`CLAUDE.md`, `.claude/skills/job-application-assistant/`) | no |
| `backend/jobpilot.db` | Search profiles, no-code sources, profile audits, run history, assisted-apply sessions | no |

On first start, if `workspace/` does not exist, the backend copies `engine/` into it and installs the
portal CLIs' dependencies; then run `/setup` with a CLI agent (Agents) to fill in your profile.

Moving your data (stop the backend first for `import`):

```bash
cd backend
uv run python -m app.cli export [destination.zip]     # workspace/ + jobpilot.db; also "Export backup" in AI settings
uv run python -m app.cli import <archivo.zip>     # restore on another machine
uv run python -m app.cli import <carpeta ai-job-search>   # bring in an existing ai-job-search workspace
```

`import` refuses to overwrite an existing workspace unless you pass `--force`; the current one (and
the database, if the package carries one) is renamed to `.bak-<date>`. Exports leave out `.git`,
`node_modules`, caches and LaTeX build leftovers; `import` reinstalls the portal CLIs.

## What it does

| Page | What it does | Where the data lives |
|---|---|---|
| Dashboard | Tracker funnel, best-ranked postings, deadlines in the next 7 days | tracker + seen_jobs |
| Jobs | Filter postings by status, profile, portal or score. Bulk AI triage and discard. **Add a posting by its link** (see below). From a posting: `/apply`, fit analysis and tailored CV, or assisted applying | `seen_jobs.json` |
| Search profiles | Saved searches (queries, exclusions, portals, recency, schedule, autorank) | JobPilot DB + a generated block in `search-queries.md` |
| My profile → Profile | Your canonical profile, the source of truth: generated by the AI from the engine's profile files, CV, LinkedIn export, GitHub and portfolio, then edited in a form. "Apply to the engine" regenerates `01-candidate-profile.md`, CLAUDE.md's Candidate Profile section and the master CV (backups in `profile/.versions/`). When agents later add facts to those files, it offers to fold them back in | `workspace/profile/profile.json` |
| My profile → CV / LinkedIn / Portfolio | CV: preview and download the master CV PDF compiled from the profile, and shape it in a chat ("I want it to be a single page", "a more classic style", "put the projects first") or with the quick design bar (pages, style, color, font); see "CV chat" below. LinkedIn: section-by-section changes (now vs proposed) to paste, deep links to each edit screen, a ready-made brief for Claude in Chrome that asks before saving each change, or "Aplicarlo automáticamente con Claude", which types every pending change in and records the outcome of each (opt-in; LinkedIn's terms forbid automation, see Safety notes). Portfolio: per-page instructions with ready copy, exportable as Markdown | `profile/*_plan.json` |
| My profile → CV / LinkedIn / GitHub / Portfolio (optimizer) | CV: ATS checks and keyword match, then a technical-recruiter review (skills by category, rewritten bullets you can edit and apply to the profile). LinkedIn: section scorecard from the export, before vs after the plan, history across exports. GitHub: 4 × 10 scorecard, bio, profile README, what to pin, per-repo fixes. Portfolio: project case studies in Markdown | `profile/*.json`, `profile/case_studies/` |
| My profile → Vacancies | Analyze a posting (saved, URL or pasted): required vs preferred, met or not with evidence, match score, gap severity, red flags, strategy, cover-letter points. Then a CV tailored to it, without touching the master CV | `profile/jobs/`, `cv/tailored/` |
| My profile → Audit | Audit of your CV, LinkedIn export, GitHub and portfolio against your search profiles: scores, improvements, inconsistencies between channels, ready-to-paste drafts, and facts to add to your profile | JobPilot DB; confirmed facts go to `01-candidate-profile.md` |
| Documents (in a posting or a Pipeline card) | Preview the CV and cover letter PDFs, browse and restore earlier versions, and redraft one or both with `/redraft`: from your current profile, optionally with your own instructions and a full review | the tracker row's files; history in `<folder>/.versions/` |
| Pipeline | Kanban of the tracker. Status and dated notes follow `/outcome`'s rules. Open the CV/letter PDFs, launch `/interview`, start assisted applying from a draft | `job_search_tracker.csv` |
| Apply | Assisted applying in a visible Chrome: the code fills what it can justify, Claude Code in the browser finishes where it gets stuck, stops before submitting unless auto-submit is on, records the submission in the tracker. Autopilot: applies to the best-ranked postings on a schedule, within daily limits | JobPilot DB + tracker |
| Portals | Portal CLIs: enable or disable them (edits `enabled:`), run a test search, create a portal with `/add-portal`. No-code sources: JSON APIs, RSS, HTML pages, Greenhouse/Lever/Ashby/Workable company boards | `.agents/skills/*/SKILL.md` + JobPilot DB |
| Agents | Run any framework workflow with Claude Code, Codex, OpenCode or Gemini CLI, with live output; continue a session | workspace |
| AI settings | Provider status and test call, per-task provider order with fallback | `.env` + JobPilot DB |

### AI providers

| Provider | Type | Configure |
|---|---|---|
| Claude (Anthropic API) | API | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` |
| Gemini | API (OpenAI-compatible) | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| Groq | API (OpenAI-compatible) | `GROQ_API_KEY`, `GROQ_MODEL` |
| OpenAI | API | `OPENAI_API_KEY`, `OPENAI_MODEL` |
| OpenCode | API (OpenAI-compatible) | `OPENCODE_API_KEY`, `OPENCODE_MODEL` |
| Claude Code | CLI (`claude`) | on PATH; `CLAUDE_CLI_MODEL` for one-shot tasks, `CLAUDE_PERMISSION_MODE` for workflows |
| Codex | CLI (`codex`) | on PATH |
| OpenCode | CLI (`opencode`) | on PATH |
| Gemini CLI | CLI (`gemini`) | on PATH |

There are two kinds of AI work:

- **One-shot JSON tasks** (`rank_triage`, `profile_audit` (also the optimizer), `form_answers`) can use any provider. The
  app orchestrates them with code, so cheap models such as Groq work for triage.
- **Framework workflows** (`/scrape`, `/rank`, `/apply`, `/interview`, `/outcome`, `/expand`,
  `/add-portal`) need tools, so only CLI agents run them, inside the workspace.
  - Claude Code runs the slash command natively.
  - The other agents are told to follow the command file, as `AGENTS.md` describes.

### Adding a posting

Jobs → **+ Add** → "Add by link" (or `/jobs?url=<link>`, handy as a bookmarklet) or "Add by text":

1. The posting is read in order: the ATS's public API for that posting (Greenhouse, Lever, Ashby, Workable,
   SmartRecruiters and Workday, so JavaScript-only Workday pages read too); else the page's schema.org `JobPosting`
   (most job sites publish one) and its main text without menus and footers; else the portal CLI's `detail`; else a
   headless render on your `BROWSER_CHANNEL` browser for pages drawn by JavaScript or behind a bot check
   (`INTAKE_RENDER=false` turns it off); else `tools/fetch_page.py`. robots.txt is honored. The cheap `rank_triage`
   model then fills whatever is still missing from the text. Besides title, company, location, publication date and
   deadline, it keeps the salary, work mode (remote, hybrid, on-site) and contract type when the posting states them,
   and saves the text it read as the posting's `posting_file`. Tracking parameters (`utm_*`, `gclid`, `trk`…) are
   dropped from the link, so the same posting shared twice is recognized.
   Anything typed in the form wins. Pages behind a sign-in or a bot check can be added with their text pasted: it is
   saved to `documents/postings/<Company> - <Title>.txt` (the engine's drop folder) and linked from the posting as
   `posting_file`, so ranking, the fit analysis, assisted applying and `/apply` (which receives the text instead of
   the URL) read it instead of failing on the page again. Pasting text for a posting already added attaches it.
   **Add by text** needs only the pasted posting: the AI reads the role, company, location and dates from it (typed
   values win), and the link is optional. A posting with no link gets a placeholder URL
   (`https://jobpilot.local/posting/<slug>-<hash>`), because `scrape_state.py` identifies entries by URL; it shows as
   "from text", with no Open or Apply button, since there is no form to open. When a link fails, the form offers to
   switch to "by text" and keeps the link.
2. `tools/scrape_state.py` dedups and stores it like a scraped posting (`fit: high`, the matching portal when there is
   one, so `/rank` can use its CLI). A posting already in the tracker as applied is refused; one already seen is opened.
3. It is ranked right away (optional), with the text read or pasted, so the page is not fetched again.
4. Then the flow you chose: open the posting, analyze the fit and tailor the CV (My profile → Vacancies, started
   automatically), prepare the application with `/apply`, or start assisted applying.

### Suggested search profiles

Search profiles → **Suggest with AI** plans the search from your profile and from how your searches performed: the
saved profiles with what they found and how it ranked, the titles that ranked high or low, the applications that
reached an interview, and the installed portals and sources. It proposes new profiles (queries in each language of the
market, title keywords for a strong match, titles to skip, location, portals) and tweaks to the existing ones, each with
the evidence behind it. Nothing changes until you click **Add profile** (or **Review first**) or **Apply**; the plan is
kept in `backend/data/search_profile_suggestions.json`. It uses the `profile_audit` AI route.

### How a saved search runs (no tokens)

1. For each portal and query, it calls `bun run .agents/skills/<portal>/cli/src/cli.ts search … --format json`.
   It passes only the flags the portal's `SKILL.md` documents.
2. It drops postings older than the window, even when a portal has no recency flag.
3. It deduplicates with `tools/scrape_state.py candidates`, against `seen_jobs.json` and the tracker.
4. It applies the profile's exclusions, its location and "remote only", and the fit, then stores the postings with
   `tools/scrape_state.py store`. Postings filtered out are stored as `skipped` with their `skip_reason`, so the next
   run does not offer them again.
5. With autorank on, it triages the new postings with the `rank_triage` AI, and discards those scoring below the
   profile's minimum score (0 keeps them all).

**Fit filter.** A job board answers a ".NET" query with anything that mentions it. The profile's queries and title
keywords say which stacks (".NET", with C#, ASP.NET… as the same stack) and roles (backend, software developer…) it
targets, and each posting's title is read the same way:
- **good fit**: the title names the profile's stack, or one of its specific title keywords;
- **moderate fit**: the title names a targeted role but no stack ("Software Engineer II"); when the portal returns the
  description or skills, they settle it (they name the profile's stack: good; only other stacks: discarded);
- **discarded**: the title names only another stack ("Backend Developer (Ruby on Rails)"), a different kind of job
  ("Data Engineer", "QA Engineer (.NET)", "Engineering Manager"), or nothing the profile asks for.
Seniority words ("Senior", "Pleno") never count towards a good fit. Moderate fits show a badge in Jobs.
**Re-check results** applies the fit, the location and the minimum score to the open postings a profile found
earlier (never to those already in the tracker).

**Location filter.** The profile's location is a list of countries, regions (LATAM, Europe, North America,
Worldwide…) or cities, read as a hierarchy (city → state → country → region). A posting is kept when its place is
inside one of them ("São Paulo, Brazil" for "LATAM"), or when it is remote or hires across a region that contains the
profile's area ("LATAM remote" or "Worldwide" for "Argentina"). "London (remote)" is discarded for "LATAM": the place
is named and it is elsewhere. Portals' structured data (getonbrd's eligible countries, freehire's regions) settles what
the text does not. A location that names no known place ("Remote", an unknown town) is kept: only a confident mismatch
drops a posting. "Remote only" also discards postings marked hybrid or on-site. The profile form shows what the filter
understands of the location.

### How AI triage works (`/rank` Step 2, without an agent)

1. Fetch the posting: the portal CLI's `detail` first, then `tools/fetch_page.py`, which enforces
   `robots.txt`.
2. Clean it with `tools/posting_guard.py`. The text is passed to the model as untrusted data.
3. Score it with `04-job-evaluation.md`, `01-candidate-profile.md` and `CLAUDE.md` as the system
   prompt, and the same JSON contract as `rank.md`.
4. Write the results with `tools/rank_state.py apply`, then run `tools/rank_state.py sweep --write`.

### No-code sources

One declarative config covers JSON APIs, RSS/Atom feeds and HTML pages:

- a URL, which may contain `{query}` and `{location}`
- the path to the result list, or a CSS selector per result for HTML
- a field mapping
- an optional title regex, e.g. WWR's "Company: Role"

A feed without `{query}` is read once per run and filtered by title against the profile's queries.

Company boards take a list of ATS slugs. "Detect" turns a careers URL into a slug.

Presets: Remotive, Remote OK, Himalayas, Arbeitnow, and We Work Remotely (back-end and full-stack).

The source's identifier becomes the `portal` of the postings it finds. They are stored with
`source: cli`: the job-scraper skill uses that value for live structured output, as opposed to a
possibly stale search index. Enabled sources are also listed in `search-queries.md`, so a terminal
`/scrape` can use them as WebSearch fallback boards. HTML pages honor `robots.txt`.

### Profile audit

1. **Gather** the CV (English PDF by default, or the master `.tex`), the LinkedIn PDF export
   (uploaded to `documents/linkedin/`, where `/expand` also looks), GitHub, and the portfolio.
   - GitHub comes from the REST API: profile, own repos, the profile README and the top READMEs.
     `GITHUB_TOKEN` is optional.
   - The portfolio is the home page plus up to 3 project pages, with `robots.txt` honored.
   - Web text goes through `posting_guard.py` and reaches the model as untrusted data.
2. **Review** with the `profile_audit` AI. The system prompt is the framework's accuracy rules plus
   `01-candidate-profile.md`, `CLAUDE.md` and `03-writing-style.md`. The market signal comes from
   the gaps and strengths recorded on each search profile's best-ranked postings.
3. **Review language**: English by default (`REPORT_LANGUAGE`). Drafts are in each channel's language.
4. **Write-back** of confirmed facts is additive only, like `/expand` Step 5. Each one is appended
   at the end of `## Independent Projects` or `## Technical Skills`; duplicates are skipped.
5. **"Install /audit-profile"** copies [workspace-addons/audit-profile.md](workspace-addons/audit-profile.md)
   to `.claude/commands/`, so terminal agents can run the same audit.

### CV chat

My profile → CV turns requests into a **CV spec** (`profile/cv_spec.json`): page limit, moderncv style and color, font
size, margins, section order and visibility, which roles and projects appear and with how many bullets, and CV-only
rewordings of the summary, headline and bullets. The profile stays the source of truth: the chat never edits it.

1. The `profile_audit` AI reads the request, the profile, the current spec, the measured page count and the
   conversation, and returns the new spec, what changed and 2-4 follow-up suggestions. It may only reword (same facts
   and numbers); rewordings with numbers or skills the profile lacks are flagged, and references to roles, projects or
   bullets that do not exist are dropped.
2. The code regenerates `cv/main_example.tex` (the preamble's customizations stay), compiles it and counts the PDF's
   pages. A spec that does not compile is reverted.
3. Over the page limit, it shrinks the CV **without AI**, cheapest loss first, recompiling after each step until it
   fits: references, 10pt font, narrower margins, fewer bullets on older roles, at most 4 bullets per role, two
   projects… Steps that would not change this CV are skipped.
4. `tools/verify_layout.py` reports orphaned entries, holes and a thin last page when Poppler with word boxes is on
   PATH.
5. The spec also becomes a "CV preferences" block in CLAUDE.md's Candidate Profile, so `/apply` and `/redraft` follow
   it (it overrides the default two pages of `05-cv-templates.md`); tailored CVs from "Vacancies" use it too.

Every change can be undone; "Reset" returns to the default design.

### Profile and CV optimizer

Seven career skills, each split into deterministic checks (no AI: reproducible, so before and after can be compared)
and an AI pass that may only use facts from your sources. Every AI rewrite then goes through a truth check: numbers
and skills your profile never states are flagged as "check before using". The code is in
[backend/app/features/optimizer/](backend/app/features/optimizer/); the AI work uses the `profile_audit` task route.

| Skill | Deterministic part | AI part |
|---|---|---|
| tech-resume-optimizer + resume-ats-optimizer | ATS checks on the CV file (format, extractable text, icon glyphs, standard sections, contact in the body, one date format, length, duty openers, measurable bullets) and keyword counts for your search profiles' terms | Skills by category, bullets as verb + technical what + scale + technology (with `[X]` placeholders, never invented figures), projects to feature, keyword placements, honest gaps |
| LinkedIn Profile Optimizer | Parses the PDF export (English, Spanish, Portuguese headings) and scores headline, About, experience and skills against a rule catalogue weighted for a job search; Featured, photo/banner and recommendations only from your answers, otherwise "not assessed". The plan's changes are re-scored to show the projected result | The LinkedIn plan now follows the method (headline blocks and tests, five-move About, duty to result) and addresses the findings in priority order |
| github-profile | README, metadata, pinned repos (needs `GITHUB_TOKEN` for GraphQL; otherwise your top 6 repos) and activity, 10 points each | Bio, profile README, repos to pin (only existing ones), description/topics/README gaps per repo |
| portfolio-case-study-writer | — | Overview, problem, approach, architecture and decisions, solution, results, learnings; missing facts become questions for you. Reads the repo's README, languages and top-level files |
| job-description-analyzer | Match = 70 % required + 30 % preferred (met = 1, partial = 0.5), with the skill's bands; a critical gap overrides the band. Keyword coverage of your profile | Requirement classification and grading with evidence, keywords in the posting's wording, strengths, gap strategies, red flags, what to lead with |
| resume-tailor | Applies the AI's edits to a copy of the profile: it can reorder roles, bullets and skills and pick projects, but never add a role. Keyword coverage before → after. Follows the master CV's design, with per-posting overrides (page limit, font, hidden sections) fitted without AI like the CV chat | Summary, skill order, bullet order and wording for the posting. Writes `cv/tailored/<analysis>.tex` (+ PDF) with the master CV's preamble. **Feedback**: a chat under the tailored CV revises it ("one page only", "highlight Python", "a more direct summary"), with the same truth checks; every revision can be undone |

The cross-channel audit (Audit) now receives the same automated checks and scores grounded on them.

Credits. The methods are adapted, in our own code and prompts, from: [LinkedIn Profile Optimizer](https://github.com/borghei/Claude-Skills/tree/main/tools/linkedin/linkedin-profile-optimizer)
by Amin Borghei (MIT + Commons Clause: you may not sell a product or service whose value derives substantially from it);
[tech-resume-optimizer, resume-ats-optimizer, job-description-analyzer, resume-tailor and portfolio-case-study-writer](https://github.com/Paramchoudhary/ResumeSkills)
(MIT); [github-profile](https://github.com/jdevalk/skills/tree/main/github-profile) by Joost de Valk (MIT).

### Browser agent and autopilot

Driving a browser from code is cheap but brittle; an agent is robust but spends tokens on every page it reads.
JobPilot uses each where it pays ([backend/app/features/browser_agent/](backend/app/features/browser_agent/)):

| Engine | What drives the browser | Used for |
|---|---|---|
| Code | JobPilot's Playwright code (navigate, cookie banners, ATS forms, filling) | Every site by default. No agent tokens: only the one-shot `form_answers` call |
| Agent | Claude Code attached to JobPilot's Chrome through [Playwright MCP](https://github.com/microsoft/playwright-mcp) over its DevTools port | Where the code gets stuck: no form found, required fields it could not fill, a next step after "submit". It starts on the tab the code prepared, with the fields already filled |
| Claude in Chrome | `claude --chrome`, in your own Chrome with your sessions (the extension must be connected) | Sites that block automated browsers or whose flows the code cannot read: LinkedIn Easy Apply, Indeed, Glassdoor, and any site whose automated window gets a verification page |

The per-site table is editable in Apply → Autopilot → Settings (defaults: LinkedIn, Indeed and Glassdoor →
Claude in Chrome; Workday, SuccessFactors, iCIMS, Taleo → agent). How the code keeps the agent cheap:

- It does all it can first and hands over a short brief: the values already decided per field, answers to common
  questions drafted by the cheap `form_answers` model, the document paths and a compact facts sheet. The agent never
  reads workspace files (no built-in tools at all: only the browser).
- Playwright MCP runs with images omitted, so pages are read as accessibility snapshots; the rules ask for one
  snapshot per page change and no exploring.
- Each pass has a model (Haiku, Sonnet, Opus) and a hard spending cap (`--max-budget-usd`), and ends with a JSON
  report (`submitted`, `ready`, `needs_human`, `external`, `failed`) that the code acts on. An `external` report from
  LinkedIn ("apply on company site") sends the cheap code path to the company's ATS.
- The cost of each pass is shown on the application.

The **autopilot** takes ranked postings with score ≥ the minimum, not applied to and not attempted in the last week,
best first; uses the `/apply` draft's CV and letter (or runs `/apply` first, or uses the master CV); runs the pipeline
without waiting for you; pauses between applications; and stops at the per-run and daily limits. With "Submit without
review" off, everything is left filled for one-click review in Apply. Postings that need you (CAPTCHA, sign-in,
a question your profile does not answer) stay there with what is missing.

Requirements: Claude Code on PATH and `npx` (Node) for Playwright MCP; for Claude in Chrome, the Claude extension
installed and connected in your Chrome, signed in to the sites.

### Assisted applying

Assisted applying uses Playwright with your installed Chrome (`BROWSER_CHANNEL=chrome`, so nothing
is downloaded) and a separate persistent profile in `browser-profile/`. You sign in to LinkedIn,
Gupy and similar sites once, in that window.

1. **Reach the form** ([navigate.py](backend/app/features/applications/navigate.py)). From the
   posting page it clicks the button that opens the application ("Apply", "Easy Apply",
   "Candidatar-se", "Postular"…; never "Apply with LinkedIn" or a form's own submit button) and
   follows it into a new tab if needed. When the page links a single ATS posting (Greenhouse, Lever,
   Ashby, Workable, SmartRecruiters, Recruitee, BambooHR, Workday, Gupy, Teamtailor, Jobvite, Breezy,
   Personio), it goes straight there: the real form lives on the ATS, which rarely puts bot checks in
   front of it. Cookie banners are closed with their *reject* /
   necessary-only button, never "Accept".
   - **Human checks are yours.** Cloudflare / Turnstile, hCaptcha, reCAPTCHA, DataDome and
     PerimeterX gates (detected through frames, including those in closed shadow roots) and sign-in
     pages pause the run: the window comes to the front, the Apply page says what is needed, and
     the run carries on by itself once you are through (up to 10 minutes; then "Re-read form").
     JobPilot never clicks a verification checkbox, nor hides that its window is automated, so some
     sites will not let it through. Invisible reCAPTCHA v3 badges are ignored.
   - **"Continue in my browser"** opens the application in your default browser for those sites.
     The "Fill-it-yourself kit" panel lists your contact data, the CV / cover-letter paths and
     answers to common questions (summary, motivation, salary, notice period, work permit…) drafted
     by the `form_answers` AI for this posting, each with a copy button; then "Already submitted".
2. **Read the form.** Greenhouse, Lever (`/apply`), Ashby (`/application`), Workable, Gupy,
   LinkedIn and generic pages are detected. Fields are read across iframes, including labels,
   radio groups, selects and `maxlength`.
3. **Fill it**:
   - Contact data comes from `CLAUDE.md` (name split into first and last names, email, phone,
     LinkedIn, GitHub, website, location).
   - The CV and cover-letter PDFs come from the tracker row: the PDF next to the `.tex` that
     `/apply` wrote.
   - Open questions go to the `form_answers` AI under `08-application-forms.md`. Select and radio
     answers must be one of the field's options. Visa, salary and notice-period questions are
     answered only from what your profile states; otherwise the field is left empty with a note.
4. **Never touched**: demographic and identity questions, consent and terms checkboxes, CAPTCHAs, passwords.
   They are listed for you to answer in the window.
5. **Stop for review.** You see a screenshot and a field table with the source of each value
   (contact, document, AI, edited, yours). You can edit values, or click "Re-read form" after
   moving to the next step of a multi-page form (e.g. Easy Apply).
6. **Submit**:
   - "Submit now" clicks the form's submit button after a confirmation dialog. It records the
     submission only if the page shows a confirmation message.
   - "Already submitted" records a submission you made yourself.
   - Either way the tracker row moves to `applied`, following `/outcome`'s rules, or a row is
     appended. Run `/outcome` afterwards to archive the posting.

## Safety notes

- Automation is opt-in. By default nothing is submitted without you, consent boxes are left to you and demographic
  questions are only ever answered with an explicit "prefer not to say" option. "Submit without review" and "Accept required
  checkboxes" are standing choices you make in Autopilot. CAPTCHAs and human-verification checks
  are never solved: the application stops and waits for you.
- LinkedIn's User Agreement forbids bots and automated activity, including on your own profile and applications.
  Automating it (profile edits or Easy Apply) can get the account restricted. JobPilot keeps it slow and capped, but
  the risk is yours: keep the daily limit low.
- The browser agent only gets browser tools (no shell, no files) and a budget cap per pass; Chrome's DevTools port is
  bound to localhost.

- Writes to the tracker follow `/outcome`'s rules:
  - Only `status` and `notes` change, plus `date` when a row leaves `drafted`.
  - Notes are stripped of commas, quotes and line breaks.
  - Every other line stays byte-for-byte identical.
- Writes are atomic and serialized inside JobPilot. A Claude Code session in a terminal does not
  take JobPilot's lock, so avoid running the same workflow in both places at once.
- Headless Claude Code runs use `CLAUDE_PERMISSION_MODE` (default `acceptEdits`) and the workspace's
  `.claude/settings.json` allowlist, passed as `--allowedTools` (Claude Code ignores a project's allowlist until the
  folder is trusted interactively, which a headless run never is). It also allows `WebSearch` and `WebFetch`, since
  nobody can approve them in a headless run and /interview and /apply need them to verify company facts; set
  `CLAUDE_ALLOW_WEB=false` to keep web access off.
- JobPilot never pushes anything. `workspace/` and exported `.zip` packages hold personal data
  (CV, contact details, applications): they are git-ignored, so share them only on purpose.

## Tests

```bash
cd backend && uv run pytest
```

The tests run against a temporary workspace and never touch yours. The form tests drive a headless
Chrome against local HTML forms. They copy the configured workspace's
`tools/` to check the integration with `scrape_state.py`, `rank_state.py` and `posting_guard.py`.

## Future plans

Ideas under consideration, not commitments:

- **UI refresh**: a more polished, consistent interface, with better navigation and responsive layouts.
- **Better tracking of applied jobs**: a clearer pipeline view (applied, interview, offer, rejected), status history, follow-up reminders and per-application notes.
- **MCP integrations**: expose JobPilot as an MCP server and connect external services (email, calendar, job boards, document storage) through MCPs.
- **Performance**: faster scraping, ranking and page loads, with more caching and less repeated work.
- **Token usage**: smaller prompts, caching of intermediate results, cheaper models for triage and routing, and usage reporting per workflow.

## License

JobPilot is released under the [MIT License](LICENSE). The `engine/` folder keeps its own MIT license
([engine/LICENSE](engine/LICENSE), © Mads Lorentzen).

## Acknowledgements

JobPilot is based on [ai-job-search](https://github.com/ai-job-search-dev/ai-job-search) by Mads Lorentzen and its
contributors: the portal CLIs, the agent workflows (`/scrape`, `/rank`, `/apply`, `/interview`…), the dedup and ranking
tools and the CV and cover-letter templates in `engine/` come from that project, and JobPilot's web cockpit is built on
top of them. Thank you for open-sourcing it. See [engine/ENGINE.md](engine/ENGINE.md) for the exact upstream commit and
what changed.

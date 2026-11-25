---
name: getonbrd-search
version: 1.0.0
description: >
  Use this skill to search live tech job listings on Get on Board (getonbrd.com),
  the Latin American tech job board (Chile, Mexico, Colombia, Peru, Argentina,
  Brazil and remote-LATAM roles), or to read one Get on Board posting in full -
  including its remote policy, i.e. which countries candidates must reside in.
  Covers software, data, DevOps, QA and design roles, many fully remote with
  salaries in USD. Trigger phrases: find a tech job in LATAM, remote LATAM
  developer jobs, Get on Board jobs, getonbrd, buscar trabajo remoto,
  ofertas de empleo de programador, trabajo remoto Latinoamérica, desarrollador
  .NET remoto, vagas remotas de desenvolvedor, emprego remoto TI, "are there any
  <tech role> jobs on Get on Board", look up this getonbrd posting.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/getonbrd-search/cli/src/cli.ts *)
---

# Get on Board Search Skill

Search live tech job listings on **[Get on Board](https://www.getonbrd.com)**, a
LATAM tech job board with many remote roles open across Latin America, often with
a published USD salary range. No authentication, no API key, and **zero runtime
dependencies** - it runs with just `bun`.

- `search` uses Get on Board's public JSON search API.
- `detail` reads the public job page (the JSON detail endpoint requires an API key),
  and extracts the **remote policy** - e.g. "Position is 100% remote, but candidates
  must reside in South America, Central America or Mexico" - plus the schema.org list
  of eligible applicant countries. Always check this before applying: many
  "remote" roles are restricted to residents of specific countries.

## ⚠️ Personal use only

Get on Board's `robots.txt` allows general access (`User-agent: *` / `Allow: /`) but
publishes content signals **`search=yes, ai-train=no, use=reference`**. Keep volume
low, never use the data to train or fine-tune models, and don't use this
commercially or for bulk data collection. Run it on your own responsibility.

## When to use this skill

- Find tech openings in LATAM or remote-LATAM, by keyword
- Filter to remote roles (any remote, or only "reside anywhere") and recent postings
- Read one posting's full description, remote policy and eligible countries

## Commands

### Search job listings

```bash
bun run .agents/skills/getonbrd-search/cli/src/cli.ts search --query "<keywords>" [flags]
```

Key flags:
- `--query <text>` / `-q <text>` — **required.** Keywords: role, stack or skill (`.NET`, `backend`, `desarrollador C#`).
  Location is **not** a parameter: use `--remote`, or include a country in the query.
- `--jobage <days>` — posted within N days. **Client-side** filter over the returned page
  (the API has no date parameter); results come newest-first, so page 1 is the fresh end.
- `--remote <mode>` — client-side workplace filter: `remote` (any remote modality),
  `anywhere` (`fully_remote` only - no residency restriction), `hybrid`, `onsite`.
- `--page <n>` — 1-indexed page, 25 results per page.
- `--limit <n>` / `-n <n>` — cap results emitted (client-side).
- `--format json|table|plain` — default `json`.

Each result: `id` (slug), `title`, `company`, `location`, `date` (YYYY-MM-DD), `url`,
plus `remoteModality` (`fully_remote` | `remote_local` | `temporarily_remote` |
`hybrid` | `no_remote`), `countries`, `seniority`, `modality` (Full time, ...),
`category`, `salaryMin`/`salaryMax` (gross **USD/month** as listed; `null` when unpublished).
`location` labels `remote_local` as "Remote (region-restricted)" - the countries are
only in `detail`.

### Fetch full job detail

```bash
bun run .agents/skills/getonbrd-search/cli/src/cli.ts detail <slug|url> [--format json|plain]
```

Accepts the `id` slug from `search` or a `https://www.getonbrd.com/jobs/...` URL
(with or without the category segment). URLs on any other host are rejected
(`BAD_ID`). Returns `title`, `company`, `location`, `date`, `url`, **`remotePolicy`**,
**`applicantCountries`**, `seniority`, `employmentType`, `description`.

## Usage examples

```bash
# .NET roles, quick table
bun run .agents/skills/getonbrd-search/cli/src/cli.ts search -q ".NET" --format table

# Remote backend roles with no residency restriction, posted in the last 14 days
bun run .agents/skills/getonbrd-search/cli/src/cli.ts search -q "backend" --remote anywhere --jobage 14 --format table

# Spanish-language C# roles, any remote modality
bun run .agents/skills/getonbrd-search/cli/src/cli.ts search -q "desarrollador C#" --remote remote --limit 10

# AI engineering roles from the last month
bun run .agents/skills/getonbrd-search/cli/src/cli.ts search -q "AI engineer" --jobage 30 --format plain

# Chile-based hybrid roles (country in the query, workplace via --remote)
bun run .agents/skills/getonbrd-search/cli/src/cli.ts search -q "Chile backend" --remote hybrid --format table

# Full posting, including who may apply
bun run .agents/skills/getonbrd-search/cli/src/cli.ts detail senior-net-backend-engineer-modern-platform-niuro-remote --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default — programmatic use, passing slugs to `detail` |
| `table` | Quick human-readable scanning (includes salary) |
| `plain` | Reading results or a single job's full detail |

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and the
process exits with code `1` (`NO_QUERY`, `UNKNOWN_FLAG`, `BAD_ARG`, `BAD_ID`,
`NOT_FOUND`, `SEARCH_FAILED`, `DETAIL_FAILED`).

## Notes

- **Residency matters.** `remote_local` ("Remote (region-restricted)") means candidates
  must live in specific countries; run `detail` and read `remotePolicy`. Even
  `fully_remote` postings list `applicantCountries` in their schema data - when the two
  disagree, the human-readable `remotePolicy` text is what the employer wrote.
- Salaries are gross USD/month "for reference only" per the site; they may be paid in local currency.
- The JSON detail endpoint (`/api/v0/jobs/<id>`) returns **401** without an API key,
  which is why `detail` parses the public HTML page.
- Descriptions may contain short site watermarks such as "Find this job on getonbrd.com."
  or "Apply without intermediaries through Get on Board." - they are hidden via
  CSS classes, which a regex parser cannot evaluate. They are harmless boilerplate.
- 429/5xx responses are retried with exponential backoff and jitter. Keep volume low.
- See `url-reference.md` for endpoints, parameters and the parsing anchors to update
  if the site changes its markup.

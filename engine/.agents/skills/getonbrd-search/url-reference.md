# Get on Board URL Reference

Endpoints used by `getonbrd-search`, verified live on 2026-12-06.

> Personal use only. `robots.txt`: `User-agent: *` / `Allow: /`, with content signals
> `search=yes, ai-train=no, use=reference` (Cloudflare-managed block). Named AI/training
> crawlers (ClaudeBot, anthropic-ai, GPTBot, CCBot, ...) are disallowed; this CLI sends its
> own honest UA `Mozilla/5.0 (compatible; getonbrd-cli/1.0)`. Keep volume low.

## Search (public JSON API, no auth)

```
GET https://www.getonbrd.com/api/v0/search/jobs?query=<q>&per_page=25&page=<n>&expand=["company","seniority","modality"]
```

| Param | Meaning | Notes |
|-------|---------|-------|
| `query` | Free-text keywords | Effectively required; an unmatched query returns `data: []` |
| `per_page` | Page size | CLI fixes it at 25 |
| `page` | 1-indexed page | `meta.total_pages` gives the count |
| `expand` | JSON array of relations to inline | Without it, `company`/`seniority`/`modality` are bare `{id,type}` refs |

No date, location or remote parameter is used: the CLI filters `--jobage` (on
`published_at`) and `--remote` (on `remote_modality`) client-side.

Response (JSON:API style):

```
{ "data": [ { "id": "<slug>", "type": "job",
              "attributes": { "title", "description" (HTML), "projects", "functions", "benefits",
                              "desirable", "remote" (bool), "remote_modality", "remote_zone",
                              "countries" ([...] or ["Remote"]), "lang", "category_name", "perks",
                              "min_salary", "max_salary" (gross USD/month, nullable),
                              "published_at" (epoch seconds), "applications_count",
                              "company": {"data": {"id","type","attributes": {"name", ...}}},
                              "seniority": {...}, "modality": {...}, "tags", ... },
              "links": { "public_url": "https://www.getonbrd.com/jobs/<slug>" } } ],
  "meta": { "page", "per_page", "total_pages" } }
```

`remote_modality` values seen: `fully_remote`, `remote_local`, `hybrid` (also expected:
`temporarily_remote`, `no_remote`). Unknown values pass through unlabeled.

## Detail (public HTML page)

```
GET https://www.getonbrd.com/jobs/<slug>      -> 301 to /jobs/<category>/<slug> -> 200
```

A missing slug returns **404** (CLI: `NOT_FOUND`). The JSON endpoint
`GET /api/v0/jobs/<slug>` returns **401 Unauthorized** without an API key - not used.

Parsing anchors (`src/helpers.ts` → `parseJobDetail`):

| Field | Anchor |
|-------|--------|
| canonical URL / id | `<link href="..." itemprop="url" rel="canonical">` |
| title | `<span itemprop="title">…</span>` inside `h1.gb-landing-cover__title` |
| company | `<span class="fake-hidden size-3"> in <Company> </span>` inside the same `<h1>` |
| location | first `<span class="location">…</span>` (e.g. "Remote (South America, …)") |
| remote policy | `title="…"` of the `span.tooltipster` inside `span.location`; fallback: `<h2>Remote work policy</h2>` section |
| applicant countries | each `itemprop="applicantLocationRequirements"` → `<meta content="<Country>" itemprop="name">` |
| seniority | `<span itemprop="qualifications">` |
| employment type | `<span class="hide" itemprop="employmentType">FULL_TIME</span>` |
| posted date | `<time datetime="…" itemprop="datePosted">` |
| description | `<div id="job-body" itemprop="description">` (depth-tracked div extraction) |
| salary (not parsed; search has it) | `<span itemprop="minValue" content="…">` / `maxValue`, text "USD/month" |

Quirks:
- Description sections contain watermark paragraphs with random hashed classes
  (`<p class="t683ede67">Apply without intermediaries through Get on Board.</p>`), hidden by CSS.
- `fully_remote` postings may still emit a long `applicantLocationRequirements` list; the
  tooltip text ("Candidates can reside anywhere in the world.") is the human-readable policy.
- No JSON-LD block on job pages; schema.org data is microdata only.

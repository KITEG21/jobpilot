import {
  PER_PAGE,
  REMOTE_GROUPS,
  SEARCH_URL,
  fetchText,
  parseSearchResponse,
  stripInvisible,
  writeError,
  type JobCard,
} from "../helpers.js"

export interface SearchOpts {
  query: string
  jobage?: number
  remote?: string // key of REMOTE_GROUPS
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

export function buildUrl(opts: SearchOpts): string {
  const params = new URLSearchParams()
  params.set("query", opts.query)
  params.set("per_page", String(PER_PAGE))
  params.set("page", String(opts.page))
  params.set("expand", JSON.stringify(["company", "seniority", "modality"]))
  return `${SEARCH_URL}?${params.toString()}`
}

/** Client-side filters: the API exposes neither a posting-age nor a remote parameter. */
export function applyFilters(cards: JobCard[], opts: Pick<SearchOpts, "jobage" | "remote">, now = Date.now()): JobCard[] {
  let out = cards
  if (opts.jobage !== undefined) {
    const cutoff = new Date(now - opts.jobage * 86400_000).toISOString().slice(0, 10)
    out = out.filter((c) => c.date !== null && c.date >= cutoff)
  }
  if (opts.remote !== undefined) {
    const allowed = REMOTE_GROUPS[opts.remote] ?? []
    out = out.filter((c) => c.remoteModality !== null && allowed.includes(c.remoteModality))
  }
  return out
}

function salary(c: JobCard): string {
  if (c.salaryMin === null && c.salaryMax === null) return "—"
  return `${c.salaryMin ?? "?"}-${c.salaryMax ?? "?"}`
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const header =
    "TITLE".padEnd(42) + " " + "COMPANY".padEnd(22) + " " + "LOCATION".padEnd(34) + " " + "DATE".padEnd(10) + " SALARY(USD/mo)"
  const rows = cards.map((c) =>
    [
      (c.title || "").slice(0, 42).padEnd(42),
      (c.company || "—").slice(0, 22).padEnd(22),
      (c.location || "—").slice(0, 34).padEnd(34),
      (c.date || "—").padEnd(10),
      salary(c),
    ].join(" "),
  )
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    const body = await fetchText(buildUrl(opts), "application/json")
    if (!body) {
      writeError("Search endpoint not found (404) - the API path may have changed; see url-reference.md", "SEARCH_FAILED")
      return 1
    }
    const { cards: raw, totalPages } = parseSearchResponse(body)
    let cards = stripInvisible(applyFilters(raw, opts))
    if (opts.limit !== undefined) cards = cards.slice(0, opts.limit)

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        cards
          .map(
            (c) =>
              `${c.title}\n  ${c.company || "—"} · ${c.location || "—"} · ${c.date || "—"}` +
              `\n  ${[c.seniority, c.modality, c.salaryMin !== null || c.salaryMax !== null ? `USD ${salary(c)}/month` : null].filter(Boolean).join(" · ") || "—"}` +
              `\n  id: ${c.id}\n  ${c.url}`,
          )
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify({ meta: { count: cards.length, page: opts.page, totalPages }, results: cards }, null, 2) + "\n",
      )
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}

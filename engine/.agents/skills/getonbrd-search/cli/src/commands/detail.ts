import { JOB_URL, fetchText, parseJobDetail, stripInvisible, writeError } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

const GOB_HOST = /^(www\.)?getonbrd\.com$/i
const SLUG = /^[a-z0-9][a-z0-9-]{2,200}$/i

/**
 * Accept a job slug (the `id` from search) or a getonbrd.com job URL, with or
 * without the category segment (/jobs/<slug> or /jobs/<category>/<slug>).
 * A URL on any other host - such as an employer apply link quoted inside a
 * posting - is rejected rather than fetched. Host and path go through real
 * URL parsing, so look-alike hosts and userinfo tricks are rejected too.
 */
export function normalizeId(input: string): string | null {
  const trimmed = input.trim()
  const hasScheme = /^https?:\/\//i.test(trimmed)
  if (hasScheme || /^[a-z0-9.-]+\.[a-z]{2,}(\/|$)/i.test(trimmed)) {
    let parsed: URL
    try {
      parsed = new URL(hasScheme ? trimmed : `https://${trimmed}`)
    } catch {
      return null
    }
    if (!GOB_HOST.test(parsed.hostname) || parsed.username || parsed.password) return null
    const m = parsed.pathname.match(/^\/jobs\/(?:[a-z0-9-]+\/)?([a-z0-9-]+)\/?$/i)
    return m && SLUG.test(m[1]) ? m[1] : null
  }
  return SLUG.test(trimmed) ? trimmed : null
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const id = normalizeId(opts.id)
  if (!id) {
    writeError(`Could not parse a Get on Board job slug from "${opts.id}"`, "BAD_ID")
    return 1
  }
  try {
    const html = await fetchText(`${JOB_URL}/${id}`, "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8")
    if (!html) {
      writeError("Job not found", "NOT_FOUND")
      return 1
    }
    const job = stripInvisible(parseJobDetail(html, id))

    if (opts.format === "plain") {
      const lines = [
        job.title,
        `${job.company || "—"} · ${job.location || "—"}`,
        "",
        job.remotePolicy ? `Remote policy: ${job.remotePolicy}` : "",
        job.applicantCountries.length ? `Applicant countries: ${job.applicantCountries.join(", ")}` : "",
        job.seniority ? `Seniority: ${job.seniority}` : "",
        job.employmentType ? `Employment: ${job.employmentType}` : "",
        job.date ? `Posted: ${job.date}` : "",
        "",
        job.description || "(no description)",
        "",
        `URL: ${job.url}`,
      ].filter((l) => l !== "")
      process.stdout.write(lines.join("\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify(job, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}

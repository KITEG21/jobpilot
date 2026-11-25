// Data source: Get on Board (getonbrd.com), a LATAM tech job board.
// - search: the public, unauthenticated JSON API  GET /api/v0/search/jobs
// - detail: the public job page                    GET /jobs/<slug>  (HTML)
//   The JSON detail endpoint (/api/v0/jobs/<id>) answers 401 without an API
//   key, so detail parses the public page instead. The page carries schema.org
//   microdata (title, datePosted, applicantLocationRequirements, ...) and the
//   human-readable remote policy ("candidates must reside in ..."), which is
//   the field a LATAM-based job seeker most needs to check.

export const BASE_URL = "https://www.getonbrd.com"
export const SEARCH_URL = `${BASE_URL}/api/v0/search/jobs`
export const JOB_URL = `${BASE_URL}/jobs`
export const PER_PAGE = 25

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; getonbrd-cli/1.0)"

/**
 * Fetch text with exponential backoff (plus jitter) on 429/5xx.
 * Returns "" on a 404 so callers can report NOT_FOUND instead of crashing.
 */
export async function fetchText(url: string, accept: string): Promise<string> {
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: { "User-Agent": UA, Accept: accept, "Accept-Language": "en-US,en;q=0.9,es;q=0.8,pt;q=0.7" },
      redirect: "follow",
      signal: AbortSignal.timeout(15000),
    })
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) {
        throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      }
      const jitter = Math.floor(Math.random() * 500)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return ""
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response.text()
  }
  throw new Error("Request failed after max retries")
}

export interface JobCard {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  remoteModality: string | null
  countries: string[]
  seniority: string | null
  modality: string | null
  category: string | null
  salaryMin: number | null
  salaryMax: number | null
}

export interface JobDetail {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  remotePolicy: string | null
  applicantCountries: string[]
  seniority: string | null
  employmentType: string | null
  description: string | null
}

// ---------------------------------------------------------------------------
// Text hygiene (copied from linkedin-search/cli/src/helpers.ts)
// ---------------------------------------------------------------------------

function numericEntity(cp: number): string {
  return cp >= 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : ""
}

export function decodeHtmlEntities(text: string): string {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, dec) => numericEntity(parseInt(dec, 10)))
    .replace(/&#[xX]([0-9a-fA-F]+);/g, (_, hex) => numericEntity(parseInt(hex, 16)))
    .replace(/&nbsp;/g, " ")
}

/**
 * Characters a reader of the posting never sees but a model reading this
 * output does: C0/C1 controls other than tab/newline/CR, soft hyphen, bidi
 * marks/overrides/isolates, zero-width characters, BOM, variation selectors
 * and Unicode tag characters. Listing text is third-party data.
 */
const INVISIBLE_CHARS =
  /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F­؜᠎​-‏‪-‮⁠-⁯︀-️﻿\u{E0000}-\u{E007F}\u{E0100}-\u{E01EF}]/gu

/** Strip INVISIBLE_CHARS from every string in a result, recursively: the CLI's output boundary. */
export function stripInvisible<T>(value: T): T {
  if (typeof value === "string") return value.replace(INVISIBLE_CHARS, "") as T
  if (Array.isArray(value)) return value.map(stripInvisible) as T
  if (value !== null && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, stripInvisible(v)])) as T
  }
  return value
}

const VOID_TAGS = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"])

function isHiddenTag(attrs: string): boolean {
  for (const m of attrs.matchAll(/([^\s"'=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g)) {
    const name = m[1].toLowerCase()
    const value = m[2] ?? m[3] ?? m[4] ?? ""
    if (name === "hidden") return true
    if (name === "style" && /(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|mso-hide\s*:\s*all)\b/i.test(value)) {
      return true
    }
  }
  return false
}

/**
 * Drop markup a browser never renders - comments, <script>/<style>/<template>
 * blocks, and elements marked hidden - before tags are stripped.
 */
export function visibleHtml(html: string): string {
  const src = html
    .replace(/<!--[\s\S]*?(?:-->|$)/g, "")
    .replace(/<(script|style|template)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, "")
  const open = /<([a-zA-Z][a-zA-Z0-9-]*)(\s[^>]*)?>/g
  const kept: string[] = []
  let from = 0
  let m: RegExpExecArray | null
  while ((m = open.exec(src)) !== null) {
    if (!m[2] || !isHiddenTag(m[2])) continue
    const tag = m[1].toLowerCase()
    let end = open.lastIndex
    if (!VOID_TAGS.has(tag) && !m[0].endsWith("/>")) {
      const same = new RegExp(`<(/?)${tag}\\b[^>]*>`, "gi")
      same.lastIndex = end
      end = src.length
      let depth = 1
      let s: RegExpExecArray | null
      while ((s = same.exec(src)) !== null) {
        if (s[1]) depth--
        else if (!s[0].endsWith("/>")) depth++
        if (depth === 0) {
          end = same.lastIndex
          break
        }
      }
    }
    kept.push(src.slice(from, m.index))
    from = end
    open.lastIndex = end
  }
  kept.push(src.slice(from))
  return kept.join("")
}

/** Inline HTML -> single-line text. */
export function clean(html: string): string {
  return decodeHtmlEntities(visibleHtml(html).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim())
}

/** Block HTML -> text that keeps paragraph / list-item / heading breaks. */
export function htmlToText(html: string): string {
  const withBreaks = visibleHtml(html)
    .replace(/\s+/g, " ")
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<li\b[^>]*>/gi, "\n- ")
    .replace(/<\/(p|li|ul|ol|div|h\d)>/gi, "\n")
  return withBreaks
    .split("\n")
    .map((line) => {
      const bullet = line.trimStart().startsWith("- ")
      const text = clean(line.replace(/^\s*- /, ""))
      return text ? (bullet ? `- ${text}` : text) : ""
    })
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    // <li> opens and </li> closes a line, which double-spaces lists: keep bullets tight.
    .replace(/(^- [^\n]*)\n\n(?=- )/gm, "$1\n")
    .trim()
}

/**
 * Extract the inner HTML of the first <div> whose opening tag matches `openRe`,
 * tracking nested <div> depth so the whole block is returned.
 */
export function extractDiv(html: string, openRe: RegExp): string | null {
  const open = openRe.exec(html)
  if (!open) return null
  let i = open.index + open[0].length
  let depth = 1
  while (depth > 0 && i < html.length) {
    const nextOpen = html.indexOf("<div", i)
    const nextClose = html.indexOf("</div>", i)
    if (nextClose === -1) return null
    if (nextOpen !== -1 && nextOpen < nextClose) {
      depth++
      i = nextOpen + 4
    } else {
      depth--
      i = nextClose + 6
    }
  }
  return html.slice(open.index + open[0].length, i - 6)
}

// ---------------------------------------------------------------------------
// Search (JSON API)
// ---------------------------------------------------------------------------

const MODALITY_LABEL: Record<string, string> = {
  fully_remote: "Remote (anywhere)",
  remote_local: "Remote (region-restricted)",
  temporarily_remote: "Remote (temporary)",
  hybrid: "Hybrid",
  no_remote: "On-site",
}

/** Remote-filter groups for --remote (client-side; the API exposes no such parameter). */
export const REMOTE_GROUPS: Record<string, string[]> = {
  remote: ["fully_remote", "remote_local", "temporarily_remote"],
  anywhere: ["fully_remote"],
  hybrid: ["hybrid"],
  onsite: ["no_remote"],
}

type Json = Record<string, any>

function expandedName(rel: unknown): string | null {
  const data = (rel as Json | undefined)?.data
  const name = data?.attributes?.name
  return typeof name === "string" && name.trim() ? name.trim() : null
}

function isoDate(epochSeconds: unknown): string | null {
  if (typeof epochSeconds !== "number" || !Number.isFinite(epochSeconds)) return null
  return new Date(epochSeconds * 1000).toISOString().slice(0, 10)
}

/**
 * Map one API search hit to a JobCard. Returns null for a hit without an id or
 * title, so one malformed record cannot break the rest.
 */
export function mapSearchHit(hit: unknown): JobCard | null {
  if (!hit || typeof hit !== "object") return null
  const h = hit as Json
  const a: Json = h.attributes ?? {}
  const id = typeof h.id === "string" ? h.id : null
  const title = typeof a.title === "string" ? clean(a.title) : ""
  if (!id || !title) return null

  const countries: string[] = Array.isArray(a.countries) ? a.countries.filter((c: unknown) => typeof c === "string") : []
  const realCountries = countries.filter((c) => c.toLowerCase() !== "remote")
  const modality = typeof a.remote_modality === "string" ? a.remote_modality : null
  const label = modality ? MODALITY_LABEL[modality] ?? modality : null
  const location = [label, realCountries.join(", ")].filter(Boolean).join(" · ") || null

  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null)
  const publicUrl = typeof h.links?.public_url === "string" ? h.links.public_url : null

  return {
    id,
    title,
    company: expandedName(a.company),
    location,
    date: isoDate(a.published_at),
    url: publicUrl && publicUrl.startsWith(`${BASE_URL}/`) ? publicUrl : `${JOB_URL}/${id}`,
    remoteModality: modality,
    countries,
    seniority: expandedName(a.seniority),
    modality: expandedName(a.modality),
    category: typeof a.category_name === "string" ? a.category_name : null,
    salaryMin: num(a.min_salary),
    salaryMax: num(a.max_salary),
  }
}

export function parseSearchResponse(body: string): { cards: JobCard[]; totalPages: number | null } {
  let parsed: Json
  try {
    parsed = JSON.parse(body)
  } catch {
    throw new Error("Search API returned a non-JSON response")
  }
  const data = Array.isArray(parsed?.data) ? parsed.data : []
  const cards = data.map(mapSearchHit).filter((c: JobCard | null): c is JobCard => c !== null)
  const tp = parsed?.meta?.total_pages
  return { cards, totalPages: typeof tp === "number" ? tp : null }
}

// ---------------------------------------------------------------------------
// Detail (public HTML page)
// ---------------------------------------------------------------------------

export function parseJobDetail(html: string, fallbackId: string): JobDetail {
  const canonical = html.match(/<link[^>]+href="([^"]+)"[^>]*rel="canonical"/i)?.[1] ??
    html.match(/<link[^>]+rel="canonical"[^>]*href="([^"]+)"/i)?.[1] ?? null
  const url = canonical && canonical.startsWith(`${BASE_URL}/`) ? decodeHtmlEntities(canonical) : `${JOB_URL}/${fallbackId}`
  const id = url.split("?")[0].replace(/\/+$/, "").split("/").pop() || fallbackId

  const titleHtml = html.match(/itemprop="title"[^>]*>([\s\S]*?)<\/span>/i)?.[1]
  const companyHtml = html.match(/<h1[\s\S]*?class="fake-hidden[^"]*"[^>]*>\s*in\s+([\s\S]*?)<\/span>/i)?.[1]
  const locationSpan = html.match(/<span class="location">([\s\S]*?)<\/span>\s*<\/span>/i)?.[1] ?? null
  const policyAttr = locationSpan?.match(/title="([^"]*)"/i)?.[1] ?? null

  // The "Remote work policy" section repeats the policy as visible text.
  let remotePolicy = policyAttr ? clean(decodeHtmlEntities(policyAttr)) : null
  if (!remotePolicy) {
    const sect = html.match(/<h2>\s*Remote work policy\s*<\/h2>([\s\S]*?)<\/div>/i)?.[1]
    if (sect) remotePolicy = clean(sect) || null
  }

  const applicantCountries = Array.from(
    html.matchAll(/itemprop="applicantLocationRequirements"[\s\S]*?<meta content="([^"]*)" itemprop="name"/gi),
  ).map((m) => clean(m[1])).filter(Boolean)

  const seniority = html.match(/itemprop="qualifications"[^>]*>([\s\S]*?)<\/span>/i)?.[1]
  const employmentType = html.match(/itemprop="employmentType"[^>]*>([\s\S]*?)<\/span>/i)?.[1]
  const datePosted = html.match(/<time[^>]*datetime="([^"]+)"[^>]*itemprop="datePosted"/i)?.[1] ??
    html.match(/itemprop="datePosted"[^>]*datetime="([^"]+)"/i)?.[1] ?? null

  const bodyHtml = extractDiv(html, /<div[^>]*id="job-body"[^>]*>/i)
  const description = bodyHtml ? htmlToText(bodyHtml) || null : null

  return {
    id,
    title: titleHtml ? clean(titleHtml) || "(untitled)" : "(untitled)",
    company: companyHtml ? clean(companyHtml) || null : null,
    location: locationSpan ? clean(locationSpan) || null : null,
    date: datePosted ? datePosted.slice(0, 10) : null,
    url,
    remotePolicy,
    applicantCountries: [...new Set(applicantCountries)],
    seniority: seniority ? clean(seniority) || null : null,
    employmentType: employmentType ? clean(employmentType) || null : null,
    description,
  }
}

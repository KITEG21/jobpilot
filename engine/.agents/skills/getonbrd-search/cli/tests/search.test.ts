// Live smoke tests: hit the real Get on Board endpoints with a handful of requests.
import { describe, expect, test } from "bun:test"
import { parseJSON, runCLI } from "./helpers"

interface SearchOut {
  meta: { count: number; page: number }
  results: { id: string; title: string; company: string | null; location: string | null; date: string | null; url: string }[]
}

describe("search (live)", () => {
  test("returns real results with id/title/url", async () => {
    const out = parseJSON<SearchOut>(await runCLI(["search", "-q", ".NET", "--limit", "5"]))
    expect(out.meta.page).toBe(1)
    expect(out.results.length).toBeGreaterThanOrEqual(1)
    for (const r of out.results) {
      expect(r.id).toBeTruthy()
      expect(r.title).toBeTruthy()
      expect(r.title).not.toMatch(/<|&amp;/)
      expect(r.url.startsWith("https://www.getonbrd.com/")).toBe(true)
      if (r.date !== null) expect(r.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
      for (const k of ["company", "location", "date"]) expect(k in r).toBe(true)
    }
  })
})

describe("detail (live)", () => {
  test("fetches a posting found by search", async () => {
    const out = parseJSON<SearchOut>(await runCLI(["search", "-q", ".NET", "--limit", "1"]))
    const id = out.results[0].id
    const det = parseJSON<{ id: string; title: string; description: string | null }>(await runCLI(["detail", id]))
    expect(det.title).toBeTruthy()
    expect(det.title).not.toBe("(untitled)")
    expect(det.description && det.description.length).toBeGreaterThan(100)
    expect(det.description).not.toMatch(/<\/?(div|li|p)\b/)
  })

  test("unknown slug exits 1 with NOT_FOUND on stderr", async () => {
    const r = await runCLI(["detail", "nonexistent-job-zzzz-remote"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("NOT_FOUND")
    expect(r.stdout).toBe("")
  })
})

describe("argument errors", () => {
  test("bogus flag exits 1 with UNKNOWN_FLAG", async () => {
    const r = await runCLI(["search", "-q", ".NET", "--bogus", "x"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("UNKNOWN_FLAG")
  })

  test("missing --query exits 1 with NO_QUERY", async () => {
    const r = await runCLI(["search"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("NO_QUERY")
  })

  test("bad --remote value exits 1", async () => {
    const r = await runCLI(["search", "-q", ".NET", "--remote", "mars"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ARG")
  })

  test("detail rejects a non-getonbrd URL", async () => {
    const r = await runCLI(["detail", "https://jobs.lever.co/acme/123-remote"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ID")
  })
})

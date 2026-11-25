#!/usr/bin/env bun
// Self-contained CLI for searching Get on Board (getonbrd.com), a LATAM tech
// job board. Zero runtime dependencies: runs anywhere `bun` is available.
//
// Personal use only. Get on Board's robots.txt allows general crawling but
// publishes content signals "search=yes, ai-train=no, use=reference": keep
// volume low, never use the data for model training, and do not use this
// commercially or for bulk collection. Run it on your own responsibility.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"
import { REMOTE_GROUPS } from "./helpers.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", n: "limit" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      if (next === undefined || next.startsWith("-")) {
        flags[key] = true
      } else {
        flags[key] = next
        i++
      }
    } else {
      ;(flags._ as string[]).push(a)
    }
  }
  return flags
}

const HELP = `getonbrd-cli — search tech jobs on Get on Board (getonbrd.com, LATAM)

USAGE
  bun run src/cli.ts search --query "<keywords>" [flags]
  bun run src/cli.ts detail <slug|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords (role, skill, stack). REQUIRED. Location is not a
                          parameter: filter with --remote, or put a country in the query.
  --jobage <days>         Posted within N days (client-side filter on the returned page).
  --remote <mode>         remote | anywhere | hybrid | onsite (client-side filter).
                          remote = any remote modality; anywhere = fully_remote only
                          (no country-of-residence restriction).
  --page <n>              1-indexed page (25 results/page). Default 1.
  --limit, -n <n>         Cap results emitted (client-side).
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q ".NET" --format table
  bun run src/cli.ts search -q "backend" --remote anywhere --jobage 14 --format table
  bun run src/cli.ts search -q "desarrollador C#" --remote remote --limit 10
  bun run src/cli.ts search -q "AI engineer" --jobage 30 --format plain
  bun run src/cli.ts detail senior-net-backend-engineer-modern-platform-niuro-remote --format plain

Personal use only — keep volume low; Get on Board content signals: ai-train=no.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "jobage", "remote", "page", "limit", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

function err(error: string, code: string): number {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
  return 1
}

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const cmd = (flags._ as string[])[0]

  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }

  // Reject unknown flags instead of silently discarding them: a discarded
  // filter changes what the search returns with no error.
  const knownFlags = KNOWN_FLAGS[cmd]
  if (knownFlags) {
    for (const key of Object.keys(flags)) {
      if (key === "_" || knownFlags.has(key)) continue
      return err(
        `unknown flag --${key} for '${cmd}' - flags are never silently ignored, because a discarded filter changes what the search returns; see --help for the supported flags`,
        "UNKNOWN_FLAG",
      )
    }
  }

  const intFlag = (name: string, raw: string | boolean | string[]): number | null => {
    const val = typeof raw === "string" ? Number(raw.trim()) : NaN
    if (!Number.isInteger(val) || val < 1) {
      err(`--${name} must be a whole number of at least 1, got "${raw}"`, "BAD_ARG")
      return null
    }
    return val
  }

  if (cmd === "search") {
    if (typeof flags.query !== "string" || !flags.query.trim()) {
      return err('the --query/-q flag is required and needs a non-empty value (e.g. -q ".NET")', "NO_QUERY")
    }
    const fmt = flags.format !== undefined ? String(flags.format) : "json"
    if (!["json", "table", "plain"].includes(fmt)) {
      return err(`--format must be one of json|table|plain, got "${fmt}"`, "BAD_ARG")
    }
    if (flags.remote !== undefined && (typeof flags.remote !== "string" || !(flags.remote.toLowerCase() in REMOTE_GROUPS))) {
      const got = typeof flags.remote === "string" ? `"${flags.remote}"` : "no value"
      return err(`--remote must be one of ${Object.keys(REMOTE_GROUPS).join("|")}, got ${got}`, "BAD_ARG")
    }
    const opts: SearchOpts = { query: flags.query.trim(), page: 1, format: fmt as SearchOpts["format"] }
    if (flags.jobage !== undefined) {
      const v = intFlag("jobage", flags.jobage)
      if (v === null) return 1
      opts.jobage = v
    }
    if (flags.page !== undefined) {
      const v = intFlag("page", flags.page)
      if (v === null) return 1
      opts.page = v
    }
    if (flags.limit !== undefined) {
      const v = intFlag("limit", flags.limit)
      if (v === null) return 1
      opts.limit = v
    }
    if (typeof flags.remote === "string") opts.remote = flags.remote.toLowerCase()
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return err("detail requires a <slug|url>", "NO_ID")
    const fmt = flags.format !== undefined ? String(flags.format) : "json"
    if (!["json", "plain"].includes(fmt)) {
      return err(`--format must be one of json|plain, got "${fmt}"`, "BAD_ARG")
    }
    const opts: DetailOpts = { id, format: fmt as DetailOpts["format"] }
    return runDetail(opts)
  }

  return err(`Unknown command "${cmd}"`, "BAD_CMD")
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n",
    )
    process.exit(1)
  })

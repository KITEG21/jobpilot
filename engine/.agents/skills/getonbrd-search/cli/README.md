# getonbrd-cli

Zero-dependency Bun CLI for [Get on Board](https://www.getonbrd.com) (LATAM tech jobs).

- `search` — public JSON search API (`/api/v0/search/jobs`), with client-side `--jobage` and `--remote` filters
- `detail` — public job page, parsed for description, remote policy and eligible applicant countries

```bash
bun install            # dev types only (typescript, @types/bun); no runtime dependencies
bun run src/cli.ts search -q ".NET" --format table
bun run src/cli.ts detail <slug> --format plain
bun run typecheck
bun run test           # offline parser tests + a few live smoke requests
```

No parsing library is used: search is JSON, and the detail page's fields are anchored on
stable schema.org microdata (`itemprop=...`). See `../url-reference.md` for the anchors.

Personal use only — keep volume low; the site's content signals say `ai-train=no`.

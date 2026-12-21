import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api } from "../../lib/api";
import type { KeywordMatch, Priority } from "./types";

/** A saved optimizer result (GET → 404 = none yet) and the call that regenerates it. */
export function useSaved<T>(path: string, key: string) {
  const qc = useQueryClient();
  const saved = useQuery({ queryKey: ["optimizer", key], queryFn: () => api.get<T>(path).catch(() => null) });
  const run = useMutation({
    mutationFn: (body: unknown = {}) => api.post<T>(path, body),
    onSuccess: (data) => qc.setQueryData(["optimizer", key], data),
  });
  return { data: saved.data ?? null, loading: saved.isLoading, run };
}

export const PRIORITY_STYLE: Record<string, string> = {
  high: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  low: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
};
const PRIORITY_LABEL: Record<string, string> = { high: "High", medium: "Medium", low: "Low" };

export function PriorityBadge({ priority }: { priority: Priority }) {
  return <span className={`badge ${PRIORITY_STYLE[priority]}`}>{PRIORITY_LABEL[priority]}</span>;
}

function tone(score: number, max = 100) {
  const pct = (100 * score) / max;
  return pct >= 80 ? "bg-emerald-500" : pct >= 50 ? "bg-amber-500" : "bg-red-500";
}

/** A labelled bar: score out of max, with an optional "after" marker for before/after comparisons. */
export function Meter({ label, score, max = 100, after, hint }: { label: ReactNode; score: number; max?: number; after?: number | null; hint?: string }) {
  return (
    <div title={hint}>
      <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
        <span>{label}</span>
        <span className="tabular-nums">
          <b>{score}</b>
          <span className="muted">/{max}</span>
          {after != null && after !== score && (
            <span className={after > score ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"}> → {after}</span>
          )}
        </span>
      </div>
      <div className="relative h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
        <div className={`h-full rounded-full ${tone(score, max)}`} style={{ width: `${(100 * score) / max}%` }} />
        {after != null && after > score && (
          <div className="absolute top-0 h-full rounded-r-full bg-emerald-500/35" style={{ left: `${(100 * score) / max}%`, width: `${(100 * (after - score)) / max}%` }} />
        )}
      </div>
    </div>
  );
}

export function BigScore({ score, max = 100, caption }: { score: number; max?: number; caption: ReactNode }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="text-3xl font-semibold tabular-nums">{score}</span>
      <span className="muted">/{max} · {caption}</span>
    </div>
  );
}

export function KeywordChips({ match, label = "in your CV" }: { match: KeywordMatch; label?: string }) {
  if (!match.total) return null;
  return (
    <div>
      <div className="label">Keywords {label}: {match.matched}/{match.total}{match.score != null && ` (${match.score}%)`}</div>
      <div className="flex flex-wrap gap-1">
        {match.rows.map((r) => (
          <span key={r.term} className={`badge ${r.count ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" : "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300"}`}>
            {r.count ? `${r.term} ×${r.count}` : `missing: ${r.term}`}
          </span>
        ))}
      </div>
    </div>
  );
}

const COVERAGE_GROUPS = [
  { id: "added", title: "Added by tailoring", note: "Your profile supported them; the tailored CV now says them",
    dot: "bg-emerald-500", chip: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" },
  { id: "kept", title: "Already in your CV", note: "Your master CV had them; the tailored one keeps them",
    dot: "bg-sky-500", chip: "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300" },
  { id: "lost", title: "Dropped while tailoring", note: "Your master CV had them, the tailored one does not: ask for them back below",
    dot: "bg-amber-500", chip: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300" },
  { id: "missing", title: "Still missing", note: "Nothing in your profile backs them, so they were not invented. Add them to your profile only if they are true",
    dot: "bg-slate-300 dark:bg-slate-600", chip: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300" },
] as const;

/** How many of the posting's keywords the master CV and the tailored CV mention, and which ones changed. */
export function KeywordCoverage({ before, after }: { before: KeywordMatch; after: KeywordMatch }) {
  if (!after.total) return null;
  const had = new Set(before.rows.filter((r) => r.count).map((r) => r.term));
  const groups: Record<string, string[]> = { added: [], kept: [], lost: [], missing: [] };
  for (const r of after.rows) groups[r.count ? (had.has(r.term) ? "kept" : "added") : had.has(r.term) ? "lost" : "missing"].push(r.term);
  const total = after.total;
  const gained = after.matched - before.matched;
  const pct = (n: number) => `${(100 * n) / total}%`;

  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 p-3 dark:border-slate-800">
      <div>
        <h5 className="font-semibold">Keywords from the posting</h5>
        <p className="muted text-xs">
          The posting asks for {total} keywords. Recruiters and ATS filters look for them, so the more your CV mentions (truthfully), the better.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="rounded-xl bg-slate-100 px-3 py-2 dark:bg-slate-800/60">
          <div className="muted text-xs">Your master CV</div>
          <div className="tabular-nums"><b className="text-lg">{before.matched}</b><span className="muted">/{total}</span></div>
        </div>
        <svg viewBox="0 0 20 20" className="muted size-4" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
          <path d="M4 10h12m-4-4 4 4-4 4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <div className="rounded-xl bg-emerald-50 px-3 py-2 dark:bg-emerald-950/40">
          <div className="muted text-xs">Tailored CV</div>
          <div className="tabular-nums"><b className="text-lg">{after.matched}</b><span className="muted">/{total}</span></div>
        </div>
        <span className={`badge ${gained > 0 ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" : gained < 0 ? "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300" : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"}`}>
          {gained > 0 ? `+${gained} keyword${gained === 1 ? "" : "s"}` : gained < 0 ? `${gained} keyword${gained === -1 ? "" : "s"}` : "No change"}
        </span>
      </div>

      <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800" role="img"
        aria-label={`${groups.kept.length} kept, ${groups.added.length} added, ${groups.lost.length} dropped, ${groups.missing.length} missing of ${total}`}>
        {(["kept", "added", "lost"] as const).map((id) => {
          const g = COVERAGE_GROUPS.find((x) => x.id === id)!;
          return groups[id].length ? <div key={id} className={`h-full ${g.dot}`} style={{ width: pct(groups[id].length) }} title={`${g.title}: ${groups[id].length}`} /> : null;
        })}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        {COVERAGE_GROUPS.filter((g) => groups[g.id].length).map((g) => (
          <div key={g.id}>
            <div className="flex items-center gap-1.5 text-xs font-medium">
              <span className={`size-2 rounded-full ${g.dot}`} />
              {g.title} <span className="muted">({groups[g.id].length})</span>
            </div>
            <p className="muted mb-1 text-xs">{g.note}</p>
            <div className="flex flex-wrap gap-1">
              {groups[g.id].map((term) => <span key={term} className={`badge ${g.chip}`}>{term}</span>)}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function Warnings({ items, title = "Check before using: may not be in your sources" }: { items?: string[]; title?: string }) {
  if (!items?.length) return null;
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
      <b>⚠ {title}</b>
      <ul className="mt-1 list-disc pl-5">{items.map((w, i) => <li key={i}>{w}</li>)}</ul>
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      className="btn-ghost !h-7 !px-2.5 text-xs"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          /* clipboard blocked */
        }
      }}
    >
      {copied ? "✓ Copied" : label}
    </button>
  );
}

export function TextBlock({ label, text, muted, copy, mono }: { label: string; text: string; muted?: boolean; copy?: boolean; mono?: boolean }) {
  return (
    <div className={`rounded-xl p-3 text-sm ${muted ? "bg-slate-100 text-slate-600 dark:bg-slate-800/60 dark:text-slate-400" : "border border-indigo-200/70 bg-indigo-50/50 dark:border-indigo-500/20 dark:bg-indigo-500/5"}`}>
      <div className="mb-1 flex items-center justify-between gap-2">
        <span className="text-xs font-medium tracking-wide uppercase opacity-70">{label}</span>
        {copy && <CopyButton text={text} />}
      </div>
      <p className={`whitespace-pre-wrap break-words ${mono ? "font-mono text-xs" : ""}`}>{text}</p>
    </div>
  );
}

export function download(name: string, text: string, type = "text/markdown") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");

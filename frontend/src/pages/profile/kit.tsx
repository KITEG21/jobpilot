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
const PRIORITY_LABEL: Record<string, string> = { high: "Alta", medium: "Media", low: "Baja" };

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

export function KeywordChips({ match, label = "en tu CV" }: { match: KeywordMatch; label?: string }) {
  if (!match.total) return null;
  return (
    <div>
      <div className="label">Palabras clave {label}: {match.matched}/{match.total}{match.score != null && ` (${match.score}%)`}</div>
      <div className="flex flex-wrap gap-1">
        {match.rows.map((r) => (
          <span key={r.term} className={`badge ${r.count ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" : "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300"}`}>
            {r.count ? `${r.term} ×${r.count}` : `falta: ${r.term}`}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Warnings({ items, title = "Revisa antes de usarlo: puede no estar en tus fuentes" }: { items?: string[]; title?: string }) {
  if (!items?.length) return null;
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
      <b>⚠ {title}</b>
      <ul className="mt-1 list-disc pl-5">{items.map((w, i) => <li key={i}>{w}</li>)}</ul>
    </div>
  );
}

export function CopyButton({ text, label = "Copiar" }: { text: string; label?: string }) {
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
      {copied ? "✓ Copiado" : label}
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

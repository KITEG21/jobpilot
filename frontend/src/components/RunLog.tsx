import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type RunEvent } from "../lib/api";
import { Markdown } from "./Markdown";

const KIND_STYLE: Record<string, string> = {
  info: "text-sky-600 dark:text-sky-400",
  tool: "text-slate-500 font-mono text-xs",
  error: "text-red-600 dark:text-red-400",
  result: "text-emerald-700 dark:text-emerald-400 font-medium",
  text: "",
};

const base = (path: string) => path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;

function host(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/** "Bash python tools/rank_state.py …" → "rank_state.py"; a portal CLI → "the jobindex search". */
function command(cmd: string) {
  const portal = cmd.match(/\.agents\/skills\/([\w-]+?)(?:-search)?\//);
  if (portal) return `the ${portal[1]} search`;
  const script = cmd.match(/[\w./\\-]+\.(?:py|ts|js|sh|ps1)\b/);
  if (script) return base(script[0]);
  return cmd.trim().split(/\s+/)[0] || "a command";
}

/** A tool call as a short, human step ("Reading main_acme.tex"); the raw call stays in the details. */
function toolStep(text: string) {
  const [name = "", ...rest] = text.split(" ");
  const hint = rest.join(" ").trim();
  if (name === "Read") return hint ? `Reading ${base(hint)}` : "Reading a file";
  if (name === "Write") return hint ? `Writing ${base(hint)}` : "Writing a file";
  if (name === "Edit" || name === "MultiEdit" || name === "NotebookEdit") return hint ? `Editing ${base(hint)}` : "Editing a file";
  if (name === "Bash" || name === "PowerShell") return `Running ${command(hint)}`;
  if (name === "WebSearch") return "Searching the web";
  if (name === "WebFetch") return host(hint) ? `Reading ${host(hint)}` : "Reading a web page";
  if (name === "Grep" || name === "Glob") return "Looking through the files";
  if (name === "Task" || name === "Agent") return hint ? `Delegating: ${hint}` : "Delegating to a helper agent";
  if (name === "TodoWrite") return "Planning the next steps";
  if (name === "Skill") return "Loading a skill";
  if (/browser|playwright/i.test(name)) return "Working in the browser";
  return `Using ${name.replace(/^mcp__[^_]+__/, "").replace(/_/g, " ")}`;
}

/** The first line of the agent's own words, without Markdown, as the current step. */
function firstLine(text: string) {
  const line = text.split("\n").map((l) => l.replace(/[#*_`>]+/g, "").trim()).find(Boolean) ?? "";
  return line.length > 110 ? `${line.slice(0, 107)}…` : line;
}

function step(e: RunEvent): string | null {
  if (e.kind === "tool") return toolStep(e.text);
  if (e.kind === "info") return e.text.startsWith("Session ") ? "Starting the agent…" : e.text;
  if (e.kind === "text") return firstLine(e.text) || null;
  return null;
}

function duration(seconds: number) {
  const s = Math.max(0, Math.round(seconds));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}

/** A run, streamed over SSE: its current step while it works, its outcome when done, and the full log on demand.
 *  Invalidates queries when it ends. */
export function RunLog({ runId, onEnd, compact }: { runId: number; onEnd?: (status: string) => void; compact?: boolean }) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [status, setStatus] = useState<string>("running");
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const box = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();

  useEffect(() => {
    setEvents([]);
    setStatus("running");
    const source = new EventSource(`/api/runs/${runId}/events`);
    source.onmessage = (e) => setEvents((prev) => [...prev, JSON.parse(e.data)]);
    source.addEventListener("end", (e) => {
      const s = JSON.parse((e as MessageEvent).data).status;
      setStatus(s);
      source.close();
      qc.invalidateQueries();
      onEnd?.(s);
    });
    source.onerror = () => source.close();
    return () => source.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  const running = status === "running";
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [running]);

  useEffect(() => {
    if (open) box.current?.scrollTo({ top: box.current.scrollHeight });
  }, [events, open]);

  const sessionId = events.find((e) => e.session_id)?.session_id;
  const current = [...events].reverse().map(step).find(Boolean) ?? "Getting started…";
  const outcome = [...events].reverse().find((e) => e.kind === "result" || e.kind === "error");
  const cost = [...events].reverse().find((e) => e.cost_usd != null)?.cost_usd;
  const started = events[0]?.t;
  const elapsed = started ? (running ? now : events[events.length - 1].t) - started : 0;
  const steps = events.filter((e) => e.kind === "tool" || e.kind === "info").length;
  const title = { succeeded: "Done", failed: "Something went wrong", cancelled: "Cancelled" }[status] ?? status;

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white/70 px-3 py-2.5 shadow-soft dark:border-slate-800 dark:bg-slate-900/60">
        {running ? <Spinner /> : <Outcome status={status} />}
        <div className="min-w-0 flex-1" aria-live="polite">
          {running ? (
            <p key={current} className="text-shimmer animate-fade-in truncate text-sm font-medium">{current}</p>
          ) : (
            <p className="text-sm font-medium">{title}</p>
          )}
          <p className="muted text-xs">
            {running ? "Working" : "Took"} {duration(elapsed)}
            {steps > 0 && ` · ${steps} step${steps === 1 ? "" : "s"}`}
            {cost != null && ` · $${cost.toFixed(3)}`}
          </p>
        </div>
        {running && (
          <button className="btn-danger !py-0.5" onClick={() => api.post(`/runs/${runId}/cancel`)}>
            Cancel
          </button>
        )}
      </div>

      {!running && outcome?.text && (
        <div
          className={`animate-fade-in overflow-y-auto rounded-xl px-3 py-2 text-sm ${compact ? "max-h-64" : "max-h-[50vh]"} ${
            outcome.kind === "error" || status === "failed"
              ? "bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-300"
              : "bg-emerald-50/70 dark:bg-emerald-950/30"
          }`}
        >
          <Markdown>{outcome.text}</Markdown>
        </div>
      )}

      <button
        className="muted flex items-center gap-1 text-xs transition-colors hover:text-slate-700 dark:hover:text-slate-200"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        <svg viewBox="0 0 20 20" className={`size-3.5 transition-transform ${open ? "rotate-90" : ""}`} fill="currentColor" aria-hidden>
          <path d="M7.2 4.2a.75.75 0 0 1 1.06 0l5.25 5.25a.75.75 0 0 1 0 1.06L8.26 15.8a.75.75 0 1 1-1.06-1.06L11.94 10 7.2 5.26a.75.75 0 0 1 0-1.06Z" />
        </svg>
        {open ? "Hide details" : "Show details"}
        {events.length > 0 && <span className="opacity-70">({events.length})</span>}
      </button>

      {open && (
        <div
          ref={box}
          className={`animate-fade-in overflow-y-auto rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-950 ${compact ? "max-h-64" : "max-h-[60vh]"}`}
        >
          {sessionId && <p className="muted mb-1 font-mono text-xs">session {sessionId}</p>}
          {events.length === 0 && <p className="muted">Waiting for output…</p>}
          {events.map((e, i) => (
            <div key={i} className={`whitespace-pre-wrap break-words py-0.5 ${KIND_STYLE[e.kind] ?? ""}`}>
              {e.kind === "tool" ? `→ ${e.text}` : e.text}
              {e.cost_usd != null && <span className="muted"> · ${e.cost_usd.toFixed(3)}</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A gradient ring orbiting a breathing core. */
function Spinner() {
  return (
    <span className="relative grid size-8 shrink-0 place-items-center" role="status" aria-label="Working">
      <span className="absolute inset-0 animate-orbit rounded-full bg-[conic-gradient(from_0deg,transparent_0deg,var(--color-sky-400)_140deg,var(--color-indigo-500)_300deg,transparent_360deg)] [mask:radial-gradient(farthest-side,transparent_calc(100%-3px),#000_calc(100%-3px))]" />
      <span className="size-2.5 animate-breathe rounded-full bg-indigo-500 shadow-glow" />
    </span>
  );
}

function Outcome({ status }: { status: string }) {
  const ok = status === "succeeded";
  const failed = status === "failed";
  return (
    <span
      className={`grid size-8 shrink-0 animate-pop-in place-items-center rounded-full ${
        ok
          ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/50 dark:text-emerald-300"
          : failed
            ? "bg-red-100 text-red-700 dark:bg-red-900/50 dark:text-red-300"
            : "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
      }`}
    >
      <svg viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        {ok ? <path d="m5 10.5 3.2 3L15 6.5" /> : failed ? <path d="M6 6l8 8M14 6l-8 8" /> : <path d="M6 10h8" />}
      </svg>
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const style =
    status === "running"
      ? "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300"
      : status === "succeeded"
        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300"
        : status === "cancelled"
          ? "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
          : "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300";
  const label = { running: "Running", succeeded: "Completed", failed: "Failed", cancelled: "Cancelled" }[status] ?? status;
  return (
    <span className={`badge ${style}`}>
      <span className={`size-1.5 rounded-full bg-current ${status === "running" ? "animate-pulse" : "opacity-70"}`} />
      {label}
    </span>
  );
}

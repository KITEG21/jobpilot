import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type RunEvent } from "../lib/api";

const KIND_STYLE: Record<string, string> = {
  info: "text-sky-600 dark:text-sky-400",
  tool: "text-slate-500 font-mono text-xs",
  error: "text-red-600 dark:text-red-400",
  result: "text-emerald-700 dark:text-emerald-400 font-medium",
  text: "",
};

/** Live log of a run, streamed over SSE; invalidates queries when it ends. */
export function RunLog({ runId, onEnd, compact }: { runId: number; onEnd?: (status: string) => void; compact?: boolean }) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [status, setStatus] = useState<string>("running");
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

  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight });
  }, [events]);

  const sessionId = events.find((e) => e.session_id)?.session_id;

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm">
        <StatusBadge status={status} />
        {sessionId && <span className="muted font-mono text-xs">session {sessionId}</span>}
        {status === "running" && (
          <button className="btn-danger ml-auto !py-0.5" onClick={() => api.post(`/runs/${runId}/cancel`)}>
            Cancel
          </button>
        )}
      </div>
      <div
        ref={box}
        className={`overflow-y-auto rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-950 ${compact ? "max-h-64" : "max-h-[60vh]"}`}
      >
        {events.length === 0 && <p className="muted">Waiting for output…</p>}
        {events.map((e, i) => (
          <div key={i} className={`whitespace-pre-wrap break-words py-0.5 ${KIND_STYLE[e.kind] ?? ""}`}>
            {e.kind === "tool" ? `→ ${e.text}` : e.text}
            {e.cost_usd != null && <span className="muted"> · ${e.cost_usd.toFixed(3)}</span>}
          </div>
        ))}
      </div>
    </div>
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

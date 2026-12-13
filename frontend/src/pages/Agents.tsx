import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { RunLog, StatusBadge } from "../components/RunLog";
import { ErrorBox, PageHeader } from "../components/ui";
import { api, startWorkflow, type ProviderInfo, type Run } from "../lib/api";

const HINTS: Record<string, string> = {
  scrape: "optional: area (e.g. \"data\") or \"broad\"",
  rank: "optional: area, --all, --limit N",
  apply: "posting URL",
  interview: "company and role",
  outcome: "optional: company, \"followup\" or \"stale\"",
  expand: "optional: GitHub URL or another profile",
  "add-portal": "portal URL",
};

export default function AgentsPage() {
  const workflows = useQuery({ queryKey: ["workflows"], queryFn: () => api.get<{ command: string; label: string }[]>("/runs/workflows") });
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api.get<{ providers: ProviderInfo[] }>("/settings/ai") });
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.get<Run[]>("/runs?limit=40"), refetchInterval: 5000 });
  const [command, setCommand] = useState("scrape");
  const [args, setArgs] = useState("");
  const [provider, setProvider] = useState("");
  const [current, setCurrent] = useState<number | null>(null);

  const start = useMutation({
    mutationFn: (resume?: { command: string; session: string; provider: string }) =>
      resume
        ? startWorkflow(resume.command, args, resume.provider, resume.session)
        : startWorkflow(command, args, provider || undefined),
    onSuccess: (r) => setCurrent(r.id),
  });

  const agents = ai.data?.providers.filter((p) => p.kind === "cli") ?? [];
  const selectedRun = runs.data?.find((r) => r.id === current);

  return (
    <div>
      <PageHeader title="Agents" subtitle="Run the framework's workflows in the workspace with the CLI agent of your choice. Output streams live." />
      <div className="card mb-6">
        <form className="grid gap-3 md:grid-cols-[1fr_2fr_1fr_auto] md:items-end" onSubmit={(e) => { e.preventDefault(); start.mutate(undefined); }}>
          <div>
            <label className="label">Workflow</label>
            <select className="input" value={command} onChange={(e) => setCommand(e.target.value)}>
              {workflows.data?.map((w) => <option key={w.command} value={w.command}>{w.label}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Arguments</label>
            <input className="input" value={args} placeholder={HINTS[command] ?? ""} onChange={(e) => setArgs(e.target.value)} />
          </div>
          <div>
            <label className="label">Agent</label>
            <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
              <option value="">As per Settings</option>
              {agents.map((a) => <option key={a.id} value={a.id} disabled={!a.configured}>{a.label}{a.configured ? "" : " (not installed)"}</option>)}
            </select>
          </div>
          <button className="btn-primary" disabled={start.isPending}>Run</button>
        </form>
        <ErrorBox error={start.error} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <div className="card overflow-hidden !p-0">
          <h2 className="border-b border-slate-200/80 px-4 py-3 text-sm font-semibold dark:border-slate-800">History</h2>
          <ul className="max-h-[65vh] divide-y divide-slate-100 overflow-y-auto dark:divide-slate-800">
            {runs.data?.map((r) => (
              <li key={r.id}>
                <button className={`w-full px-4 py-3 text-left text-sm transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/50 ${current === r.id ? "bg-indigo-50/80 shadow-[inset_3px_0_0_var(--color-indigo-500)] dark:bg-indigo-500/10" : ""}`} onClick={() => setCurrent(r.id)}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium">{r.title}</span>
                    <StatusBadge status={r.status} />
                  </div>
                  <div className="muted text-xs">{new Date(r.started_at).toLocaleString()} · {r.provider ?? r.kind}</div>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <div className="card">
          {current ? (
            <>
              <RunLog key={current} runId={current} />
              {selectedRun?.session_id && selectedRun.status !== "running" && selectedRun.command && (
                <div className="mt-3 flex flex-wrap items-end gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
                  <p className="muted w-full">
                    Did the agent stop with a question? Type your answer in "Arguments" and continue the same session.
                  </p>
                  <button
                    className="btn-ghost"
                    onClick={() => start.mutate({ command: selectedRun.command!, session: selectedRun.session_id!, provider: selectedRun.provider! })}
                  >
                    Continue session
                  </button>
                </div>
              )}
            </>
          ) : (
            <p className="muted">Pick a run or launch a workflow.</p>
          )}
        </div>
      </div>
    </div>
  );
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox, PageHeader } from "../components/ui";
import { api, type ProviderInfo } from "../lib/api";

interface Task {
  task: string;
  label: string;
  providers: string[];
  default: string[];
}

export default function SettingsPage() {
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api.get<{ providers: ProviderInfo[]; tasks: Task[] }>("/settings/ai") });
  const [pings, setPings] = useState<Record<string, string>>({});
  const ping = useMutation({
    mutationFn: (id: string) => api.post<{ answer: string; model: string }>(`/settings/ai/ping/${id}`),
    onMutate: (id) => setPings((p) => ({ ...p, [id]: "testing…" })),
    onSuccess: (r, id) => setPings((p) => ({ ...p, [id]: `✓ ${r.answer} (${r.model})` })),
    onError: (e, id) => setPings((p) => ({ ...p, [id]: `✗ ${(e as Error).message}` })),
  });

  const ws = useQuery({ queryKey: ["workspace"], queryFn: () => api.get<{ path: string; ok: boolean; error: string | null }>("/settings/workspace") });
  const providers = ai.data?.providers ?? [];
  return (
    <div className="space-y-6">
      <PageHeader title="AI settings" subtitle="API keys are configured in backend/.env. CLI agents are detected on the PATH." />
      <ErrorBox error={ai.error} />
      <div className="card overflow-x-auto !p-0">
        <table className="w-full text-sm">
          <thead className="border-b border-slate-200 text-left text-xs text-slate-500 dark:border-slate-800">
            <tr><th className="px-4 py-3">Provider</th><th className="px-4 py-3">Type</th><th className="px-4 py-3">Model / path</th><th className="px-4 py-3">Status</th><th className="px-4 py-3" /></tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {providers.map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-3 font-medium">{p.label}</td>
                <td className="px-4 py-3">{p.kind === "api" ? "API" : "CLI"}</td>
                <td className="max-w-xs truncate px-4 py-3 font-mono text-xs" title={p.detail || p.model || ""}>{p.model ?? p.detail}</td>
                <td className="px-4 py-3">
                  {p.configured
                    ? <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">ready</span>
                    : <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{p.kind === "api" ? "no key" : "not installed"}</span>}
                </td>
                <td className="px-4 py-3 text-right">
                  {p.configured && <button className="btn-ghost !py-0.5" onClick={() => ping.mutate(p.id)}>Test</button>}
                  {pings[p.id] && <div className="mt-1 max-w-xs text-xs">{pings[p.id]}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <BrowserCard />

      <div className="card flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <h2 className="font-semibold">Your data</h2>
          <p className="muted mt-1">
            The tracker, postings, CVs, cover letters and profile live in <code className="font-mono text-xs break-all">{ws.data?.path ?? "workspace/"}</code>.
            The backup also includes your search profiles, sources and audits; restore it with <code className="font-mono text-xs">python -m app.cli import</code>.
          </p>
        </div>
        <a className="btn-primary" href="/api/settings/workspace/export" download>Export backup (.zip)</a>
      </div>

      <div>
        <h2 className="mb-1 text-lg font-semibold">AI per task</h2>
        <p className="muted mb-3">Order of preference: if one fails or is not configured, the next one is used.</p>
        <div className="grid gap-4 lg:grid-cols-2">
          {ai.data?.tasks.map((t) => <TaskRoute key={t.task} task={t} providers={providers} />)}
        </div>
      </div>
    </div>
  );
}

interface BrowserStatus {
  open: boolean;
  automated_open: boolean;
  profile_dir: string;
}

function BrowserCard() {
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["browser-setup"],
    queryFn: () => api.get<BrowserStatus>("/applications/browser"),
    refetchInterval: (q) => (q.state.data?.open ? 3000 : false),
  });
  const open = useMutation({
    mutationFn: () => api.post<BrowserStatus>("/applications/browser/open"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["browser-setup"] }),
  });
  const isOpen = status.data?.open;

  return (
    <div className="card space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-2xl">
          <h2 className="flex items-center gap-2 font-semibold">
            JobPilot browser
            {isOpen && <span className="badge bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300"><span className="size-1.5 animate-pulse rounded-full bg-current" />window open</span>}
          </h2>
          <p className="muted mt-1">
            "Apply" uses its own Chrome profile, separate from yours. Open it once like a normal Chrome to sign in
            with your Google account and have your saved passwords and "Sign in with Google" available on the portals.
          </p>
        </div>
        <button
          className="btn-primary"
          disabled={open.isPending || isOpen}
          onClick={() =>
            (!status.data?.automated_open || confirm("The open application window will be closed (you can use \"Re-read form\" afterwards). Continue?")) &&
            open.mutate()
          }
        >
          {isOpen ? "Window open" : "Open to sign in"}
        </button>
      </div>
      {isOpen && (
        <ol className="list-decimal space-y-1 rounded-xl bg-slate-100 py-3 pr-3 pl-8 text-sm dark:bg-slate-800/60">
          <li>In the window that opened, sign in with your Google account.</li>
          <li>Click the profile icon (top right) → <b>Turn on sync</b>, to bring in your saved passwords.</li>
          <li>If you like, also sign in to LinkedIn, Gupy or other portals.</li>
          <li><b>Close the window</b> when you are done: "Apply" cannot use the profile while it is open.</li>
        </ol>
      )}
      <p className="text-xs text-slate-500 dark:text-slate-400">
        That profile will keep your Google session and the synced passwords. JobPilot never reads or writes passwords:
        when a portal asks you to sign in, choosing Chrome's autofill is up to you.
      </p>
      <ErrorBox error={open.error || status.error} />
    </div>
  );
}

function TaskRoute({ task, providers }: { task: Task; providers: ProviderInfo[] }) {
  const qc = useQueryClient();
  const [route, setRoute] = useState<string[]>(task.providers);
  const save = useMutation({
    mutationFn: (r: string[]) => api.put(`/settings/ai/routes/${task.task}`, { providers: r }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ai"] }),
  });
  const eligible = providers.filter((p) => task.task !== "agent_workflows" || p.kind === "cli");
  const byId = Object.fromEntries(providers.map((p) => [p.id, p]));
  const move = (i: number, d: number) => {
    const next = [...route];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    setRoute(next);
  };
  const dirty = route.join() !== task.providers.join();

  return (
    <div className="card">
      <h3 className="mb-2 font-semibold">{task.label}</h3>
      <ol className="space-y-1">
        {route.map((id, i) => (
          <li key={id} className="flex items-center gap-2 text-sm">
            <span className="w-5 text-right text-slate-400">{i + 1}.</span>
            <span className={`flex-1 ${byId[id]?.configured ? "" : "text-slate-400 line-through"}`}>{byId[id]?.label ?? id}</span>
            <button className="btn-ghost !px-1.5 !py-0" disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
            <button className="btn-ghost !px-1.5 !py-0" disabled={i === route.length - 1} onClick={() => move(i, 1)}>↓</button>
            <button className="btn-ghost !px-1.5 !py-0" onClick={() => setRoute(route.filter((x) => x !== id))}>✕</button>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <select className="input !w-auto" value="" onChange={(e) => e.target.value && setRoute([...route, e.target.value])}>
          <option value="">Add…</option>
          {eligible.filter((p) => !route.includes(p.id)).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </select>
        <button className="btn-ghost" onClick={() => setRoute(task.default)}>Default</button>
        <button className="btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(route)}>Save</button>
      </div>
      <ErrorBox error={save.error} />
    </div>
  );
}

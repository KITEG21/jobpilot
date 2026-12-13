import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { RunLog } from "./RunLog";
import { ErrorBox } from "./ui";
import { api, fileUrl, type ProviderInfo } from "../lib/api";

type Doc = "cv" | "cover";

interface DocInfo {
  source: string | null;
  pdf: string | null;
  updated_at: string | null;
  versions: { id: string; created_at: string; pdf: string | null }[];
}

interface Documents {
  row: { id: number; company: string; role: string; status: string };
  cv: DocInfo | null;
  cover: DocInfo | null;
  posting: string | null;
  run_id: number | null;
}

const LABEL: Record<Doc, string> = { cv: "CV", cover: "Cover letter" };
const SUGGESTIONS = [
  "More concise",
  "Highlight measurable achievements",
  "More formal tone",
  "Put the most relevant experience for this role first",
  "Write it in Spanish",
];

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");

/** An application's CV and cover letter: preview, earlier versions, and redrafting with /redraft. */
export function DocumentsPanel({ rowId }: { rowId: number }) {
  const qc = useQueryClient();
  const docs = useQuery({ queryKey: ["documents", rowId], queryFn: () => api.get<Documents>(`/documents/${rowId}`) });
  const d = docs.data;
  const [tab, setTab] = useState<Doc>("cv");
  const [version, setVersion] = useState<string>("");
  const [runId, setRunId] = useState<number | null>(null);

  // Pick up a redraft that is still running (e.g. the dialog was closed and reopened)
  useEffect(() => {
    if (d?.run_id) setRunId(d.run_id);
  }, [d?.run_id]);
  useEffect(() => setVersion(""), [tab]);
  useEffect(() => {
    if (d && !d[tab] && d[tab === "cv" ? "cover" : "cv"]) setTab(tab === "cv" ? "cover" : "cv");
  }, [d, tab]);

  const restore = useMutation({
    mutationFn: (v: string) => api.post<Documents>(`/documents/${rowId}/restore`, { doc: tab, version: v }),
    onSuccess: (data) => {
      qc.setQueryData(["documents", rowId], data);
      setVersion("");
    },
  });

  if (!d) return <ErrorBox error={docs.error} />;
  if (!d.cv && !d.cover) return null;

  const info = d[tab];
  const shown = version ? info?.versions.find((v) => v.id === version)?.pdf : info?.pdf;
  const src = shown ? `${fileUrl(shown)}&t=${encodeURIComponent(version || info?.updated_at || "")}#view=FitH` : null;

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Documents</h3>
        <div role="tablist" className="inline-flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/70">
          {(["cv", "cover"] as Doc[]).map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              disabled={!d[t]}
              onClick={() => setTab(t)}
              className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition-all ${
                tab === t ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-700 dark:text-indigo-200" : "text-slate-500 hover:text-slate-800 disabled:opacity-40 dark:text-slate-400"
              }`}
            >
              {LABEL[t]}
            </button>
          ))}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select className="input !h-8 !w-auto !py-0 text-xs" value={version} onChange={(e) => setVersion(e.target.value)}>
              <option value="">Current version · {when(info?.updated_at ?? null)}</option>
              {info?.versions.map((v) => (
                <option key={v.id} value={v.id}>Earlier · {when(v.created_at)}</option>
              ))}
            </select>
            {version && (
              <button
                className="btn-ghost !h-8 text-xs"
                disabled={restore.isPending || runId != null}
                onClick={() => confirm("Restore this version? The current one is saved in the history.") && restore.mutate(version)}
              >
                Restore this version
              </button>
            )}
            {shown && <a className="btn-ghost !h-8 text-xs" href={fileUrl(shown)} target="_blank" rel="noreferrer">Open PDF ↗</a>}
            {!version && info?.source && <a className="btn-ghost !h-8 text-xs" href={`${fileUrl(info.source)}`} download>.tex source</a>}
          </div>
          {src ? (
            <iframe key={src} title={`${LABEL[tab]} PDF`} src={src} className="h-[65vh] w-full rounded-xl border border-slate-200 bg-slate-100 dark:border-slate-800 dark:bg-slate-800" />
          ) : (
            <div className="grid h-48 place-items-center rounded-xl border border-dashed border-slate-300 text-sm text-slate-500 dark:border-slate-700">
              No compiled PDF yet
            </div>
          )}
          <ErrorBox error={restore.error} />
        </div>

        <RedraftForm rowId={rowId} documents={d} tab={tab} runId={runId} onStart={setRunId} onEnd={() => {
          setRunId(null);
          setVersion("");
          qc.invalidateQueries({ queryKey: ["documents", rowId] });
        }} />
      </div>
    </section>
  );
}

function RedraftForm({ rowId, documents, tab, runId, onStart, onEnd }: {
  rowId: number;
  documents: Documents;
  tab: Doc;
  runId: number | null;
  onStart: (id: number) => void;
  onEnd: () => void;
}) {
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api.get<{ providers: ProviderInfo[] }>("/settings/ai") });
  const agents = ai.data?.providers.filter((p) => p.kind === "cli" && p.configured) ?? [];
  const both = !!documents.cv && !!documents.cover;
  const [which, setWhich] = useState<"cv" | "cover" | "both">(tab);
  const [instructions, setInstructions] = useState("");
  const [review, setReview] = useState(false);
  const [provider, setProvider] = useState("");
  useEffect(() => setWhich((w) => (w === "both" ? w : tab)), [tab]);

  const start = useMutation({
    mutationFn: () => api.post<{ run_id: number }>(`/documents/${rowId}/redraft`, { docs: which, instructions, review, provider: provider || null }),
    onSuccess: (r) => onStart(r.run_id),
  });
  const addSuggestion = (s: string) => setInstructions((v) => (v.trim() ? `${v.trim()}. ${s}` : s));

  if (runId) {
    return (
      <div className="min-w-0 space-y-2 rounded-xl border border-slate-200/80 p-3 dark:border-slate-800">
        <div className="text-sm font-medium">Regenerating…</div>
        <p className="muted text-xs">The agent re-reads your profile, rewrites, compiles and verifies. It usually takes a few minutes; you can close this window.</p>
        <RunLog runId={runId} compact onEnd={onEnd} />
      </div>
    );
  }

  return (
    <form
      className="min-w-0 space-y-3 rounded-xl border border-slate-200/80 p-3 dark:border-slate-800"
      onSubmit={(e) => {
        e.preventDefault();
        start.mutate();
      }}
    >
      <div>
        <div className="text-sm font-medium">Regenerate</div>
        <p className="muted mt-0.5 text-xs">Re-reads your current profile. The present version is saved in the history.</p>
      </div>
      <div>
        <label className="label">What</label>
        <select className="input" value={which} onChange={(e) => setWhich(e.target.value as typeof which)}>
          {documents.cv && <option value="cv">CV</option>}
          {documents.cover && <option value="cover">Cover letter</option>}
          {both && <option value="both">CV and cover letter</option>}
        </select>
      </div>
      <div>
        <label className="label">Instructions (optional)</label>
        <textarea
          className="input min-h-24"
          value={instructions}
          maxLength={2000}
          placeholder="e.g. highlight my experience with microservices in .NET and shorten the summary"
          onChange={(e) => setInstructions(e.target.value)}
        />
        <div className="mt-1.5 flex flex-wrap gap-1">
          {SUGGESTIONS.map((s) => (
            <button key={s} type="button" className="badge cursor-pointer bg-slate-100 text-slate-600 transition hover:bg-indigo-50 hover:text-indigo-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-indigo-500/15" onClick={() => addSuggestion(s)}>
              + {s}
            </button>
          ))}
        </div>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5" checked={review} onChange={(e) => setReview(e.target.checked)} />
        <span>
          Full review
          <span className="muted block text-xs">Researches the company and goes through the reviewer, like /apply. Slower.</span>
        </span>
      </label>
      {agents.length > 1 && (
        <div>
          <label className="label">Agent</label>
          <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
            <option value="">As per Settings</option>
            {agents.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>
        </div>
      )}
      <ErrorBox error={start.error} />
      <button className="btn-primary w-full" disabled={start.isPending}>
        {instructions.trim() ? "Regenerate with my instructions" : "Regenerate from my current profile"}
      </button>
    </form>
  );
}

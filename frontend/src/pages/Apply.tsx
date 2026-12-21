import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { SearchInput } from "../components/filters";
import { RunLog } from "../components/RunLog";
import { Empty, ErrorBox, PageHeader } from "../components/ui";
import { api, fileUrl, isTextOnly, type Job } from "../lib/api";
import { AutopilotPanel, MODE_LABEL, MODE_STYLE } from "./apply/Autopilot";

export interface FormField {
  id: string;
  kind: string;
  label: string;
  required: boolean;
  options: string[];
  maxlength: number | null;
  current: string;
  value: string;
  source: "contact" | "document" | "ai" | "edited" | "manual" | "sensitive" | "consent" | "policy" | "unknown" | "";
  note: string;
  filled: boolean;
}

export interface ApplySession {
  id: number;
  company: string;
  role: string;
  url: string;
  form_url: string;
  ats: string;
  status: "opening" | "review" | "submitted" | "cancelled" | "failed";
  cv_file: string | null;
  cover_file: string | null;
  fields: FormField[];
  captcha: boolean;
  message: string | null;
  has_screenshot: boolean;
  run_id: number | null;
  created_at: string;
  mode: "playwright" | "agent" | "chrome" | null;
  agent_cost: number | null;
  agent_log: { backend: string; status: string; summary: string; pending: string[]; cost: number | null; reason: string; at: string }[];
  autopilot: boolean;
}

const SOURCE: Record<string, [string, string]> = {
  contact: ["Contact", "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300"],
  document: ["Document", "bg-indigo-100 text-indigo-800 dark:bg-indigo-900/50 dark:text-indigo-300"],
  ai: ["AI", "bg-violet-100 text-violet-800 dark:bg-violet-900/50 dark:text-violet-300"],
  edited: ["Edited", "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300"],
  manual: ["You", "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300"],
  sensitive: ["Personal", "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300"],
  consent: ["Terms", "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300"],
  policy: ["Your setting", "bg-teal-100 text-teal-800 dark:bg-teal-900/50 dark:text-teal-300"],
  unknown: ["—", "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"],
};
const STATUS: Record<string, string> = {
  opening: "Opening", review: "Ready for review", submitted: "Submitted", cancelled: "Cancelled", failed: "Failed",
};

/** Start an assisted application from a posting or a tracker row; returns the session. */
export function useStartApply() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { job_key?: string; tracker_row?: number; url?: string }) => api.post<ApplySession>("/applications", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["apply-sessions"] }),
  });
}

export default function ApplyPage() {
  const [params, setParams] = useSearchParams();
  const sessions = useQuery({ queryKey: ["apply-sessions"], queryFn: () => api.get<ApplySession[]>("/applications"), refetchInterval: 8000 });
  const current = Number(params.get("session")) || sessions.data?.find((s) => s.status === "review" || s.status === "opening")?.id;

  return (
    <div>
      <PageHeader
        title="Apply"
        subtitle="JobPilot opens the form in a visible Chrome and fills in what it can justify; where the code falls short, Claude continues in the browser. It stops before submitting unless you enable auto-submit. CAPTCHAs are always yours."
      />
      <StartApplication open={sessions.isSuccess && !current} onStarted={(id) => setParams({ session: String(id) })} />
      <AutopilotPanel />
      <ErrorBox error={sessions.error} />
      {sessions.isSuccess && !sessions.data.length && (
        <Empty>No applications yet: pick a job above, paste a link, or start from a draft in the Pipeline.</Empty>
      )}
      <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
        {!!sessions.data?.length && (
          <div className="card h-fit overflow-hidden !p-0">
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {sessions.data.map((s) => (
                <li key={s.id}>
                  <button className={`w-full px-4 py-3 text-left text-sm transition-colors ${current === s.id ? "bg-indigo-50/80 shadow-[inset_3px_0_0_var(--color-indigo-500)] dark:bg-indigo-500/10" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}`} onClick={() => setParams({ session: String(s.id) })}>
                    <div className="truncate font-medium">{s.role}</div>
                    <div className="muted truncate text-xs">{s.company} · {STATUS[s.status]}{s.autopilot ? " · autopilot" : ""}</div>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {current && <SessionView key={current} id={current} />}
      </div>
    </div>
  );
}

/** Start an application without leaving the page: from an open job (best ranked first) or from a pasted link. */
function StartApplication({ open, onStarted }: { open: boolean; onStarted: (sessionId: number) => void }) {
  const [q, setQ] = useState("");
  const [url, setUrl] = useState("");
  const start = useStartApply();
  const jobs = useQuery({
    queryKey: ["jobs", "apply-picker", q],
    queryFn: () => api.get<{ total: number; items: Job[] }>(`/jobs?status=new&status=ranked&limit=8${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  });
  const go = (body: { job_key?: string; url?: string }) => start.mutate(body, { onSuccess: (s) => { setUrl(""); onStarted(s.id); } });

  return (
    <details className="card group mb-6" open={open}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3">
        <div>
          <h3 className="font-semibold">Start an application</h3>
          <p className="muted">Pick one of your open jobs or paste a link: the form opens here for review.</p>
        </div>
        <span className="text-slate-400 transition-transform group-open:rotate-180">▾</span>
      </summary>
      <div className="mt-4 grid gap-5 lg:grid-cols-2">
        <div className="space-y-2">
          <SearchInput value={q} placeholder="Search your open jobs: title, company…" onChange={setQ} />
          <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200/80 dark:divide-slate-800 dark:border-slate-800">
            {jobs.data?.items.map((j) => (
              <li key={j.key} className="flex items-center gap-3 px-3 py-2 text-sm">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{j.title}</div>
                  <div className="muted truncate text-xs">{j.company}{j.rank_score != null ? ` · ${j.rank_score}/100` : ""}</div>
                </div>
                {isTextOnly(j.url) ? (
                  <span className="muted shrink-0 text-xs" title="Added from its text: paste the link of its application page on the right">no link</span>
                ) : (
                  <button className="btn-primary !py-0.5 shrink-0" disabled={start.isPending} onClick={() => go({ job_key: j.key })}>Apply</button>
                )}
              </li>
            ))}
            {jobs.isSuccess && !jobs.data.items.length && <li className="muted px-3 py-4 text-center text-sm">No open jobs match.</li>}
          </ul>
        </div>
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (url.trim()) go({ url: url.trim() }); }}>
          <label className="label">Or paste the link of a posting</label>
          <div className="flex gap-2">
            <input className="input" value={url} placeholder="https://…" onChange={(e) => setUrl(e.target.value)} />
            <button className="btn-primary shrink-0" disabled={start.isPending || !url.trim().startsWith("http")}>Open form</button>
          </div>
          <p className="muted text-xs">To also keep it in your Jobs list and rank it, use "+ Add" in Jobs.</p>
        </form>
      </div>
      <ErrorBox error={start.error || jobs.error} />
    </details>
  );
}

function SessionView({ id }: { id: number }) {
  const qc = useQueryClient();
  const session = useQuery({
    queryKey: ["apply-session", id],
    queryFn: () => api.get<ApplySession>(`/applications/${id}`),
    refetchInterval: (q) => (q.state.data?.status === "opening" ? 2000 : false),
  });
  const [runId, setRunId] = useState<number | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [shot, setShot] = useState(0);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["apply-session", id] });
    qc.invalidateQueries({ queryKey: ["apply-sessions"] });
    setShot(Date.now());
  };

  const rescan = useMutation({ mutationFn: () => api.post<{ run_id: number }>(`/applications/${id}/rescan`), onSuccess: (r) => setRunId(r.run_id) });
  const save = useMutation({
    mutationFn: () => api.put(`/applications/${id}/fields`, { edits }),
    onSuccess: () => { setEdits({}); refresh(); },
  });
  const submit = useMutation({
    mutationFn: () => api.post<{ clicked: string; confirmed: boolean }>(`/applications/${id}/submit`, { confirm: true }),
    onSuccess: refresh,
  });
  const markSent = useMutation({ mutationFn: () => api.post(`/applications/${id}/mark-submitted`), onSuccess: refresh });
  const cancel = useMutation({ mutationFn: () => api.post(`/applications/${id}/cancel`), onSuccess: refresh });
  const handoff = useMutation({ mutationFn: () => api.post(`/applications/${id}/handoff`), onSuccess: () => { setRunId(null); refresh(); } });
  const toAgent = useMutation({
    mutationFn: (backend: "agent" | "chrome") => api.post<{ run_id: number }>(`/applications/${id}/agent`, { backend }),
    onSuccess: (r) => setRunId(r.run_id),
  });
  const agentButtons = (
    <>
      <button className="btn-ghost" disabled={toAgent.isPending || runId != null} onClick={() => toAgent.mutate("agent")}
        title="Claude Code continues in this same window, with what is already filled in and the prepared answers">
        Continue with Claude
      </button>
      <button className="btn-ghost" disabled={toAgent.isPending || runId != null} onClick={() => toAgent.mutate("chrome")}
        title="Claude in Chrome does it in your usual Chrome (sites that block the automated browser). Needs the extension connected.">
        Claude in my Chrome
      </button>
    </>
  );
  const handoffButton = (
    <button
      className="btn-ghost"
      disabled={handoff.isPending}
      onClick={() => handoff.mutate()}
      title="For sites that block the automated browser: opens the posting in your usual browser"
    >
      Continue in my browser ↗
    </button>
  );

  const s = session.data;
  if (!s) return <ErrorBox error={session.error} />;
  const live = runId ?? (s.status === "opening" ? s.run_id : null);
  const pendingYou = s.fields.filter((f) => ["sensitive", "consent", "manual"].includes(f.source) && f.required);

  return (
    <div className="min-w-0 space-y-4">
      <div className="card space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">{s.role}</h2>
            <p className="muted">{s.company} · {s.ats} · <a className="hover:underline" href={s.form_url} target="_blank" rel="noreferrer">form ↗</a></p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {s.mode && <span className={`badge ${MODE_STYLE[s.mode]}`}>{MODE_LABEL[s.mode]}</span>}
            {!!s.agent_cost && <span className="badge bg-slate-100 dark:bg-slate-800">agent ${s.agent_cost.toFixed(3)}</span>}
            <span className="badge bg-slate-100 dark:bg-slate-800">{STATUS[s.status]}</span>
          </div>
        </div>
        <p className="muted text-xs">CV: {s.cv_file ?? "none"} · Cover letter: {s.cover_file ?? "none"}</p>
        {s.status === "opening" && s.message ? (
          <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
            <span className="relative mt-1.5 flex size-2 shrink-0">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-amber-400 opacity-75" />
              <span className="relative inline-flex size-2 rounded-full bg-amber-500" />
            </span>
            <div>
              <div className="font-medium">Waiting for you in the browser window</div>
              <div className="mt-0.5">{s.message}</div>
            </div>
          </div>
        ) : (
          <>
            {s.captcha && <p className="text-sm text-amber-700 dark:text-amber-400">There is a CAPTCHA on the form: solve it yourself in the browser window before submitting.</p>}
            {s.message && <p className="text-sm">{s.message}</p>}
          </>
        )}
        {!!pendingYou.length && s.status === "review" && (
          <p className="text-sm text-amber-700 dark:text-amber-400">
            {pendingYou.length} required fields are waiting for you in the window: {pendingYou.map((f) => f.label).join(" · ")}
          </p>
        )}
        {s.status === "review" && (
          <div className="flex flex-wrap gap-2 pt-1">
            <button className="btn-ghost" disabled={rescan.isPending} onClick={() => rescan.mutate()} title="After signing in or moving to the next step">Re-read form</button>
            <button className="btn-primary" disabled={!Object.keys(edits).length || save.isPending} onClick={() => save.mutate()}>
              Apply {Object.keys(edits).length} changes
            </button>
            <button
              className="btn-danger"
              disabled={submit.isPending}
              onClick={() => confirm(`Submit the application to ${s.company}? The form's submit button will be clicked. This cannot be undone.`) && submit.mutate()}
            >
              Submit now
            </button>
            <button className="btn-ghost" disabled={markSent.isPending} onClick={() => confirm("Did you submit it yourself in the browser? It will be recorded as \"applied\" in the tracker.") && markSent.mutate()}>
              Already submitted
            </button>
            {agentButtons}
            {handoffButton}
            <button className="btn-ghost" onClick={() => cancel.mutate()}>Cancel</button>
          </div>
        )}
        {s.status === "opening" && <div className="flex flex-wrap gap-2 pt-1">{handoffButton}</div>}
        <ErrorBox error={rescan.error || save.error || submit.error || markSent.error || cancel.error || handoff.error || toAgent.error} />
        {!!s.agent_log.length && (
          <details className="text-sm">
            <summary className="muted cursor-pointer">Agent steps ({s.agent_log.length})</summary>
            <ul className="mt-1 space-y-1">
              {s.agent_log.map((a, i) => (
                <li key={i}>
                  <b>{a.status}</b> <span className="muted">· {a.backend}{a.cost ? ` · $${a.cost.toFixed(3)}` : ""} · {a.reason}</span>
                  <div>{a.summary}</div>
                  {!!a.pending.length && <div className="text-amber-700 dark:text-amber-400">Pending: {a.pending.join(" · ")}</div>}
                </li>
              ))}
            </ul>
          </details>
        )}
        {submit.data && !submit.data.confirmed && <p className="text-sm text-amber-700">I clicked "{submit.data.clicked}" but saw no confirmation: check the window.</p>}
      </div>

      {live && (
        <div className="card">
          <RunLog runId={live} compact onEnd={() => { setRunId(null); refresh(); }} />
        </div>
      )}

      {(s.status === "review" || s.status === "opening") && <KitPanel id={id} />}

      {!!s.fields.length && (
        <div className="card overflow-x-auto !p-0">
          <table className="w-full text-sm">
            <thead className="border-b border-slate-200 text-left text-xs text-slate-500 dark:border-slate-800">
              <tr><th className="px-4 py-3">Field</th><th className="px-4 py-3">Value</th><th className="px-4 py-3">Source</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {s.fields.map((f) => {
                const [label, style] = SOURCE[f.source] ?? SOURCE.unknown;
                const locked = f.source === "sensitive" || f.source === "consent" || f.kind === "file";
                const value = edits[f.id] ?? f.value;
                return (
                  <tr key={f.id} className="align-top">
                    <td className="max-w-xs px-4 py-3">
                      {f.label.replace(/\s*\*\s*$/, "")}{f.required && <span className="text-red-600"> *</span>}
                      {f.note && <div className="muted mt-1 text-xs">{f.note}</div>}
                    </td>
                    <td className="min-w-64 px-4 py-3">
                      {locked ? (
                        <span className="muted">{f.kind === "file" ? (f.value.split(/[\\/]/).pop() || "—") : "In the browser window"}</span>
                      ) : f.options.length ? (
                        <select className="input" value={value} disabled={s.status !== "review"} onChange={(e) => setEdits({ ...edits, [f.id]: e.target.value })}>
                          <option value="">—</option>
                          {f.options.map((o) => <option key={o} value={o}>{o}</option>)}
                        </select>
                      ) : f.kind === "textarea" ? (
                        <textarea className="input min-h-24" value={value} maxLength={f.maxlength ?? undefined} disabled={s.status !== "review"} onChange={(e) => setEdits({ ...edits, [f.id]: e.target.value })} />
                      ) : (
                        <input className="input" value={value} disabled={s.status !== "review"} onChange={(e) => setEdits({ ...edits, [f.id]: e.target.value })} />
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`badge ${style}`}>{label}</span>
                      {f.filled && <span className="muted ml-1 text-xs">✓</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {s.has_screenshot && (
        <div className="card">
          <h3 className="mb-2 text-sm font-semibold">Form screenshot</h3>
          <img className="w-full rounded-xl border border-slate-200 dark:border-slate-800" src={`/api/applications/${id}/screenshot?t=${shot}`} alt="Screenshot of the filled-in form" />
        </div>
      )}
    </div>
  );
}

interface KitItem {
  label: string;
  value: string;
  note?: string;
}
interface Kit {
  contact: KitItem[];
  documents: { label: string; path: string; rel: string }[];
  form_answers: KitItem[];
  answers: KitItem[];
  model?: string;
  created_at?: string;
}

/** Everything needed to fill the form by hand, one click to copy each value. */
function KitPanel({ id }: { id: number }) {
  const qc = useQueryClient();
  const kit = useQuery({ queryKey: ["apply-kit", id], queryFn: () => api.get<Kit>(`/applications/${id}/kit`) });
  const prepare = useMutation({
    mutationFn: () => api.post<Kit>(`/applications/${id}/kit`),
    onSuccess: (data) => qc.setQueryData(["apply-kit", id], data),
  });
  const k = kit.data;
  if (!k) return <ErrorBox error={kit.error} />;

  return (
    <details className="card group" open>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3">
        <div>
          <h3 className="font-semibold">Fill-it-yourself kit</h3>
          <p className="muted">For when the site does not allow the automated browser: copy each value with one click.</p>
        </div>
        <span className="text-slate-400 transition-transform group-open:rotate-180">▾</span>
      </summary>

      <div className="mt-4 space-y-5">
        <KitSection title="Contact" items={k.contact} />

        {!!k.documents.length && (
          <section>
            <h4 className="mb-2 text-xs font-medium tracking-wide text-slate-500 uppercase dark:text-slate-400">Documents</h4>
            <div className="space-y-2">
              {k.documents.map((d) => (
                <div key={d.rel} className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-100 px-3 py-2 text-sm dark:bg-slate-800/60">
                  <span className="font-medium">{d.label}</span>
                  <code className="min-w-0 flex-1 truncate font-mono text-xs text-slate-500" title={d.path}>{d.path}</code>
                  <CopyButton value={d.path} label="Copy path" />
                  <a className="btn-ghost !h-7 !px-2.5 text-xs" href={fileUrl(d.rel)} target="_blank" rel="noreferrer">Open PDF</a>
                </div>
              ))}
            </div>
            <p className="muted mt-1.5 text-xs">On the form, click "Upload file" and paste the path into the file name box.</p>
          </section>
        )}

        {!!k.form_answers.length && <KitSection title="Answers for the form that was read" items={k.form_answers} long />}

        <section>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-xs font-medium tracking-wide text-slate-500 uppercase dark:text-slate-400">Common questions</h4>
            <button className="btn-ghost !h-8 text-xs" disabled={prepare.isPending} onClick={() => prepare.mutate()}>
              {prepare.isPending ? "Drafting…" : k.answers.length ? "Draft again" : "Prepare answers with AI"}
            </button>
          </div>
          <ErrorBox error={prepare.error} />
          {k.answers.length ? (
            <>
              <KitSection items={k.answers} long />
              <p className="muted mt-1.5 text-xs">Drafted with {k.model} ({k.created_at}) from your profile and the posting. Review them before submitting.</p>
            </>
          ) : (
            <p className="muted">Summary, motivation, salary expectations, availability, work permit… drafted for this posting.</p>
          )}
        </section>
      </div>
    </details>
  );
}

function KitSection({ title, items, long }: { title?: string; items: KitItem[]; long?: boolean }) {
  if (!items.length) return null;
  return (
    <section>
      {title && <h4 className="mb-2 text-xs font-medium tracking-wide text-slate-500 uppercase dark:text-slate-400">{title}</h4>}
      <div className={long ? "space-y-2" : "grid gap-2 sm:grid-cols-2"}>
        {items.map((item, i) => (
          <div key={i} className="rounded-xl border border-slate-200/80 px-3 py-2 text-sm dark:border-slate-800">
            <div className="flex items-start justify-between gap-2">
              <span className="text-xs text-slate-500 dark:text-slate-400">{item.label}</span>
              {item.value && <CopyButton value={item.value} />}
            </div>
            {item.value ? (
              <p className={`mt-0.5 break-words ${long ? "whitespace-pre-wrap" : "truncate font-medium"}`}>{item.value}</p>
            ) : (
              <p className="muted mt-0.5 italic">No answer</p>
            )}
            {item.note && <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">{item.note}</p>}
          </div>
        ))}
      </div>
    </section>
  );
}

function CopyButton({ value, label = "Copy" }: { value: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      className={`btn-ghost !h-7 shrink-0 !px-2.5 text-xs ${done ? "!border-emerald-300 !text-emerald-700 dark:!text-emerald-300" : ""}`}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          /* clipboard blocked: the text is still selectable */
        }
      }}
    >
      {done ? "✓ Copied" : label}
    </button>
  );
}

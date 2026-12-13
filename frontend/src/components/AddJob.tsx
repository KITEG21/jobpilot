import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Run } from "../lib/api";
import { RunLog } from "./RunLog";
import { ErrorBox, Modal } from "./ui";

export type NextStep = "open" | "analyze" | "apply" | "assisted";

const NEXT: [NextStep, string, string][] = [
  ["open", "Open the posting", "See the ranking and choose what to do"],
  ["analyze", "Analyze fit and tailor CV", "Requirements, gaps and a tailored CV"],
  ["apply", "Prepare application (/apply)", "Tailored CV and cover letter with the agent"],
  ["assisted", "Assisted apply", "Opens the form and fills it in"],
];

/** Add a posting from its link; when it is stored (and ranked), hand its key to the chosen next step. */
export function AddJobModal({ initialUrl = "", onClose, onAdded }: {
  initialUrl?: string;
  onClose: () => void;
  onAdded: (key: string, url: string, next: NextStep) => void;
}) {
  const [url, setUrl] = useState(initialUrl);
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [text, setText] = useState("");
  const [rank, setRank] = useState(true);
  const [next, setNext] = useState<NextStep>("open");
  const [more, setMore] = useState(false);
  const [runId, setRunId] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const add = useMutation({
    mutationFn: () => api.post<{ run_id: number }>("/jobs/intake", { url, title, company, text, rank }),
    onSuccess: (r) => { setFailed(false); setRunId(r.run_id); },
  });
  const valid = /^https?:\/\/\S+\.\S+/.test(url.trim());

  const finished = async (status: string) => {
    if (status !== "succeeded" || !runId) {
      setFailed(true);
      setRunId(null);
      setMore(true);
      return;
    }
    const run = await api.get<Run>(`/runs/${runId}`);
    const key = run.summary?.key as string | undefined;
    if (key) onAdded(key, (run.summary?.url as string) ?? url, next);
  };

  return (
    <Modal title="Add a job by link" onClose={onClose}>
      <form className="space-y-4 text-sm" onSubmit={(e) => { e.preventDefault(); if (valid) add.mutate(); }}>
        <div>
          <label className="label">Job link</label>
          <input className="input" autoFocus placeholder="https://…" value={url} disabled={runId != null} onChange={(e) => setUrl(e.target.value)} />
          <p className="muted mt-1 text-xs">
            LinkedIn, InfoJobs, Greenhouse, Lever, the company website… The title, company, location and dates are read from the page;
            if that fails, the AI or whatever you type below is used.
          </p>
        </div>

        <button type="button" className="text-xs text-indigo-700 hover:underline dark:text-indigo-300" onClick={() => setMore(!more)}>
          {more ? "Hide optional details" : "Add title, company or the posting text (optional)"}
        </button>
        {more && (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label">Role</label>
              <input className="input" value={title} disabled={runId != null} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div>
              <label className="label">Company</label>
              <input className="input" value={company} disabled={runId != null} onChange={(e) => setCompany(e.target.value)} />
            </div>
            <div className="sm:col-span-2">
              <label className="label">Posting text (if the page requires signing in, as on LinkedIn)</label>
              <textarea className="input min-h-28" value={text} disabled={runId != null} onChange={(e) => setText(e.target.value)} />
            </div>
          </div>
        )}

        <label className="flex items-center gap-2">
          <input type="checkbox" checked={rank} disabled={runId != null} onChange={(e) => setRank(e.target.checked)} />
          Rank with AI when adding it (fit, strengths and gaps)
        </label>

        <div>
          <div className="label">After adding it</div>
          <div className="grid gap-2 sm:grid-cols-2">
            {NEXT.map(([id, label, hint]) => (
              <label key={id} className={`flex cursor-pointer gap-2 rounded-xl border p-2.5 ${next === id ? "border-indigo-400 bg-indigo-50/60 dark:border-indigo-500/60 dark:bg-indigo-500/10" : "border-slate-200 dark:border-slate-800"}`}>
                <input type="radio" name="next" checked={next === id} disabled={runId != null} onChange={() => setNext(id)} />
                <span><b className="font-medium">{label}</b><span className="muted block text-xs">{hint}</span></span>
              </label>
            ))}
          </div>
        </div>

        <ErrorBox error={add.error} />
        {failed && <p className="text-amber-700 dark:text-amber-400">Could not add it: check the log above. You can type the role and company or paste the text and try again.</p>}
        {runId && <RunLog runId={runId} compact onEnd={finished} />}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
          <button className="btn-primary" disabled={!valid || add.isPending || runId != null}>{runId ? "Adding…" : "Add"}</button>
        </div>
      </form>
    </Modal>
  );
}

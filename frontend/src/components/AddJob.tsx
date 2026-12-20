import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Run } from "../lib/api";
import { RunLog } from "./RunLog";
import { ErrorBox, Modal } from "./ui";

export type NextStep = "open" | "analyze" | "apply" | "assisted";
export type AddMode = "link" | "text";

const NEXT: [NextStep, string, string][] = [
  ["open", "Open the posting", "See the ranking and choose what to do"],
  ["analyze", "Analyze fit and tailor CV", "Requirements, gaps and a tailored CV"],
  ["apply", "Prepare application (/apply)", "Tailored CV and cover letter with the agent"],
  ["assisted", "Assisted apply", "Opens the form and fills it in"],
];
const MIN_TEXT = 80;

/** Add a posting from its link or from its pasted text; when it is stored (and ranked), hand its key to the chosen
 *  next step. A link that cannot be read can switch to the text form, keeping the link. */
export function AddJobModal({ initialUrl = "", initialMode = "link", onClose, onAdded }: {
  initialUrl?: string;
  initialMode?: AddMode;
  onClose: () => void;
  onAdded: (key: string, url: string, next: NextStep) => void;
}) {
  const [mode, setMode] = useState<AddMode>(initialMode);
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
    mutationFn: () => api.post<{ run_id: number }>("/jobs/intake", { url: url.trim(), title, company, text, rank }),
    onSuccess: (r) => { setFailed(false); setRunId(r.run_id); },
  });
  const linkOk = /^https?:\/\/\S+\.\S+/.test(url.trim());
  const valid = mode === "link" ? linkOk : text.trim().length >= MIN_TEXT && (!url.trim() || linkOk);
  const busy = runId != null;
  const toText = () => {
    setMode("text");
    setFailed(false);
    add.reset();
  };
  // A posting added from its text alone has no form to open
  const steps = NEXT.filter(([id]) => id !== "assisted" || linkOk);
  const step = steps.some(([id]) => id === next) ? next : "open";

  const finished = async (status: string) => {
    if (status !== "succeeded" || !runId) {
      setFailed(true);
      setRunId(null);
      setMore(true);
      return;
    }
    const run = await api.get<Run>(`/runs/${runId}`);
    const key = run.summary?.key as string | undefined;
    if (key) onAdded(key, (run.summary?.url as string) ?? url, step);
  };

  const linkButton = "text-indigo-700 hover:underline dark:text-indigo-300";

  return (
    <Modal title={mode === "link" ? "Add a job by link" : "Add a job by text"} onClose={onClose}>
      <form className="space-y-4 text-sm" onSubmit={(e) => { e.preventDefault(); if (valid) add.mutate(); }}>
        <div role="tablist" className="inline-flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/70">
          {(["link", "text"] as const).map((m) => (
            <button
              key={m}
              type="button"
              role="tab"
              aria-selected={mode === m}
              disabled={busy}
              onClick={() => (m === "text" ? toText() : setMode("link"))}
              className={`rounded-lg px-3 py-1 text-xs transition-all ${mode === m ? "bg-white font-medium text-indigo-600 shadow-sm dark:bg-slate-700 dark:text-indigo-300" : "text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"}`}
            >
              {m === "link" ? "By link" : "By text"}
            </button>
          ))}
        </div>

        {mode === "link" ? (
          <>
            <div>
              <label className="label">Job link</label>
              <input className="input" autoFocus placeholder="https://…" value={url} disabled={busy} onChange={(e) => setUrl(e.target.value)} />
              <p className="muted mt-1 text-xs">
                LinkedIn, InfoJobs, Greenhouse, Lever, the company website… The title, company, location and dates are read from the page.
                If the page cannot be read (sign-in walls, blocked sites), <button type="button" className={linkButton} onClick={toText}>add it by text</button>.
              </p>
            </div>
            <button type="button" className={`text-xs ${linkButton}`} onClick={() => setMore(!more)}>
              {more ? "Hide optional details" : "Add title, company or the posting text (optional)"}
            </button>
            {more && (
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="label">Role</label>
                  <input className="input" value={title} disabled={busy} onChange={(e) => setTitle(e.target.value)} />
                </div>
                <div>
                  <label className="label">Company</label>
                  <input className="input" value={company} disabled={busy} onChange={(e) => setCompany(e.target.value)} />
                </div>
                <div className="sm:col-span-2">
                  <label className="label">Posting text (if the page requires signing in, as on LinkedIn)</label>
                  <textarea className="input min-h-28" value={text} disabled={busy} onChange={(e) => setText(e.target.value)} />
                </div>
              </div>
            )}
          </>
        ) : (
          <>
            <div>
              <label className="label">Posting text</label>
              <textarea
                className="input min-h-48"
                autoFocus
                value={text}
                disabled={busy}
                onChange={(e) => setText(e.target.value)}
                placeholder="Copy the whole posting from the page (title, company, description, requirements…) and paste it here"
              />
              <p className="muted mt-1 text-xs">
                The AI reads the role, company, location and dates from it. Ranking, the fit analysis and /apply all use this text.
                {!!text.trim() && text.trim().length < MIN_TEXT && (
                  <span className="text-amber-700 dark:text-amber-400"> Paste the full posting, not only the title.</span>
                )}
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="label">Role (optional)</label>
                <input className="input" value={title} disabled={busy} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div>
                <label className="label">Company (optional)</label>
                <input className="input" value={company} disabled={busy} onChange={(e) => setCompany(e.target.value)} />
              </div>
              <div className="sm:col-span-2">
                <label className="label">Link (optional)</label>
                <input className="input" placeholder="https://… where it was published, if there is one" value={url} disabled={busy} onChange={(e) => setUrl(e.target.value)} />
                {!!url.trim() && !linkOk && (
                  <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">That is not a full link (https://…): fix it or leave it empty.</p>
                )}
              </div>
            </div>
          </>
        )}

        <label className="flex items-center gap-2">
          <input type="checkbox" checked={rank} disabled={busy} onChange={(e) => setRank(e.target.checked)} />
          Rank with AI when adding it (fit, strengths and gaps)
        </label>

        <div>
          <div className="label">After adding it</div>
          <div className="grid gap-2 sm:grid-cols-2">
            {steps.map(([id, label, hint]) => (
              <label key={id} className={`flex cursor-pointer gap-2 rounded-xl border p-2.5 ${step === id ? "border-indigo-400 bg-indigo-50/60 dark:border-indigo-500/60 dark:bg-indigo-500/10" : "border-slate-200 dark:border-slate-800"}`}>
                <input type="radio" name="next" checked={step === id} disabled={busy} onChange={() => setNext(id)} />
                <span><b className="font-medium">{label}</b><span className="muted block text-xs">{hint}</span></span>
              </label>
            ))}
          </div>
        </div>

        <ErrorBox error={add.error} />
        {failed && (
          <p className="text-amber-700 dark:text-amber-400">
            Could not add it: check the log above.{" "}
            {mode === "link" ? (
              <>If the page cannot be read, <button type="button" className="font-medium underline" onClick={toText}>add it by text</button>: paste the posting and the link is kept.</>
            ) : (
              "Type the role and company and try again."
            )}
          </p>
        )}
        {runId && <RunLog runId={runId} compact onEnd={finished} />}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
          <button className="btn-primary" disabled={!valid || add.isPending || busy}>{busy ? "Adding…" : "Add"}</button>
        </div>
      </form>
    </Modal>
  );
}

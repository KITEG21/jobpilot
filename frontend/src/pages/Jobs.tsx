import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useStartApply } from "./Apply";
import { AddJobModal, type AddMode, type NextStep } from "../components/AddJob";
import { DocumentsPanel } from "../components/DocumentsPanel";
import { FilterBar, FilterPill, SearchInput, Segmented, SortPill, useStoredState } from "../components/filters";
import { RunLog } from "../components/RunLog";
import { Empty, ErrorBox, Gate, Modal, PageHeader, ScoreBadge } from "../components/ui";
import { api, isTextOnly, startWorkflow, type Job, type SearchProfile } from "../lib/api";

/** "+ Add" button with its two ways of adding a posting. */
function AddMenu({ onPick }: { onPick: (mode: AddMode) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  const items: [AddMode, string, string][] = [
    ["link", "Add by link", "Paste the posting URL; its details are read from the page"],
    ["text", "Add by text", "Paste the posting itself, for pages that cannot be read"],
  ];
  return (
    <div ref={box} className="relative">
      <button className="btn-primary" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="text-base leading-none">+</span> Add <span className={`text-xs transition-transform ${open ? "rotate-180" : ""}`}>▾</span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-30 mt-1.5 w-72 overflow-hidden rounded-xl border border-slate-200 bg-white p-1 shadow-lg dark:border-slate-700 dark:bg-slate-900">
          {items.map(([mode, label, hint]) => (
            <button
              key={mode}
              role="menuitem"
              className="block w-full rounded-lg px-3 py-2 text-left text-sm transition-colors hover:bg-slate-100 dark:hover:bg-slate-800"
              onClick={() => { setOpen(false); onPick(mode); }}
            >
              <span className="font-medium">{label}</span>
              <span className="muted block text-xs">{hint}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const STATUS_OPTIONS = [
  { value: "new,ranked", label: "Open (new + ranked)" },
  { value: "new", label: "New" },
  { value: "ranked", label: "Ranked" },
  { value: "unreachable", label: "Unreachable" },
  { value: "expired", label: "Expired" },
  { value: "skipped", label: "Discarded" },
];

/** Where the posting stands in the tracker: the quick views, then each tracker status. */
const APPLICATION_VIEWS = [
  { value: "not_applied", label: "Not applied" },
  { value: "sent", label: "Applied" },
  { value: "", label: "All" },
];
const APPLICATION_OPTIONS = [
  { value: "not_applied", label: "Not applied yet" },
  { value: "untracked", label: "Not started" },
  { value: "sent", label: "Applied (any outcome)" },
  { value: "", label: "Any" },
  ...[
    ["drafted", "Drafted, not sent"], ["applied", "Applied, waiting"], ["interview", "Interview"], ["offer", "Offer"],
    ["hired", "Hired"], ["rejected", "Rejected"], ["no_response", "No response"], ["offer_declined", "Offer declined"],
    ["withdrawn", "Withdrawn"],
  ].map(([value, label]) => ({ value, label, group: "By tracker status" })),
];
const SORT_OPTIONS = [
  { value: "score", label: "Best match" },
  { value: "posted", label: "Newest posted" },
  { value: "added", label: "Recently added" },
  { value: "deadline", label: "Closing soonest" },
  { value: "company", label: "Company A–Z" },
];
const SCORE_OPTIONS = [
  { value: "", label: "Any" }, { value: "50", label: "50+" }, { value: "65", label: "65+" }, { value: "75", label: "75+" }, { value: "85", label: "85+" },
];
const DEFAULT_FILTERS = { application: "not_applied", status: "new,ranked", profileId: "", portal: "", q: "", minScore: "", sort: "score" };
type Filters = typeof DEFAULT_FILTERS;

const APPLICATION_BADGE: Record<string, { label: string; style: string }> = {
  drafted: { label: "Drafted", style: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" },
  applied: { label: "Applied", style: "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300" },
  interview: { label: "Interview", style: "bg-indigo-100 text-indigo-800 dark:bg-indigo-900/50 dark:text-indigo-300" },
  offer: { label: "Offer", style: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" },
  hired: { label: "Hired", style: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" },
  rejected: { label: "Rejected", style: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300" },
  no_response: { label: "No response", style: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300" },
  offer_declined: { label: "Offer declined", style: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" },
  withdrawn: { label: "Withdrawn", style: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" },
};

export default function JobsPage() {
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const startAssisted = useStartApply();
  // ?url=… opens the form already filled in (e.g. from a bookmarklet)
  const [adding, setAdding] = useState<{ mode: AddMode; url: string } | null>(
    searchParams.get("url") != null ? { mode: "link", url: searchParams.get("url") ?? "" } : null,
  );
  // Remembered between visits; a link with ?profile= or ?application= still wins
  const [stored, setStored] = useStoredState<Filters>("jobpilot.jobs.filters", DEFAULT_FILTERS);
  const f: Filters = {
    ...stored,
    ...(searchParams.get("profile") != null && { profileId: searchParams.get("profile")! }),
    ...(searchParams.get("application") != null && { application: searchParams.get("application")! }),
  };
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [detail, setDetail] = useState<string | null>(null);
  const [runId, setRunId] = useState<{ id: number; title: string } | null>(null);
  const [page, setPage] = useState(0);
  const PAGE = 50;
  const setFilter = (patch: Partial<Filters>) => {
    setStored({ ...f, ...patch });
    setPage(0);
    if (searchParams.get("profile") != null || searchParams.get("application") != null) {
      const next = new URLSearchParams(searchParams);
      next.delete("profile");
      next.delete("application");
      setSearchParams(next, { replace: true });
    }
  };
  const filtered = (Object.keys(DEFAULT_FILTERS) as (keyof Filters)[]).some((k) => k !== "sort" && f[k] !== DEFAULT_FILTERS[k]);

  const params = new URLSearchParams();
  f.status.split(",").forEach((s) => params.append("status", s));
  if (f.profileId) params.set("profile_id", f.profileId);
  if (f.application) params.set("application", f.application);
  if (f.portal) params.set("portal", f.portal);
  if (f.q) params.set("q", f.q);
  if (f.minScore) params.set("min_score", f.minScore);
  params.set("sort", f.sort);
  params.set("limit", String(PAGE));
  params.set("offset", String(page * PAGE));

  const jobs = useQuery({
    queryKey: ["jobs", params.toString()],
    queryFn: () => api.get<{ total: number; items: Job[] }>(`/jobs?${params}`),
    // Keep the rows on screen while the next filter loads: no flash of an empty table
    placeholderData: (previous) => previous,
  });
  const items = jobs.data?.items ?? [];
  const total = jobs.data?.total ?? 0;
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => api.get<SearchProfile[]>("/search-profiles") });
  const stats = useQuery({ queryKey: ["jobstats"], queryFn: () => api.get<{ open_by_portal: Record<string, number> }>("/jobs/stats") });

  const triage = useMutation({
    mutationFn: (keys: string[]) => api.post<{ id: number }>("/ranking/triage", { keys, limit: Math.min(keys.length, 50) }),
    onSuccess: (r, keys) => {
      setRunId({ id: r.id, title: `Triage of ${keys.length} jobs` });
      setSelected(new Set());
    },
  });
  const skip = useMutation({
    mutationFn: async (keys: string[]) => {
      for (const k of keys) await api.put(`/jobs/${encodeURIComponent(k)}/status`, { status: "skipped", reason: "discarded in JobPilot" });
    },
    onSuccess: () => {
      setSelected(new Set());
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });

  const added = async (key: string, url: string, next: NextStep) => {
    setAdding(null);
    if (searchParams.get("url")) setSearchParams({});
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["jobstats"] });
    if (next === "analyze") {
      navigate(`/profile?tab=vacancies&job=${encodeURIComponent(key)}&auto=1`);
    } else if (next === "assisted") {
      startAssisted.mutate({ job_key: key }, { onSuccess: (s) => navigate(`/apply?session=${s.id}`) });
    } else if (next === "apply") {
      const r = await startWorkflow("apply", url);
      setRunId({ id: r.id, title: "Preparing the application (/apply)" });
      setDetail(key);
    } else {
      setDetail(key);
    }
  };

  const toggle = (key: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });


  return (
    <div>
      <PageHeader
        title="Jobs"
        subtitle="The postings in job_scraper/seen_jobs.json: the same ones /scrape and /rank see."
        actions={
          <>
            <AddMenu onPick={(mode) => setAdding({ mode, url: "" })} />
            <button className="btn-ghost" disabled={!selected.size || triage.isPending} onClick={() => triage.mutate([...selected])}>
              Rank with AI ({selected.size})
            </button>
            <button className="btn-ghost" disabled={!selected.size || skip.isPending} onClick={() => skip.mutate([...selected])}>
              Discard ({selected.size})
            </button>
          </>
        }
      />

      <FilterBar
        main={
          <>
            <SearchInput className="w-full sm:w-auto sm:flex-1" value={f.q} placeholder="Search title, company or location" onChange={(q) => setFilter({ q })} />
            <Segmented label="Application" value={f.application} options={APPLICATION_VIEWS} onChange={(application) => setFilter({ application })} />
            <SortPill value={f.sort} options={SORT_OPTIONS} onChange={(sort) => setFilter({ sort })} />
          </>
        }
        pills={
          <>
            <FilterPill label="Tracker" value={f.application} defaultValue={DEFAULT_FILTERS.application} options={APPLICATION_OPTIONS}
              onChange={(application) => setFilter({ application })} />
            <FilterPill label="Posting" value={f.status} defaultValue={DEFAULT_FILTERS.status} options={STATUS_OPTIONS}
              onChange={(status) => setFilter({ status })} />
            <FilterPill label="Profile" value={f.profileId}
              options={[{ value: "", label: "All" }, ...(profiles.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))]}
              onChange={(profileId) => setFilter({ profileId })} />
            <FilterPill label="Portal" value={f.portal}
              options={[{ value: "", label: "All" }, ...Object.keys(stats.data?.open_by_portal ?? {}).sort().map((p) => ({ value: p, label: p }))]}
              onChange={(portal) => setFilter({ portal })} />
            <FilterPill label="Score" value={f.minScore} options={SCORE_OPTIONS} onChange={(minScore) => setFilter({ minScore })} />
          </>
        }
        count={jobs.isSuccess ? `${total} job${total === 1 ? "" : "s"}` : "…"}
        canClear={filtered}
        onClear={() => setFilter({ ...DEFAULT_FILTERS, sort: f.sort })}
      />

      <ErrorBox error={jobs.error || triage.error || skip.error} />

      {runId && (
        <div className="card mb-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="font-semibold">{runId.title}</h3>
            <button className="btn-ghost !py-0.5" onClick={() => setRunId(null)}>Hide</button>
          </div>
          <RunLog runId={runId.id} compact />
        </div>
      )}

      {jobs.isSuccess && !items.length ? (
        <Empty>No jobs match these filters.{filtered ? " Try “Clear filters”." : ""} Run a search profile in "Search profiles" for more.</Empty>
      ) : (
        <div className="card overflow-x-auto !p-0">
          <table className="w-full text-sm">
            <thead className="border-b border-slate-200 text-left text-xs text-slate-500 dark:border-slate-800">
              <tr>
                <th className="w-8 px-4 py-3">
                  <input
                    type="checkbox"
                    checked={items.length > 0 && items.every((j) => selected.has(j.key))}
                    onChange={(e) => setSelected(e.target.checked ? new Set(items.map((j) => j.key)) : new Set())}
                  />
                </th>
                <th className="px-4 py-3">Job</th>
                <th className="px-4 py-3">Score</th>
                <th className="hidden px-4 py-3 md:table-cell">Portal</th>
                <th className="hidden px-4 py-3 lg:table-cell">Posted</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {items.map((j) => (
                <tr key={j.key} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                  <td className="px-4 py-3"><input type="checkbox" checked={selected.has(j.key)} onChange={() => toggle(j.key)} /></td>
                  <td className="max-w-md px-4 py-3">
                    <button className="text-left font-medium transition-colors hover:text-indigo-600 dark:hover:text-indigo-300" onClick={() => setDetail(j.key)}>{j.title}</button>
                    <div className="muted">{j.company}{j.location ? ` · ${j.location}` : ""}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      <Gate label="Location" value={j.location_verdict} />
                      <Gate label="Language" value={j.language_gate} />
                      {j.guard && j.guard !== "clean" && <span className="badge bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300">⚠ guard</span>}
                      {j.fit === "medium" && (
                        <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                          title="The title names a role this profile targets but no stack: check the description">
                          Moderate fit
                        </span>
                      )}
                      {j.application && APPLICATION_BADGE[j.application] && (
                        <span className={`badge ${APPLICATION_BADGE[j.application].style}`} title="Its status in the tracker">
                          {APPLICATION_BADGE[j.application].label}
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3"><ScoreBadge score={j.rank_score} verdict={j.rank_verdict} /></td>
                  <td className="hidden px-4 py-3 whitespace-nowrap md:table-cell">{j.portal}</td>
                  <td className="hidden px-4 py-3 whitespace-nowrap tabular-nums text-slate-600 lg:table-cell dark:text-slate-400">{j.posted_date ?? "—"}</td>
                  <td className="px-4 py-3 text-right whitespace-nowrap">
                    {isTextOnly(j.url) ? (
                      <span className="badge mr-1 bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400" title="Added from its text: there is no page or form to open">
                        from text
                      </span>
                    ) : (
                      <>
                        <button
                          className="btn-primary !py-0.5"
                          disabled={startAssisted.isPending}
                          title="Open the application form for review"
                          onClick={() => startAssisted.mutate({ job_key: j.key }, { onSuccess: (s) => navigate(`/apply?session=${s.id}`) })}
                        >
                          Apply
                        </button>{" "}
                      </>
                    )}
                    <button className="btn-ghost !py-0.5" onClick={() => setDetail(j.key)}>Manage</button>
                    {!isTextOnly(j.url) && <>{" "}<a className="btn-ghost !py-0.5" href={j.url} target="_blank" rel="noreferrer">Open ↗</a></>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-center justify-between border-t border-slate-200 p-3 text-sm dark:border-slate-800">
            <span className="muted">{total} jobs</span>
            <div className="flex gap-2">
              <button className="btn-ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
              <button className="btn-ghost" disabled={(page + 1) * PAGE >= total} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          </div>
        </div>
      )}

      {detail && <JobDetail jobKey={detail} onClose={() => setDetail(null)} />}
      {adding != null && <AddJobModal initialUrl={adding.url} initialMode={adding.mode} onClose={() => { setAdding(null); if (searchParams.get("url")) setSearchParams({}); }} onAdded={added} />}
      <ErrorBox error={startAssisted.error} />
    </div>
  );
}

const STAGES = [
  ["drafted", "Draft"], ["applied", "Applied"], ["interview", "Interview"], ["offer", "Offer"], ["hired", "Hired"],
  ["rejected", "Rejected"], ["no_response", "No response"], ["offer_declined", "Offer declined"], ["withdrawn", "Withdrawn"],
] as const;

function JobDetail({ jobKey, onClose }: { jobKey: string; onClose: () => void }) {
  const qc = useQueryClient();
  const job = useQuery({ queryKey: ["job", jobKey], queryFn: () => api.get<Job>(`/jobs/${encodeURIComponent(jobKey)}`) });
  const [runId, setRunId] = useState<number | null>(null);
  const [stage, setStage] = useState("");
  const [note, setNote] = useState("");
  const navigate = useNavigate();
  const assisted = useStartApply();
  const apply = useMutation({
    mutationFn: (url: string) => startWorkflow("apply", url),
    onSuccess: (r) => setRunId(r.id),
  });
  const saveStage = useMutation({
    mutationFn: () => api.post(`/jobs/${encodeURIComponent(jobKey)}/stage`, { status: stage && stage !== job.data?.tracker?.status ? stage : null, note: note || null }),
    onSuccess: () => {
      setNote("");
      setStage("");
      qc.invalidateQueries({ queryKey: ["job", jobKey] });
      qc.invalidateQueries({ queryKey: ["tracker"] });
    },
  });
  const interview = useMutation({
    mutationFn: () => api.post<{ id: string }>(`/jobs/${encodeURIComponent(jobKey)}/interview`),
    onSuccess: (chat) => {
      qc.invalidateQueries({ queryKey: ["tracker"] });
      navigate(`/interview?chat=${chat.id}`);
    },
  });
  const j = job.data;

  return (
    <Modal title={j ? j.title : "Job"} onClose={onClose} wide xl={!!j?.tracker}>
      <ErrorBox error={job.error || apply.error || assisted.error || saveStage.error || interview.error} />
      {j && (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{j.company}</span>
            {j.location && <span className="muted">· {j.location}</span>}
            <ScoreBadge score={j.rank_score} verdict={j.rank_verdict} />
            <Gate label="Location" value={j.location_verdict} />
            <Gate label="Language" value={j.language_gate} />
          </div>
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Field k="Status" v={j.status} />
            <Field k="Portal" v={j.portal} />
            <Field k="Posted" v={j.posted_date} />
            <Field k="Closes" v={j.deadline} />
            {j.salary && <Field k="Salary" v={j.salary} />}
            {j.remote && <Field k="Work mode" v={WORK_MODE[j.remote]} />}
            {j.employment_type && <Field k="Type" v={j.employment_type} />}
          </dl>
          {j.language_note && <p className="text-amber-700 dark:text-amber-400">{j.language_note}</p>}
          {j.guard && j.guard !== "clean" && <p className="text-amber-700 dark:text-amber-400">⚠ posting_guard: {j.guard}</p>}
          {!!j.strengths?.length && (
            <div>
              <h3 className="mb-1.5 font-semibold text-emerald-700 dark:text-emerald-400">Strengths</h3>
              <ul className="list-disc space-y-1 pl-5">{j.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </div>
          )}
          {!!j.gaps?.length && (
            <div>
              <h3 className="mb-1.5 font-semibold text-amber-700 dark:text-amber-400">Gaps</h3>
              <ul className="list-disc space-y-1 pl-5">{j.gaps.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </div>
          )}
          {j.tracker && (
            <p className="rounded-xl bg-indigo-50 p-2 dark:bg-indigo-950">
              Already in the tracker: <b>{j.tracker.status}</b> ({j.tracker.date})
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {isTextOnly(j.url) ? (
              <p className="muted basis-full text-xs">
                Added from its text: there is no form to open. To apply, paste the link of its application page in Apply → "Start an application".
              </p>
            ) : <button
              className="btn-primary"
              disabled={assisted.isPending}
              title={j.tracker?.cv_file ? "Uses the CV and cover letter of this draft" : "Opens the form now; prepare the CV and cover letter first if you want them attached"}
              onClick={() => assisted.mutate({ job_key: j.key }, { onSuccess: (sess) => navigate(`/apply?session=${sess.id}`) })}
            >
              Apply
            </button>}
            <button className="btn-ghost" disabled={apply.isPending || runId != null} onClick={() => apply.mutate(j.url)}
              title="The agent evaluates the fit and drafts the CV and cover letter (/apply)">
              Prepare CV and cover letter
            </button>
            <button className="btn-ghost" disabled={interview.isPending} onClick={() => interview.mutate()}
              title="Chat to prepare for the interview of this posting">
              Prepare interview
            </button>
            <button className="btn-ghost" onClick={() => navigate(`/profile?tab=vacancies&job=${encodeURIComponent(j.key)}`)}
              title="Requirements, fit, gaps and a CV tailored to this posting">
              Analyze fit and tailor CV
            </button>
            {!isTextOnly(j.url) && <a className="btn-ghost" href={j.url} target="_blank" rel="noreferrer">Open posting ↗</a>}
          </div>
          <div className="grid gap-3 rounded-xl bg-slate-100 p-3 sm:grid-cols-3 dark:bg-slate-800/60">
            <div>
              <label className="label">Pipeline status</label>
              <select className="input" value={stage || j.tracker?.status || ""} onChange={(e) => setStage(e.target.value)}>
                {!j.tracker && <option value="">Not in the pipeline</option>}
                {STAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
            <div className="sm:col-span-2">
              <label className="label">Note (added with the date)</label>
              <div className="flex gap-2">
                <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. recruiter called" />
                <button className="btn-primary shrink-0" disabled={saveStage.isPending || (!stage && !note.trim())} onClick={() => saveStage.mutate()}>
                  Save
                </button>
              </div>
            </div>
          </div>

          {j.tracker && (
            <div className="border-t border-slate-200/80 pt-4 dark:border-slate-800">
              <DocumentsPanel rowId={j.tracker.id} />
            </div>
          )}
          {runId && (
            <div>
              <p className="muted mb-2">
                The agent runs /apply in the workspace: it evaluates the fit, drafts the CV and cover letter, reviews them and compiles them. This can take several minutes.
              </p>
              <RunLog runId={runId} />
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

const WORK_MODE = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" } as const;

function Field({ k, v }: { k: string; v?: string | null }) {
  return (
    <div className="rounded-xl bg-slate-100 px-3 py-2 dark:bg-slate-800/60">
      <dt className="text-xs text-slate-500 dark:text-slate-400">{k}</dt>
      <dd className="font-medium">{v || "—"}</dd>
    </div>
  );
}

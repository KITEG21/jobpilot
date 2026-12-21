import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { DocumentsPanel } from "../components/DocumentsPanel";
import { useStartApply } from "./Apply";
import { FilterBar, FilterPill, SearchInput, Segmented, SortPill, useStoredState } from "../components/filters";
import { Empty, ErrorBox, Modal, PageHeader } from "../components/ui";
import { api, type TrackerRow } from "../lib/api";

const COLUMNS = [
  { status: "drafted", label: "Draft", dot: "bg-slate-400" },
  { status: "applied", label: "Applied", dot: "bg-sky-500" },
  { status: "interview", label: "Interview", dot: "bg-indigo-500" },
  { status: "offer", label: "Offer", dot: "bg-emerald-500" },
];
const SORTS: Record<string, { label: string; compare: (a: TrackerRow, b: TrackerRow) => number }> = {
  newest: { label: "Newest first", compare: (a, b) => b.date.localeCompare(a.date) || b.id - a.id },
  oldest: { label: "Oldest first", compare: (a, b) => a.date.localeCompare(b.date) || a.id - b.id },
  fit: { label: "Best fit", compare: (a, b) => (Number(b.fit_rating) || -1) - (Number(a.fit_rating) || -1) },
  deadline: { label: "Closing soonest", compare: (a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999") },
  company: { label: "Company A–Z", compare: (a, b) => a.company.localeCompare(b.company) },
};
const VIEWS = [
  { value: "active", label: "Active" },
  { value: "closed", label: "Closed" },
  { value: "all", label: "All" },
];
const DEFAULT_FILTERS = { q: "", view: "active", channel: "", sort: "newest" };
type Filters = typeof DEFAULT_FILTERS;

const CLOSED_LABEL: Record<string, string> = {
  hired: "Hired", rejected: "Rejected", no_response: "No response", offer_declined: "Offer declined", withdrawn: "Withdrawn",
};

export default function PipelinePage() {
  const tracker = useQuery({
    queryKey: ["tracker"],
    queryFn: () => api.get<{ statuses: string[]; final: string[]; rows: TrackerRow[] }>("/tracker"),
  });
  const [open, setOpen] = useState<TrackerRow | null>(null);
  const [f, setF] = useStoredState<Filters>("jobpilot.pipeline.filters", DEFAULT_FILTERS);
  const setFilter = (patch: Partial<Filters>) => setF({ ...f, ...patch });
  const all = tracker.data?.rows ?? [];
  const words = f.q.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const rows = all
    .filter((r) => !f.channel || r.channel === f.channel)
    .filter((r) => words.every((w) => `${r.company} ${r.role} ${r.sector} ${r.notes}`.toLocaleLowerCase().includes(w)))
    .sort((SORTS[f.sort] ?? SORTS.newest).compare);
  const closed = rows.filter((r) => r.is_final);
  const active = rows.filter((r) => !r.is_final);
  const channels = [...new Set(all.map((r) => r.channel).filter(Boolean))].sort();
  const filtered = f.q !== "" || f.channel !== "";
  const showBoard = f.view !== "closed";
  const showClosed = f.view !== "active";

  return (
    <div>
      <PageHeader
        title="Pipeline"
        subtitle="Your applications in job_search_tracker.csv. Changes follow /outcome's rules: only status, notes and date are touched."
      />
      <FilterBar
        main={
          <>
            <SearchInput className="w-full sm:w-auto sm:flex-1" value={f.q} placeholder="Search company, role, sector or notes" onChange={(q) => setFilter({ q })} />
            <Segmented
              label="Applications"
              value={f.view}
              options={VIEWS.map((v) => ({ ...v, count: v.value === "active" ? active.length : v.value === "closed" ? closed.length : rows.length }))}
              onChange={(view) => setFilter({ view })}
            />
            <SortPill value={f.sort} options={Object.entries(SORTS).map(([value, o]) => ({ value, label: o.label }))} onChange={(sort) => setFilter({ sort })} />
          </>
        }
        pills={channels.length > 1 && (
          <FilterPill label="Channel" value={f.channel} options={[{ value: "", label: "All" }, ...channels.map((c) => ({ value: c, label: c }))]}
            onChange={(channel) => setFilter({ channel })} />
        )}
        count={`${f.view === "active" ? active.length : f.view === "closed" ? closed.length : rows.length} of ${all.length}`}
        canClear={filtered}
        onClear={() => setFilter({ q: "", channel: "" })}
      />
      <ErrorBox error={tracker.error} />
      {tracker.isSuccess && filtered && !rows.length && <Empty>No applications match these filters.</Empty>}
      {showBoard && <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {COLUMNS.map((c) => {
          const items = rows.filter((r) => r.status === c.status);
          return (
            <div key={c.status} className="rounded-2xl border border-slate-200/70 bg-slate-100/60 p-3 dark:border-slate-800/70 dark:bg-slate-900/40">
              <h2 className="mb-3 flex items-center justify-between px-1 text-sm font-semibold">
                <span className="flex items-center gap-2"><span className={`size-2 rounded-full ${c.dot}`} />{c.label}</span>
                <span className="badge bg-white tabular-nums text-slate-600 dark:bg-slate-800 dark:text-slate-300">{items.length}</span>
              </h2>
              <div className="-m-1 max-h-[70vh] space-y-2 overflow-y-auto p-1">
                {!items.length && <p className="rounded-xl border border-dashed border-slate-300 py-6 text-center text-xs text-slate-400 dark:border-slate-700">Empty</p>}
                {items.map((r) => <RowCard key={r.id} row={r} onClick={() => setOpen(r)} />)}
              </div>
            </div>
          );
        })}
      </div>}
      {showClosed && !!closed.length && (
        <div className={`card overflow-x-auto !p-0 ${showBoard ? "mt-6" : ""}`}>
          <table className="w-full text-sm">
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {closed.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50" onClick={() => setOpen(r)}>
                  <td className="px-4 py-3 font-medium">{r.company}</td>
                  <td className="px-4 py-3">{r.role}</td>
                  <td className="px-4 py-3">{CLOSED_LABEL[r.status] ?? r.status}</td>
                  <td className="px-4 py-3 muted">{r.date}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && <RowModal row={open} statuses={tracker.data?.statuses ?? []} onClose={() => setOpen(null)} />}
    </div>
  );
}

function RowCard({ row, onClick }: { row: TrackerRow; onClick: () => void }) {
  return (
    <button onClick={onClick} className="card-interactive block w-full !p-3.5 text-left">
      <div className="text-sm font-medium">{row.role}</div>
      <div className="muted">{row.company}</div>
      <div className="mt-2 flex flex-wrap gap-1 text-xs text-slate-500 dark:text-slate-400">
        <span>{row.date}</span>
        {row.fit_rating && <span>· fit {row.fit_rating}</span>}
        {row.deadline && <span>· closes {row.deadline}</span>}
      </div>
    </button>
  );
}

function RowModal({ row, statuses, onClose }: { row: TrackerRow; statuses: string[]; onClose: () => void }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState(row.status);
  const [note, setNote] = useState("");
  const navigate = useNavigate();
  const assisted = useStartApply();
  const save = useMutation({
    mutationFn: () => api.put(`/tracker/${row.id}`, { status: status !== row.status ? status : null, note: note || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tracker"] });
      onClose();
    },
  });
  const interview = useMutation({
    mutationFn: () => api.post<{ id: string }>("/interview", { company: row.company, role: row.role }),
    onSuccess: (chat) => navigate(`/interview?chat=${chat.id}`),
  });

  return (
    <Modal title={`${row.role} · ${row.company}`} onClose={onClose} wide xl={!!(row.cv_file || row.cover_letter_file)}>
      <div className="space-y-4 text-sm">
        <p className="muted">{row.sector} · {row.channel} · {row.date}{row.fit_rating ? ` · fit ${row.fit_rating}` : ""}</p>
        {row.notes && <p className="whitespace-pre-wrap rounded-xl bg-slate-100 p-3 dark:bg-slate-800">{row.notes}</p>}
        <div className="flex flex-wrap gap-2">
          {row.source && <a className="btn-ghost" href={row.source} target="_blank" rel="noreferrer">Posting ↗</a>}
          {row.status === "drafted" && row.source?.startsWith("http") && (
            <button
              className="btn-primary"
              disabled={assisted.isPending}
              onClick={() => assisted.mutate({ tracker_row: row.id }, { onSuccess: (sess) => navigate(`/apply?session=${sess.id}`) })}
            >
              Assisted apply
            </button>
          )}
          <button className="btn-ghost" disabled={interview.isPending} onClick={() => interview.mutate()}>
            Prepare interview
          </button>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="label">Status</label>
            <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
              {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="label">Note (added with the date; no commas or quotes)</label>
            <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. technical interview scheduled" />
          </div>
        </div>
        <ErrorBox error={save.error || interview.error || assisted.error} />
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Close</button>
          <button className="btn-primary" disabled={save.isPending || (status === row.status && !note)} onClick={() => save.mutate()}>Save</button>
        </div>
        {(row.cv_file || row.cover_letter_file) && (
          <div className="border-t border-slate-200/80 pt-4 dark:border-slate-800">
            <DocumentsPanel rowId={row.id} />
          </div>
        )}
      </div>
    </Modal>
  );
}

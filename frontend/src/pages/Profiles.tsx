import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { RunLog } from "../components/RunLog";
import { Empty, ErrorBox, ListInput, Modal, PageHeader } from "../components/ui";
import { api, type CustomSource, type Portal, type SearchProfile } from "../lib/api";

type Draft = Omit<SearchProfile, "id" | "last_run_at" | "job_count" | "open_count">;

const EMPTY: Draft = {
  name: "",
  description: "",
  queries: [],
  title_keywords: [],
  exclude_keywords: [],
  location: null,
  remote_only: true,
  portals: [],
  jobage_days: 14,
  limit_per_query: 20,
  schedule_hours: 0,
  auto_rank: false,
  auto_rank_limit: 10,
  min_score: 0,
  cv_variant: null,
  active: true,
};

export default function ProfilesPage() {
  const qc = useQueryClient();
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => api.get<SearchProfile[]>("/search-profiles") });
  const [editing, setEditing] = useState<{ id?: number; draft: Draft } | null>(null);
  const [runs, setRuns] = useState<Record<number, number>>({});

  const run = useMutation({
    mutationFn: (id: number) => api.post<{ id: number }>(`/search-profiles/${id}/run`),
    onSuccess: (r, id) => setRuns((prev) => ({ ...prev, [id]: r.id })),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.del(`/search-profiles/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profiles"] }),
  });

  return (
    <div>
      <PageHeader
        title="Search profiles"
        subtitle="Saved searches per goal. They run with the workspace's portal CLIs and can be scheduled. They are mirrored in search-queries.md."
        actions={<button className="btn-primary" onClick={() => setEditing({ draft: { ...EMPTY } })}>New profile</button>}
      />
      <ErrorBox error={profiles.error || run.error || remove.error} />
      {profiles.isSuccess && !profiles.data.length && <Empty>Create your first profile, for example "Backend .NET".</Empty>}
      <div className="grid gap-4 lg:grid-cols-2">
        {profiles.data?.map((p) => (
          <div key={p.id} className="card space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold">
                  {p.name} {!p.active && <span className="badge bg-slate-200 dark:bg-slate-800">paused</span>}
                </h2>
                {p.description && <p className="muted">{p.description}</p>}
              </div>
              <Link to={`/jobs?profile=${p.id}`} className="btn-ghost !py-0.5 shrink-0" title="Jobs found by this profile">
                {p.open_count} open / {p.job_count}
              </Link>
            </div>
            <div className="flex flex-wrap gap-1">
              {p.queries.map((q) => <span key={q} className="badge bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">{q}</span>)}
            </div>
            <p className="muted">
              {p.portals.length ? p.portals.join(", ") : "all active portals and sources"} · last {p.jobage_days} days
              {p.remote_only ? " · remote only" : ""}{p.location ? ` · ${p.location}` : ""}
              <br />
              {p.schedule_hours ? `every ${p.schedule_hours} h` : "manual"}
              {p.auto_rank ? ` · autorank (up to ${p.auto_rank_limit})` : ""}
              {p.last_run_at ? ` · last run: ${new Date(p.last_run_at).toLocaleString()}` : ""}
            </p>
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate(p.id)}>Run now</button>
              <button className="btn-ghost" onClick={() => setEditing({ id: p.id, draft: { ...p } })}>Edit</button>
              <button className="btn-danger" onClick={() => confirm(`Delete "${p.name}"? The jobs are not deleted.`) && remove.mutate(p.id)}>
                Delete
              </button>
            </div>
            {runs[p.id] && <RunLog runId={runs[p.id]} compact />}
          </div>
        ))}
      </div>
      {editing && <ProfileForm initial={editing.draft} id={editing.id} onClose={() => setEditing(null)} />}
    </div>
  );
}

function ProfileForm({ initial, id, onClose }: { initial: Draft; id?: number; onClose: () => void }) {
  const qc = useQueryClient();
  const [d, setD] = useState<Draft>(initial);
  const portals = useQuery({ queryKey: ["portals"], queryFn: () => api.get<Portal[]>("/portals") });
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get<CustomSource[]>("/sources") });
  const choices = [
    ...(portals.data?.filter((p) => p.has_cli).map((p) => ({ id: p.id, enabled: p.enabled, label: p.id })) ?? []),
    ...(sources.data?.map((s) => ({ id: s.slug, enabled: s.enabled, label: `${s.name} (no-code)` })) ?? []),
  ];
  const save = useMutation({
    mutationFn: () => (id ? api.put(`/search-profiles/${id}`, d) : api.post("/search-profiles", d)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["profiles"] });
      onClose();
    },
  });
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((prev) => ({ ...prev, [k]: v }));

  return (
    <Modal title={id ? `Edit "${initial.name}"` : "New search profile"} onClose={onClose} wide>
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div>
          <label className="label">Name</label>
          <input className="input" required value={d.name} onChange={(e) => set("name", e.target.value)} />
        </div>
        <div>
          <label className="label">Description</label>
          <input className="input" value={d.description} onChange={(e) => set("description", e.target.value)} />
        </div>
        <div>
          <label className="label">Queries (one per line, in each language)</label>
          <ListInput value={d.queries} onChange={(v) => set("queries", v)} placeholder={".NET\nC# backend\n.NET developer"} />
        </div>
        <div>
          <label className="label">Title keywords = high fit</label>
          <ListInput value={d.title_keywords} onChange={(v) => set("title_keywords", v)} placeholder={".NET\nC#"} />
        </div>
        <div>
          <label className="label">Exclude titles containing</label>
          <ListInput value={d.exclude_keywords} onChange={(v) => set("exclude_keywords", v)} placeholder={"Tech Lead\nManager\nStaff"} />
        </div>
        <div>
          <label className="label">Location (for portals that use it, e.g. LinkedIn)</label>
          <input className="input" value={d.location ?? ""} placeholder="Brazil / Remote" onChange={(e) => set("location", e.target.value || null)} />
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={d.remote_only} onChange={(e) => set("remote_only", e.target.checked)} /> Remote only
          </label>
        </div>
        <div className="sm:col-span-2">
          <label className="label">Portals and sources (none checked = all active ones)</label>
          <div className="flex flex-wrap gap-3">
            {choices.map((p) => (
              <label key={p.id} className={`flex items-center gap-1.5 text-sm ${p.enabled ? "" : "opacity-60"}`}>
                <input
                  type="checkbox"
                  checked={d.portals.includes(p.id)}
                  onChange={(e) => set("portals", e.target.checked ? [...d.portals, p.id] : d.portals.filter((x) => x !== p.id))}
                />
                {p.label}
              </label>
            ))}
          </div>
        </div>
        <NumberField label="Maximum age (days)" value={d.jobage_days} onChange={(v) => set("jobage_days", v)} min={1} max={60} />
        <NumberField label="Results per query" value={d.limit_per_query} onChange={(v) => set("limit_per_query", v)} min={1} max={100} />
        <NumberField label="Run every N hours (0 = manual)" value={d.schedule_hours} onChange={(v) => set("schedule_hours", v)} min={0} max={168} />
        <div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={d.auto_rank} onChange={(e) => set("auto_rank", e.target.checked)} /> Rank new jobs with AI
          </label>
          {d.auto_rank && (
            <NumberField label="Maximum per run" value={d.auto_rank_limit} onChange={(v) => set("auto_rank_limit", v)} min={1} max={50} />
          )}
        </div>
        <div>
          <label className="label">CV variant (optional, path in the workspace)</label>
          <input className="input" value={d.cv_variant ?? ""} placeholder="cv/main_dotnet.tex" onChange={(e) => set("cv_variant", e.target.value || null)} />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={d.active} onChange={(e) => set("active", e.target.checked)} /> Active
        </label>
        <div className="sm:col-span-2">
          <ErrorBox error={save.error} />
        </div>
        <div className="flex justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={save.isPending}>Save</button>
        </div>
      </form>
    </Modal>
  );
}

function NumberField({ label, value, onChange, min, max }: { label: string; value: number; onChange: (v: number) => void; min: number; max: number }) {
  return (
    <div>
      <label className="label">{label}</label>
      <input className="input" type="number" min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  );
}

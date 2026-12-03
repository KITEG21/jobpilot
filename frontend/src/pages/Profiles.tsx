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
        title="Perfiles de búsqueda"
        subtitle="Búsquedas guardadas por objetivo. Se ejecutan con los CLIs de portales del workspace y se pueden programar. Se reflejan en search-queries.md."
        actions={<button className="btn-primary" onClick={() => setEditing({ draft: { ...EMPTY } })}>Nuevo perfil</button>}
      />
      <ErrorBox error={profiles.error || run.error || remove.error} />
      {profiles.isSuccess && !profiles.data.length && <Empty>Crea tu primer perfil, por ejemplo «.NET Backend».</Empty>}
      <div className="grid gap-4 lg:grid-cols-2">
        {profiles.data?.map((p) => (
          <div key={p.id} className="card space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold">
                  {p.name} {!p.active && <span className="badge bg-slate-200 dark:bg-slate-800">pausado</span>}
                </h2>
                {p.description && <p className="muted">{p.description}</p>}
              </div>
              <Link to={`/ofertas?perfil=${p.id}`} className="btn-ghost !py-0.5 shrink-0" title="Ofertas encontradas por este perfil">
                {p.open_count} abiertas / {p.job_count}
              </Link>
            </div>
            <div className="flex flex-wrap gap-1">
              {p.queries.map((q) => <span key={q} className="badge bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">{q}</span>)}
            </div>
            <p className="muted">
              {p.portals.length ? p.portals.join(", ") : "todos los portales y fuentes activos"} · últimos {p.jobage_days} días
              {p.remote_only ? " · solo remoto" : ""}{p.location ? ` · ${p.location}` : ""}
              <br />
              {p.schedule_hours ? `cada ${p.schedule_hours} h` : "manual"}
              {p.auto_rank ? ` · autorank (hasta ${p.auto_rank_limit})` : ""}
              {p.last_run_at ? ` · última: ${new Date(p.last_run_at).toLocaleString()}` : ""}
            </p>
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate(p.id)}>Ejecutar ahora</button>
              <button className="btn-ghost" onClick={() => setEditing({ id: p.id, draft: { ...p } })}>Editar</button>
              <button className="btn-danger" onClick={() => confirm(`¿Eliminar «${p.name}»? Las ofertas no se borran.`) && remove.mutate(p.id)}>
                Eliminar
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
    ...(sources.data?.map((s) => ({ id: s.slug, enabled: s.enabled, label: `${s.name} (sin código)` })) ?? []),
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
    <Modal title={id ? `Editar «${initial.name}»` : "Nuevo perfil de búsqueda"} onClose={onClose} wide>
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div>
          <label className="label">Nombre</label>
          <input className="input" required value={d.name} onChange={(e) => set("name", e.target.value)} />
        </div>
        <div>
          <label className="label">Descripción</label>
          <input className="input" value={d.description} onChange={(e) => set("description", e.target.value)} />
        </div>
        <div>
          <label className="label">Queries (una por línea, en cada idioma)</label>
          <ListInput value={d.queries} onChange={(v) => set("queries", v)} placeholder={".NET\nC# backend\ndesarrollador .NET"} />
        </div>
        <div>
          <label className="label">Palabras en el título = encaje alto</label>
          <ListInput value={d.title_keywords} onChange={(v) => set("title_keywords", v)} placeholder={".NET\nC#"} />
        </div>
        <div>
          <label className="label">Excluir títulos con</label>
          <ListInput value={d.exclude_keywords} onChange={(v) => set("exclude_keywords", v)} placeholder={"Tech Lead\nManager\nStaff"} />
        </div>
        <div>
          <label className="label">Ubicación (para portales que la usan, p. ej. LinkedIn)</label>
          <input className="input" value={d.location ?? ""} placeholder="Brazil / Remote" onChange={(e) => set("location", e.target.value || null)} />
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={d.remote_only} onChange={(e) => set("remote_only", e.target.checked)} /> Solo remoto
          </label>
        </div>
        <div className="sm:col-span-2">
          <label className="label">Portales y fuentes (ninguno marcado = todos los activos)</label>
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
        <NumberField label="Antigüedad máxima (días)" value={d.jobage_days} onChange={(v) => set("jobage_days", v)} min={1} max={60} />
        <NumberField label="Resultados por query" value={d.limit_per_query} onChange={(v) => set("limit_per_query", v)} min={1} max={100} />
        <NumberField label="Ejecutar cada N horas (0 = manual)" value={d.schedule_hours} onChange={(v) => set("schedule_hours", v)} min={0} max={168} />
        <div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={d.auto_rank} onChange={(e) => set("auto_rank", e.target.checked)} /> Rankear con IA las nuevas
          </label>
          {d.auto_rank && (
            <NumberField label="Máximo por ejecución" value={d.auto_rank_limit} onChange={(v) => set("auto_rank_limit", v)} min={1} max={50} />
          )}
        </div>
        <div>
          <label className="label">Variante de CV (opcional, ruta en el workspace)</label>
          <input className="input" value={d.cv_variant ?? ""} placeholder="cv/main_dotnet.tex" onChange={(e) => set("cv_variant", e.target.value || null)} />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={d.active} onChange={(e) => set("active", e.target.checked)} /> Activo
        </label>
        <div className="sm:col-span-2">
          <ErrorBox error={save.error} />
        </div>
        <div className="flex justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancelar</button>
          <button className="btn-primary" disabled={save.isPending}>Guardar</button>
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

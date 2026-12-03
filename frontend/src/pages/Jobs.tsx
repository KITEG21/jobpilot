import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useStartApply } from "./Apply";
import { AddJobModal, type NextStep } from "../components/AddJob";
import { DocumentsPanel } from "../components/DocumentsPanel";
import { RunLog } from "../components/RunLog";
import { Empty, ErrorBox, Gate, Modal, PageHeader, ScoreBadge } from "../components/ui";
import { api, startWorkflow, type Job, type SearchProfile } from "../lib/api";

const STATUS_OPTIONS = [
  { value: "new,ranked", label: "Abiertas (nuevas + rankeadas)" },
  { value: "new", label: "Nuevas" },
  { value: "ranked", label: "Rankeadas" },
  { value: "unreachable", label: "Inaccesibles" },
  { value: "expired", label: "Expiradas" },
  { value: "skipped", label: "Descartadas" },
];

export default function JobsPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("new,ranked");
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const startAssisted = useStartApply();
  // ?url=… opens the form already filled in (e.g. from a bookmarklet)
  const [adding, setAdding] = useState<string | null>(searchParams.get("url"));
  const [profileId, setProfileId] = useState(searchParams.get("perfil") ?? "");
  const [portal, setPortal] = useState("");
  const [q, setQ] = useState("");
  const [minScore, setMinScore] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [detail, setDetail] = useState<string | null>(null);
  const [runId, setRunId] = useState<{ id: number; title: string } | null>(null);
  const [page, setPage] = useState(0);
  const PAGE = 50;

  const params = new URLSearchParams();
  status.split(",").forEach((s) => params.append("status", s));
  if (profileId) params.set("profile_id", profileId);
  if (portal) params.set("portal", portal);
  if (q) params.set("q", q);
  if (minScore) params.set("min_score", minScore);
  params.set("limit", String(PAGE));
  params.set("offset", String(page * PAGE));

  const jobs = useQuery({ queryKey: ["jobs", params.toString()], queryFn: () => api.get<{ total: number; items: Job[] }>(`/jobs?${params}`) });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => api.get<SearchProfile[]>("/search-profiles") });
  const stats = useQuery({ queryKey: ["jobstats"], queryFn: () => api.get<{ open_by_portal: Record<string, number> }>("/jobs/stats") });

  const triage = useMutation({
    mutationFn: (keys: string[]) => api.post<{ id: number }>("/ranking/triage", { keys, limit: Math.min(keys.length, 50) }),
    onSuccess: (r, keys) => {
      setRunId({ id: r.id, title: `Triaje de ${keys.length} ofertas` });
      setSelected(new Set());
    },
  });
  const skip = useMutation({
    mutationFn: async (keys: string[]) => {
      for (const k of keys) await api.put(`/jobs/${encodeURIComponent(k)}/status`, { status: "skipped", reason: "descartada en JobPilot" });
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
      navigate(`/mi-perfil?tab=vacantes&job=${encodeURIComponent(key)}&auto=1`);
    } else if (next === "assisted") {
      startAssisted.mutate({ job_key: key }, { onSuccess: (s) => navigate(`/aplicar?sesion=${s.id}`) });
    } else if (next === "apply") {
      const r = await startWorkflow("apply", url);
      setRunId({ id: r.id, title: "Preparando la aplicación (/apply)" });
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

  const items = jobs.data?.items ?? [];
  const total = jobs.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        title="Ofertas"
        subtitle="Las ofertas de job_scraper/seen_jobs.json: las mismas que ven /scrape y /rank."
        actions={
          <>
            <button className="btn-primary" onClick={() => setAdding("")}>Añadir por enlace</button>
            <button className="btn-ghost" disabled={!selected.size || triage.isPending} onClick={() => triage.mutate([...selected])}>
              Rankear con IA ({selected.size})
            </button>
            <button className="btn-ghost" disabled={!selected.size || skip.isPending} onClick={() => skip.mutate([...selected])}>
              Descartar ({selected.size})
            </button>
          </>
        }
      />

      <div className="card mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div>
          <label className="label">Estado</label>
          <select className="input" value={status} onChange={(e) => { setStatus(e.target.value); setPage(0); }}>
            {STATUS_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label className="label">Perfil de búsqueda</label>
          <select className="input" value={profileId} onChange={(e) => { setProfileId(e.target.value); setPage(0); }}>
            <option value="">Todos</option>
            {profiles.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <div>
          <label className="label">Portal</label>
          <select className="input" value={portal} onChange={(e) => { setPortal(e.target.value); setPage(0); }}>
            <option value="">Todos</option>
            {Object.keys(stats.data?.open_by_portal ?? {}).sort().map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div>
          <label className="label">Buscar</label>
          <input className="input" value={q} placeholder="título, empresa, ubicación" onChange={(e) => { setQ(e.target.value); setPage(0); }} />
        </div>
        <div>
          <label className="label">Puntuación mínima</label>
          <input className="input" type="number" min={0} max={100} value={minScore} onChange={(e) => { setMinScore(e.target.value); setPage(0); }} />
        </div>
      </div>

      <ErrorBox error={jobs.error || triage.error || skip.error} />

      {runId && (
        <div className="card mb-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="font-semibold">{runId.title}</h3>
            <button className="btn-ghost !py-0.5" onClick={() => setRunId(null)}>Ocultar</button>
          </div>
          <RunLog runId={runId.id} compact />
        </div>
      )}

      {jobs.isSuccess && !items.length ? (
        <Empty>No hay ofertas con estos filtros. Ejecuta un perfil de búsqueda en «Perfiles de búsqueda».</Empty>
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
                <th className="px-4 py-3">Oferta</th>
                <th className="px-4 py-3">Puntuación</th>
                <th className="hidden px-4 py-3 md:table-cell">Portal</th>
                <th className="hidden px-4 py-3 lg:table-cell">Publicada</th>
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
                      <Gate label="Ubicación" value={j.location_verdict} />
                      <Gate label="Idioma" value={j.language_gate} />
                      {j.guard && j.guard !== "clean" && <span className="badge bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300">⚠ guard</span>}
                    </div>
                  </td>
                  <td className="px-4 py-3"><ScoreBadge score={j.rank_score} verdict={j.rank_verdict} /></td>
                  <td className="hidden px-4 py-3 whitespace-nowrap md:table-cell">{j.portal}</td>
                  <td className="hidden px-4 py-3 whitespace-nowrap tabular-nums text-slate-600 lg:table-cell dark:text-slate-400">{j.posted_date ?? "—"}</td>
                  <td className="px-4 py-3 text-right">
                    <a className="btn-ghost !py-0.5" href={j.url} target="_blank" rel="noreferrer">Abrir ↗</a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-center justify-between border-t border-slate-200 p-3 text-sm dark:border-slate-800">
            <span className="muted">{total} ofertas</span>
            <div className="flex gap-2">
              <button className="btn-ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>Anterior</button>
              <button className="btn-ghost" disabled={(page + 1) * PAGE >= total} onClick={() => setPage(page + 1)}>Siguiente</button>
            </div>
          </div>
        </div>
      )}

      {detail && <JobDetail jobKey={detail} onClose={() => setDetail(null)} />}
      {adding != null && <AddJobModal initialUrl={adding} onClose={() => { setAdding(null); if (searchParams.get("url")) setSearchParams({}); }} onAdded={added} />}
      <ErrorBox error={startAssisted.error} />
    </div>
  );
}

function JobDetail({ jobKey, onClose }: { jobKey: string; onClose: () => void }) {
  const job = useQuery({ queryKey: ["job", jobKey], queryFn: () => api.get<Job>(`/jobs/${encodeURIComponent(jobKey)}`) });
  const [runId, setRunId] = useState<number | null>(null);
  const navigate = useNavigate();
  const assisted = useStartApply();
  const apply = useMutation({
    mutationFn: (url: string) => startWorkflow("apply", url),
    onSuccess: (r) => setRunId(r.id),
  });
  const j = job.data;

  return (
    <Modal title={j ? j.title : "Oferta"} onClose={onClose} wide xl={!!j?.tracker}>
      <ErrorBox error={job.error || apply.error || assisted.error} />
      {j && (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{j.company}</span>
            {j.location && <span className="muted">· {j.location}</span>}
            <ScoreBadge score={j.rank_score} verdict={j.rank_verdict} />
            <Gate label="Ubicación" value={j.location_verdict} />
            <Gate label="Idioma" value={j.language_gate} />
          </div>
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Field k="Estado" v={j.status} />
            <Field k="Portal" v={j.portal} />
            <Field k="Publicada" v={j.posted_date} />
            <Field k="Cierra" v={j.deadline} />
          </dl>
          {j.language_note && <p className="text-amber-700 dark:text-amber-400">{j.language_note}</p>}
          {j.guard && j.guard !== "clean" && <p className="text-amber-700 dark:text-amber-400">⚠ posting_guard: {j.guard}</p>}
          {!!j.strengths?.length && (
            <div>
              <h3 className="mb-1.5 font-semibold text-emerald-700 dark:text-emerald-400">Fortalezas</h3>
              <ul className="list-disc space-y-1 pl-5">{j.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </div>
          )}
          {!!j.gaps?.length && (
            <div>
              <h3 className="mb-1.5 font-semibold text-amber-700 dark:text-amber-400">Brechas</h3>
              <ul className="list-disc space-y-1 pl-5">{j.gaps.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </div>
          )}
          {j.tracker && (
            <p className="rounded-xl bg-indigo-50 p-2 dark:bg-indigo-950">
              Ya está en el tracker: <b>{j.tracker.status}</b> ({j.tracker.date})
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <a className="btn-ghost" href={j.url} target="_blank" rel="noreferrer">Abrir oferta ↗</a>
            <button className="btn-primary" disabled={apply.isPending || runId != null} onClick={() => apply.mutate(j.url)}>
              Preparar aplicación (/apply)
            </button>
            <button className="btn-ghost" onClick={() => navigate(`/mi-perfil?tab=vacantes&job=${encodeURIComponent(j.key)}`)}
              title="Requisitos, encaje, carencias y un CV adaptado a esta oferta">
              Analizar encaje y adaptar CV
            </button>
            <button
              className="btn-ghost"
              disabled={assisted.isPending}
              title={j.tracker ? "Usa el CV y la carta de este borrador" : "Prepara antes el CV y la carta con /apply para adjuntarlos"}
              onClick={() => assisted.mutate({ job_key: j.key }, { onSuccess: (sess) => navigate(`/aplicar?sesion=${sess.id}`) })}
            >
              Aplicar asistido
            </button>
          </div>
          {j.tracker && (
            <div className="border-t border-slate-200/80 pt-4 dark:border-slate-800">
              <DocumentsPanel rowId={j.tracker.id} />
            </div>
          )}
          {runId && (
            <div>
              <p className="muted mb-2">
                El agente ejecuta /apply en el workspace: evalúa el encaje, redacta el CV y la carta, los revisa y los compila. Puede tardar varios minutos.
              </p>
              <RunLog runId={runId} />
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function Field({ k, v }: { k: string; v?: string | null }) {
  return (
    <div className="rounded-xl bg-slate-100 px-3 py-2 dark:bg-slate-800/60">
      <dt className="text-xs text-slate-500 dark:text-slate-400">{k}</dt>
      <dd className="font-medium">{v || "—"}</dd>
    </div>
  );
}

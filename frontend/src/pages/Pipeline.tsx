import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { DocumentsPanel } from "../components/DocumentsPanel";
import { RunLog } from "../components/RunLog";
import { useStartApply } from "./Apply";
import { ErrorBox, Modal, PageHeader } from "../components/ui";
import { api, startWorkflow, type TrackerRow } from "../lib/api";

const COLUMNS = [
  { status: "drafted", label: "Borrador", dot: "bg-slate-400" },
  { status: "applied", label: "Enviada", dot: "bg-sky-500" },
  { status: "interview", label: "Entrevista", dot: "bg-indigo-500" },
  { status: "offer", label: "Oferta", dot: "bg-emerald-500" },
];
const CLOSED_LABEL: Record<string, string> = {
  hired: "Contratado", rejected: "Rechazado", no_response: "Sin respuesta", offer_declined: "Oferta rechazada", withdrawn: "Retirada",
};

export default function PipelinePage() {
  const tracker = useQuery({
    queryKey: ["tracker"],
    queryFn: () => api.get<{ statuses: string[]; final: string[]; rows: TrackerRow[] }>("/tracker"),
  });
  const [open, setOpen] = useState<TrackerRow | null>(null);
  const [showClosed, setShowClosed] = useState(false);
  const rows = tracker.data?.rows ?? [];
  const closed = rows.filter((r) => r.is_final);

  return (
    <div>
      <PageHeader
        title="Pipeline"
        subtitle="Tus aplicaciones en job_search_tracker.csv. Los cambios siguen las reglas de /outcome: solo se tocan status, notes y date."
        actions={<button className="btn-ghost" onClick={() => setShowClosed(!showClosed)}>{showClosed ? "Ocultar" : "Ver"} cerradas ({closed.length})</button>}
      />
      <ErrorBox error={tracker.error} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {COLUMNS.map((c) => {
          const items = rows.filter((r) => r.status === c.status).reverse();
          return (
            <div key={c.status} className="rounded-2xl border border-slate-200/70 bg-slate-100/60 p-3 dark:border-slate-800/70 dark:bg-slate-900/40">
              <h2 className="mb-3 flex items-center justify-between px-1 text-sm font-semibold">
                <span className="flex items-center gap-2"><span className={`size-2 rounded-full ${c.dot}`} />{c.label}</span>
                <span className="badge bg-white tabular-nums text-slate-600 dark:bg-slate-800 dark:text-slate-300">{items.length}</span>
              </h2>
              <div className="-m-1 max-h-[70vh] space-y-2 overflow-y-auto p-1">
                {!items.length && <p className="rounded-xl border border-dashed border-slate-300 py-6 text-center text-xs text-slate-400 dark:border-slate-700">Vacío</p>}
                {items.map((r) => <RowCard key={r.id} row={r} onClick={() => setOpen(r)} />)}
              </div>
            </div>
          );
        })}
      </div>
      {showClosed && (
        <div className="card mt-6 overflow-x-auto !p-0">
          <table className="w-full text-sm">
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {[...closed].reverse().map((r) => (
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
        {row.deadline && <span>· cierra {row.deadline}</span>}
      </div>
    </button>
  );
}

function RowModal({ row, statuses, onClose }: { row: TrackerRow; statuses: string[]; onClose: () => void }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState(row.status);
  const [note, setNote] = useState("");
  const [runId, setRunId] = useState<number | null>(null);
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
    mutationFn: () => startWorkflow("interview", `${row.company} ${row.role}`),
    onSuccess: (r) => setRunId(r.id),
  });

  return (
    <Modal title={`${row.role} · ${row.company}`} onClose={onClose} wide xl={!!(row.cv_file || row.cover_letter_file)}>
      <div className="space-y-4 text-sm">
        <p className="muted">{row.sector} · {row.channel} · {row.date}{row.fit_rating ? ` · fit ${row.fit_rating}` : ""}</p>
        {row.notes && <p className="whitespace-pre-wrap rounded-xl bg-slate-100 p-3 dark:bg-slate-800">{row.notes}</p>}
        <div className="flex flex-wrap gap-2">
          {row.source && <a className="btn-ghost" href={row.source} target="_blank" rel="noreferrer">Oferta ↗</a>}
          {row.status === "drafted" && row.source?.startsWith("http") && (
            <button
              className="btn-primary"
              disabled={assisted.isPending}
              onClick={() => assisted.mutate({ tracker_row: row.id }, { onSuccess: (sess) => navigate(`/aplicar?sesion=${sess.id}`) })}
            >
              Aplicar asistido
            </button>
          )}
          <button className="btn-ghost" disabled={interview.isPending || runId != null} onClick={() => interview.mutate()}>
            Preparar entrevista (/interview)
          </button>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="label">Estado</label>
            <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
              {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="label">Nota (se añade con fecha; sin comas ni comillas)</label>
            <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="p. ej. entrevista técnica agendada" />
          </div>
        </div>
        <ErrorBox error={save.error || interview.error || assisted.error} />
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Cerrar</button>
          <button className="btn-primary" disabled={save.isPending || (status === row.status && !note)} onClick={() => save.mutate()}>Guardar</button>
        </div>
        {runId && <RunLog runId={runId} />}
        {(row.cv_file || row.cover_letter_file) && (
          <div className="border-t border-slate-200/80 pt-4 dark:border-slate-800">
            <DocumentsPanel rowId={row.id} />
          </div>
        )}
      </div>
    </Modal>
  );
}

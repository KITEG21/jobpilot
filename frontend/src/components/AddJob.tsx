import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Run } from "../lib/api";
import { RunLog } from "./RunLog";
import { ErrorBox, Modal } from "./ui";

export type NextStep = "open" | "analyze" | "apply" | "assisted";

const NEXT: [NextStep, string, string][] = [
  ["open", "Abrir la oferta", "Ver el ranking y elegir qué hacer"],
  ["analyze", "Analizar encaje y adaptar CV", "Requisitos, carencias y un CV adaptado"],
  ["apply", "Preparar aplicación (/apply)", "CV y carta a medida con el agente"],
  ["assisted", "Aplicar asistido", "Abre el formulario y lo rellena"],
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
    <Modal title="Añadir una oferta por enlace" onClose={onClose}>
      <form className="space-y-4 text-sm" onSubmit={(e) => { e.preventDefault(); if (valid) add.mutate(); }}>
        <div>
          <label className="label">Enlace de la oferta</label>
          <input className="input" autoFocus placeholder="https://…" value={url} disabled={runId != null} onChange={(e) => setUrl(e.target.value)} />
          <p className="muted mt-1 text-xs">
            LinkedIn, InfoJobs, Greenhouse, Lever, la web de la empresa… Saca título, empresa, ubicación y fechas de la página; si no
            puede, usa la IA o lo que escribas abajo.
          </p>
        </div>

        <button type="button" className="text-xs text-indigo-700 hover:underline dark:text-indigo-300" onClick={() => setMore(!more)}>
          {more ? "Ocultar datos opcionales" : "Añadir título, empresa o el texto de la oferta (opcional)"}
        </button>
        {more && (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label">Puesto</label>
              <input className="input" value={title} disabled={runId != null} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div>
              <label className="label">Empresa</label>
              <input className="input" value={company} disabled={runId != null} onChange={(e) => setCompany(e.target.value)} />
            </div>
            <div className="sm:col-span-2">
              <label className="label">Texto de la oferta (si la página pide iniciar sesión, como en LinkedIn)</label>
              <textarea className="input min-h-28" value={text} disabled={runId != null} onChange={(e) => setText(e.target.value)} />
            </div>
          </div>
        )}

        <label className="flex items-center gap-2">
          <input type="checkbox" checked={rank} disabled={runId != null} onChange={(e) => setRank(e.target.checked)} />
          Rankear con IA al añadirla (encaje, fortalezas y carencias)
        </label>

        <div>
          <div className="label">Después de añadirla</div>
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
        {failed && <p className="text-amber-700 dark:text-amber-400">No se pudo añadir: revisa el registro de arriba. Puedes escribir el puesto y la empresa o pegar el texto y reintentarlo.</p>}
        {runId && <RunLog runId={runId} compact onEnd={finished} />}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cerrar</button>
          <button className="btn-primary" disabled={!valid || add.isPending || runId != null}>{runId ? "Añadiendo…" : "Añadir"}</button>
        </div>
      </form>
    </Modal>
  );
}

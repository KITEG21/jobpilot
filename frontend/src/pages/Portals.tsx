import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { RunLog } from "../components/RunLog";
import { SourcesSection } from "../components/SourcesSection";
import { ErrorBox, Modal, PageHeader } from "../components/ui";
import { api, startWorkflow, type Portal } from "../lib/api";

interface TestResult {
  args: string[];
  results: { title: string; company: string; url: string; location?: string; posted_date?: string }[];
}

export default function PortalsPage() {
  const qc = useQueryClient();
  const portals = useQuery({ queryKey: ["portals"], queryFn: () => api.get<Portal[]>("/portals") });
  const [testing, setTesting] = useState<Portal | null>(null);
  const [adding, setAdding] = useState(false);
  const toggle = useMutation({
    mutationFn: (p: Portal) => api.put(`/portals/${p.id}/enabled`, { enabled: !p.enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portals"] }),
  });

  return (
    <div>
      <PageHeader
        title="Portales"
        subtitle="Portales CLI (skills en .agents/skills/; activarlos edita su «enabled:», igual que en el framework) y fuentes sin código."
        actions={<button className="btn-primary" onClick={() => setAdding(true)}>Añadir portal con un agente</button>}
      />
      <ErrorBox error={portals.error || toggle.error} />
      <div className="grid gap-4 lg:grid-cols-2">
        {portals.data?.map((p) => (
          <div key={p.id} className={`card space-y-2 ${p.enabled ? "" : "opacity-70"}`}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold">{p.id}</h2>
                <p className="muted">v{p.version ?? "?"} · {p.has_cli ? "CLI" : "sin CLI"}{p.required_flags.length ? ` · requiere ${p.required_flags.join(", ")}` : ""}</p>
              </div>
              <label className="flex shrink-0 items-center gap-2 text-sm">
                <input type="checkbox" checked={p.enabled} disabled={toggle.isPending} onChange={() => toggle.mutate(p)} />
                {p.enabled ? "Activo" : "Inactivo"}
              </label>
            </div>
            <p className="line-clamp-3 text-sm text-slate-600 dark:text-slate-400">{p.description}</p>
            <div className="flex flex-wrap gap-1">
              {p.flags.filter((f) => f !== "--format" && f !== "--help").slice(0, 14).map((f) => (
                <code key={f} className="badge bg-slate-100 font-mono dark:bg-slate-800">{f}</code>
              ))}
            </div>
            {p.has_cli && <button className="btn-ghost" onClick={() => setTesting(p)}>Probar búsqueda</button>}
          </div>
        ))}
      </div>
      <SourcesSection />
      {testing && <TestModal portal={testing} onClose={() => setTesting(null)} />}
      {adding && <AddPortalModal onClose={() => setAdding(false)} />}
    </div>
  );
}

function TestModal({ portal, onClose }: { portal: Portal; onClose: () => void }) {
  const [query, setQuery] = useState(".NET");
  const [location, setLocation] = useState(portal.required_flags.includes("--location") ? "Brazil" : "");
  const test = useMutation({
    mutationFn: () => api.post<TestResult>(`/portals/${portal.id}/test`, { query, location: location || null, limit: 5 }),
  });
  return (
    <Modal title={`Probar ${portal.id}`} onClose={onClose} wide>
      <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); test.mutate(); }}>
        <div className="min-w-40 flex-1">
          <label className="label">Query</label>
          <input className="input" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        {portal.flags.includes("--location") && (
          <div className="min-w-40 flex-1">
            <label className="label">Ubicación</label>
            <input className="input" value={location} onChange={(e) => setLocation(e.target.value)} />
          </div>
        )}
        <button className="btn-primary" disabled={test.isPending}>{test.isPending ? "Buscando…" : "Buscar"}</button>
      </form>
      <ErrorBox error={test.error} />
      {test.data && (
        <div className="space-y-2 text-sm">
          <code className="block rounded bg-slate-100 p-2 text-xs dark:bg-slate-800">{test.data.args.join(" ")}</code>
          {test.data.results.map((r, i) => (
            <div key={i} className="border-b border-slate-100 py-1 dark:border-slate-800">
              <a href={r.url} target="_blank" rel="noreferrer" className="font-medium hover:underline">{r.title}</a>
              <div className="muted">{r.company} · {r.location} · {r.posted_date}</div>
            </div>
          ))}
          {!test.data.results.length && <p className="muted">Sin resultados.</p>}
        </div>
      )}
    </Modal>
  );
}

function AddPortalModal({ onClose }: { onClose: () => void }) {
  const [site, setSite] = useState("");
  const [runId, setRunId] = useState<number | null>(null);
  const start = useMutation({ mutationFn: () => startWorkflow("add-portal", site), onSuccess: (r) => setRunId(r.id) });
  return (
    <Modal title="Añadir portal" onClose={onClose} wide>
      <p className="muted mb-3">
        Ejecuta /add-portal con tu agente CLI: investiga el sitio, genera una skill nueva en .agents/skills/ siguiendo el contrato de portales y la prueba.
        Revisa el código generado antes de usarlo, como indica el framework.
      </p>
      <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
        <input className="input" required value={site} placeholder="https://himalayas.app" onChange={(e) => setSite(e.target.value)} />
        <button className="btn-primary" disabled={start.isPending || runId != null}>Crear</button>
      </form>
      <ErrorBox error={start.error} />
      {runId && <RunLog runId={runId} />}
    </Modal>
  );
}

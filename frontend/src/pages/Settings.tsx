import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox, PageHeader } from "../components/ui";
import { api, type ProviderInfo } from "../lib/api";

interface Task {
  task: string;
  label: string;
  providers: string[];
  default: string[];
}

export default function SettingsPage() {
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api.get<{ providers: ProviderInfo[]; tasks: Task[] }>("/settings/ai") });
  const [pings, setPings] = useState<Record<string, string>>({});
  const ping = useMutation({
    mutationFn: (id: string) => api.post<{ answer: string; model: string }>(`/settings/ai/ping/${id}`),
    onMutate: (id) => setPings((p) => ({ ...p, [id]: "probando…" })),
    onSuccess: (r, id) => setPings((p) => ({ ...p, [id]: `✓ ${r.answer} (${r.model})` })),
    onError: (e, id) => setPings((p) => ({ ...p, [id]: `✗ ${(e as Error).message}` })),
  });

  const ws = useQuery({ queryKey: ["workspace"], queryFn: () => api.get<{ path: string; ok: boolean; error: string | null }>("/settings/workspace") });
  const providers = ai.data?.providers ?? [];
  return (
    <div className="space-y-6">
      <PageHeader title="Ajustes de IA" subtitle="Las claves de API se configuran en backend/.env. Los agentes CLI se detectan en el PATH." />
      <ErrorBox error={ai.error} />
      <div className="card overflow-x-auto !p-0">
        <table className="w-full text-sm">
          <thead className="border-b border-slate-200 text-left text-xs text-slate-500 dark:border-slate-800">
            <tr><th className="px-4 py-3">Proveedor</th><th className="px-4 py-3">Tipo</th><th className="px-4 py-3">Modelo / ruta</th><th className="px-4 py-3">Estado</th><th className="px-4 py-3" /></tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {providers.map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-3 font-medium">{p.label}</td>
                <td className="px-4 py-3">{p.kind === "api" ? "API" : "CLI"}</td>
                <td className="max-w-xs truncate px-4 py-3 font-mono text-xs" title={p.detail || p.model || ""}>{p.model ?? p.detail}</td>
                <td className="px-4 py-3">
                  {p.configured
                    ? <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">listo</span>
                    : <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{p.kind === "api" ? "sin clave" : "no instalado"}</span>}
                </td>
                <td className="px-4 py-3 text-right">
                  {p.configured && <button className="btn-ghost !py-0.5" onClick={() => ping.mutate(p.id)}>Probar</button>}
                  {pings[p.id] && <div className="mt-1 max-w-xs text-xs">{pings[p.id]}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <BrowserCard />

      <div className="card flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <h2 className="font-semibold">Tus datos</h2>
          <p className="muted mt-1">
            Tracker, ofertas, CVs, cartas y perfil viven en <code className="font-mono text-xs break-all">{ws.data?.path ?? "workspace/"}</code>.
            La copia incluye también tus perfiles de búsqueda, fuentes y auditorías; se restaura con <code className="font-mono text-xs">python -m app.cli import</code>.
          </p>
        </div>
        <a className="btn-primary" href="/api/settings/workspace/export" download>Exportar copia (.zip)</a>
      </div>

      <div>
        <h2 className="mb-1 text-lg font-semibold">IA por tarea</h2>
        <p className="muted mb-3">Orden de preferencia: si uno falla o no está configurado, se usa el siguiente.</p>
        <div className="grid gap-4 lg:grid-cols-2">
          {ai.data?.tasks.map((t) => <TaskRoute key={t.task} task={t} providers={providers} />)}
        </div>
      </div>
    </div>
  );
}

interface BrowserStatus {
  open: boolean;
  automated_open: boolean;
  profile_dir: string;
}

function BrowserCard() {
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["browser-setup"],
    queryFn: () => api.get<BrowserStatus>("/applications/browser"),
    refetchInterval: (q) => (q.state.data?.open ? 3000 : false),
  });
  const open = useMutation({
    mutationFn: () => api.post<BrowserStatus>("/applications/browser/open"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["browser-setup"] }),
  });
  const isOpen = status.data?.open;

  return (
    <div className="card space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-2xl">
          <h2 className="flex items-center gap-2 font-semibold">
            Navegador de JobPilot
            {isOpen && <span className="badge bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300"><span className="size-1.5 animate-pulse rounded-full bg-current" />ventana abierta</span>}
          </h2>
          <p className="muted mt-1">
            «Aplicar» usa un perfil de Chrome propio, separado del tuyo. Ábrelo una vez como un Chrome normal para iniciar
            sesión con tu cuenta de Google y tener tus contraseñas guardadas y «Iniciar sesión con Google» en los portales.
          </p>
        </div>
        <button
          className="btn-primary"
          disabled={open.isPending || isOpen}
          onClick={() =>
            (!status.data?.automated_open || confirm("Se cerrará la ventana de aplicaciones abierta (podrás «Releer formulario» después). ¿Continuar?")) &&
            open.mutate()
          }
        >
          {isOpen ? "Ventana abierta" : "Abrir para iniciar sesión"}
        </button>
      </div>
      {isOpen && (
        <ol className="list-decimal space-y-1 rounded-xl bg-slate-100 py-3 pr-3 pl-8 text-sm dark:bg-slate-800/60">
          <li>En la ventana que se abrió, inicia sesión con tu cuenta de Google.</li>
          <li>Pulsa el icono de perfil (arriba a la derecha) → <b>Activar sincronización</b>, para traer tus contraseñas guardadas.</li>
          <li>Si quieres, entra también en LinkedIn, Gupy u otros portales.</li>
          <li><b>Cierra la ventana</b> al terminar: «Aplicar» no puede usar el perfil mientras esté abierta.</li>
        </ol>
      )}
      <p className="text-xs text-slate-500 dark:text-slate-400">
        Ese perfil guardará tu sesión de Google y las contraseñas sincronizadas. JobPilot nunca lee ni escribe contraseñas:
        cuando un portal pida iniciar sesión, la elección del autocompletado de Chrome es tuya.
      </p>
      <ErrorBox error={open.error || status.error} />
    </div>
  );
}

function TaskRoute({ task, providers }: { task: Task; providers: ProviderInfo[] }) {
  const qc = useQueryClient();
  const [route, setRoute] = useState<string[]>(task.providers);
  const save = useMutation({
    mutationFn: (r: string[]) => api.put(`/settings/ai/routes/${task.task}`, { providers: r }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ai"] }),
  });
  const eligible = providers.filter((p) => task.task !== "agent_workflows" || p.kind === "cli");
  const byId = Object.fromEntries(providers.map((p) => [p.id, p]));
  const move = (i: number, d: number) => {
    const next = [...route];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    setRoute(next);
  };
  const dirty = route.join() !== task.providers.join();

  return (
    <div className="card">
      <h3 className="mb-2 font-semibold">{task.label}</h3>
      <ol className="space-y-1">
        {route.map((id, i) => (
          <li key={id} className="flex items-center gap-2 text-sm">
            <span className="w-5 text-right text-slate-400">{i + 1}.</span>
            <span className={`flex-1 ${byId[id]?.configured ? "" : "text-slate-400 line-through"}`}>{byId[id]?.label ?? id}</span>
            <button className="btn-ghost !px-1.5 !py-0" disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
            <button className="btn-ghost !px-1.5 !py-0" disabled={i === route.length - 1} onClick={() => move(i, 1)}>↓</button>
            <button className="btn-ghost !px-1.5 !py-0" onClick={() => setRoute(route.filter((x) => x !== id))}>✕</button>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <select className="input !w-auto" value="" onChange={(e) => e.target.value && setRoute([...route, e.target.value])}>
          <option value="">Añadir…</option>
          {eligible.filter((p) => !route.includes(p.id)).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </select>
        <button className="btn-ghost" onClick={() => setRoute(task.default)}>Por defecto</button>
        <button className="btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(route)}>Guardar</button>
      </div>
      <ErrorBox error={save.error} />
    </div>
  );
}

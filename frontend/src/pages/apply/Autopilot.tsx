import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { RunLog } from "../../components/RunLog";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";

type Mode = "playwright" | "agent" | "chrome";
interface SiteRule { match: string; mode: Mode; why: string }
export interface AutomationSettings {
  rules: SiteRule[];
  escalate: boolean;
  agent_model: string;
  max_budget_usd: number;
  auto_submit: boolean;
  accept_required_consent: boolean;
  autopilot: boolean;
  schedule_hours: number;
  min_score: number;
  per_run: number;
  daily_limit: number;
  prepare_with_apply: boolean;
  pause_seconds: number;
}
interface Status {
  settings: AutomationSettings;
  defaults: SiteRule[];
  claude: boolean;
  npx: boolean;
  submitted_today: number;
  queue: { key: string; title: string; company: string; score: number; url: string; mode: Mode }[];
  queue_total: number;
  next_run: string | null;
  last_run: { id: number; status: string; started_at: string; summary: Record<string, number> | null } | null;
}

export const MODE_LABEL: Record<Mode, string> = { playwright: "Código", agent: "Agente (Chrome de JobPilot)", chrome: "Claude in Chrome" };
export const MODE_STYLE: Record<Mode, string> = {
  playwright: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  agent: "bg-violet-100 text-violet-800 dark:bg-violet-900/50 dark:text-violet-300",
  chrome: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
};

export function AutopilotPanel() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["automation"], queryFn: () => api.get<Status>("/automation") });
  const [cfg, setCfg] = useState<AutomationSettings | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (status.data && !cfg) setCfg(status.data.settings);
  }, [status.data, cfg]);
  const save = useMutation({
    mutationFn: (value: AutomationSettings) => api.put<AutomationSettings>("/automation", value),
    onSuccess: (v) => { setCfg(v); qc.invalidateQueries({ queryKey: ["automation"] }); },
  });
  const run = useMutation({ mutationFn: () => api.post<{ run_id: number }>("/automation/autopilot/run"), onSuccess: (r) => setRunId(r.run_id) });
  const st = status.data;
  if (!st || !cfg) return <ErrorBox error={status.error} />;
  const dirty = JSON.stringify(cfg) !== JSON.stringify(st.settings);
  const set = <K extends keyof AutomationSettings>(k: K, v: AutomationSettings[K]) => setCfg({ ...cfg, [k]: v });

  return (
    <div className="card mb-6 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl">
          <h2 className="font-semibold">Piloto automático</h2>
          <p className="muted mt-1">
            Aplica solo a tus mejores ofertas. Para cada sitio usa el motor más barato que funciona: el código de JobPilot (sin tokens de
            agente) y, solo donde se atasca o el sitio lo exige, Claude Code en el navegador con un resumen ya preparado.
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
            <Chip ok={st.claude}>Claude Code {st.claude ? "instalado" : "no encontrado"}</Chip>
            <Chip ok={st.npx}>npx {st.npx ? "disponible" : "no encontrado (Playwright MCP)"}</Chip>
            <Chip ok>Enviadas hoy: {st.submitted_today}/{st.settings.daily_limit}</Chip>
            <Chip ok>{st.queue_total} ofertas en cola (≥ {st.settings.min_score})</Chip>
            {st.next_run && <Chip ok>Próxima: {new Date(st.next_run).toLocaleString()}</Chip>}
          </div>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" onClick={() => setOpen(!open)}>{open ? "Ocultar ajustes" : "Ajustes"}</button>
          <button className="btn-primary" disabled={!!runId || run.isPending || !st.queue_total || dirty} onClick={() => run.mutate()}
            title={dirty ? "Guarda primero los ajustes" : undefined}>
            Ejecutar ahora
          </button>
        </div>
      </div>
      <ErrorBox error={run.error || save.error} />
      {runId && <RunLog runId={runId} compact onEnd={() => { setRunId(null); qc.invalidateQueries({ queryKey: ["automation"] }); qc.invalidateQueries({ queryKey: ["apply-sessions"] }); }} />}

      {open && (
        <div className="space-y-5 border-t border-slate-200/80 pt-4 dark:border-slate-800">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            <Toggle checked={cfg.autopilot} onChange={(v) => set("autopilot", v)} label="Activar piloto automático programado" />
            <Num label="Cada (horas, 0 = solo manual)" value={cfg.schedule_hours} onChange={(v) => set("schedule_hours", v)} />
            <Num label="Puntuación mínima de la oferta" value={cfg.min_score} onChange={(v) => set("min_score", v)} />
            <Num label="Ofertas por ejecución" value={cfg.per_run} onChange={(v) => set("per_run", v)} />
            <Num label="Máximo de envíos al día" value={cfg.daily_limit} onChange={(v) => set("daily_limit", v)} />
            <Num label="Pausa entre candidaturas (s)" value={cfg.pause_seconds} onChange={(v) => set("pause_seconds", v)} />
            <Toggle checked={cfg.escalate} onChange={(v) => set("escalate", v)} label="Pasar al agente cuando el código se atasque" />
            <label className="text-sm">
              <span className="label">Modelo del agente</span>
              <select className="input" value={cfg.agent_model} onChange={(e) => set("agent_model", e.target.value)}>
                <option value="haiku">Haiku (más barato)</option>
                <option value="sonnet">Sonnet (recomendado)</option>
                <option value="opus">Opus (más capaz, más caro)</option>
                <option value="">El de tu Claude Code</option>
              </select>
            </label>
            <Num label="Presupuesto máximo por candidatura (USD)" value={cfg.max_budget_usd} step={0.1} onChange={(v) => set("max_budget_usd", v)} />
            <Toggle checked={cfg.prepare_with_apply} onChange={(v) => set("prepare_with_apply", v)}
              label="Sin borrador: preparar CV y carta con /apply (si no, usa el CV maestro)" />
          </div>
          <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-sm dark:border-amber-900/60 dark:bg-amber-950/30">
            <Toggle checked={cfg.auto_submit} onChange={(v) => set("auto_submit", v)}
              label="Enviar sin revisión cuando todos los campos obligatorios estén resueltos" />
            <Toggle checked={cfg.accept_required_consent} onChange={(v) => set("accept_required_consent", v)}
              label="Aceptar las casillas de privacidad/términos marcadas como obligatorias" />
            <p className="muted text-xs">
              Desactivado, todo queda relleno y se detiene antes de enviar. Nunca resuelve CAPTCHA ni responde preguntas demográficas
              (salvo «prefiero no decirlo»). Automatizar LinkedIn va contra sus condiciones y puede restringir tu cuenta: mantén
              límites bajos.
            </p>
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">Motor por sitio</h3>
              <div className="flex gap-2">
                <button className="btn-ghost !h-8 text-xs" onClick={() => set("rules", [...cfg.rules, { match: "", mode: "agent", why: "" }])}>Añadir</button>
                <button className="btn-ghost !h-8 text-xs" onClick={() => set("rules", st.defaults)}>Restaurar</button>
              </div>
            </div>
            <p className="muted mb-2 text-xs">Los sitios que no aparecen usan el código de JobPilot y pasan al agente solo si se atasca.</p>
            <div className="space-y-2">
              {cfg.rules.map((r, i) => (
                <div key={i} className="grid gap-2 sm:grid-cols-[12rem_14rem_minmax(0,1fr)_auto]">
                  <input className="input" placeholder="linkedin.com" value={r.match} onChange={(e) => set("rules", cfg.rules.map((x, j) => (j === i ? { ...x, match: e.target.value } : x)))} />
                  <select className="input" value={r.mode} onChange={(e) => set("rules", cfg.rules.map((x, j) => (j === i ? { ...x, mode: e.target.value as Mode } : x)))}>
                    {(Object.keys(MODE_LABEL) as Mode[]).map((m) => <option key={m} value={m}>{MODE_LABEL[m]}</option>)}
                  </select>
                  <input className="input" placeholder="Motivo" value={r.why} onChange={(e) => set("rules", cfg.rules.map((x, j) => (j === i ? { ...x, why: e.target.value } : x)))} />
                  <button className="btn-danger" onClick={() => set("rules", cfg.rules.filter((_, j) => j !== i))}>Quitar</button>
                </div>
              ))}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button className="btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(cfg)}>Guardar ajustes</button>
            {dirty && <button className="btn-ghost" onClick={() => setCfg(st.settings)}>Descartar</button>}
          </div>
        </div>
      )}

      {!!st.queue.length && (
        <details>
          <summary className="cursor-pointer text-sm font-medium">Cola: las próximas {st.queue.length} ofertas</summary>
          <ul className="mt-2 space-y-1 text-sm">
            {st.queue.map((j) => (
              <li key={j.key} className="flex flex-wrap items-center gap-2">
                <b className="tabular-nums">{j.score}</b>
                <a className="hover:underline" href={j.url} target="_blank" rel="noreferrer">{j.title} · {j.company}</a>
                <span className={`badge ${MODE_STYLE[j.mode]}`}>{MODE_LABEL[j.mode]}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function Chip({ ok, children }: { ok: boolean; children: ReactNode }) {
  return <span className={`badge ${ok ? "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" : "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300"}`}>{children}</span>;
}

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-2 text-sm">
      <input type="checkbox" className="mt-0.5" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

function Num({ label, value, onChange, step = 1 }: { label: string; value: number; onChange: (v: number) => void; step?: number }) {
  return (
    <label className="text-sm">
      <span className="label">{label}</span>
      <input className="input" type="number" min={0} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { RunLog } from "../../components/RunLog";
import { Empty, ErrorBox } from "../../components/ui";
import { api, fileUrl } from "../../lib/api";
import { CaseStudies } from "./CaseStudies";
import { CvReviewPanel } from "./CvReview";
import { CvStudio } from "./CvStudio";
import { TextBlock } from "./kit";
import { LinkedInScorecard } from "./LinkedInScore";
import { when, type LinkedInChange, type LinkedInPlan, type PortfolioPlan, type ProfileResponse } from "./types";

function useCandidate() {
  return useQuery({ queryKey: ["candidate"], queryFn: () => api.get<ProfileResponse>("/candidate") });
}

function usePlan<T>(channel: "linkedin" | "portfolio") {
  const qc = useQueryClient();
  const plan = useQuery({
    queryKey: ["plan", channel],
    queryFn: () => api.get<T>(`/candidate/plans/${channel}`).catch(() => null),
  });
  const make = useMutation({
    mutationFn: () => api.post<T>(`/candidate/plans/${channel}`),
    onSuccess: (data) => {
      qc.setQueryData(["plan", channel], data);
      // The LinkedIn scorecard projects the plan's changes
      qc.invalidateQueries({ queryKey: ["optimizer"] });
    },
  });
  return { plan: plan.data ?? null, make };
}

/** Done marks, kept in this browser only; a new plan (different fingerprint) starts clean. */
function useDone(key: string) {
  const read = (): string[] => {
    try {
      return JSON.parse(localStorage.getItem(key) ?? "[]");
    } catch {
      return [];
    }
  };
  const [done, setDone] = useState<string[]>(read);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => setDone(read()), [key]);
  const toggle = (id: string) => {
    const next = done.includes(id) ? done.filter((x) => x !== id) : [...done, id];
    setDone(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* storage unavailable */
    }
  };
  return { done, toggle };
}

function fingerprint(plan: unknown): string {
  const text = JSON.stringify(plan ?? "");
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0;
  return String(h);
}

function pageUrl(site: string, page: string): string | null {
  try {
    return new URL(page.startsWith("http") ? page : page || "/", site.startsWith("http") ? site : `https://${site}`).href;
  } catch {
    return null;
  }
}

function NeedsProfile() {
  return <Empty>Primero genera o rellena tu perfil en la pestaña «Perfil»: esta sección se alinea con él.</Empty>;
}

// --- CV ---

export function CvTab() {
  const data = useCandidate();
  const qc = useQueryClient();
  const [runId, setRunId] = useState<number | null>(null);
  const apply = useMutation({ mutationFn: () => api.post<{ run_id: number }>("/candidate/apply"), onSuccess: (r) => setRunId(r.run_id) });
  // cv_pdf_at has minute precision: a local stamp reloads the preview after every render
  const [stamp, setStamp] = useState(0);
  const st = data.data?.status;
  if (!st) return <ErrorBox error={data.error} />;
  if (!st.exists) return <NeedsProfile />;
  const rendered = () => {
    setStamp(Date.now());
    qc.invalidateQueries({ queryKey: ["candidate"] });
  };

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">CV maestro</h2>
          <p className="muted">
            Generado desde tu perfil (cv/main_example.tex). Es la base de la que /apply y /redraft parten para cada oferta.
            {st.cv_pdf_at && ` Compilado el ${when(st.cv_pdf_at)}`}
            {st.cv_pages != null && ` · ${st.cv_pages} ${st.cv_pages === 1 ? "página" : "páginas"}`}
            {st.cv_pdf_at && "."}
          </p>
          {st.dirty && <p className="mt-1 text-sm text-amber-700 dark:text-amber-400">Tu perfil tiene cambios que aún no están en este PDF.</p>}
          {!!st.cv_layout?.length && (
            <details className="mt-1 text-sm text-amber-700 dark:text-amber-400">
              <summary className="cursor-pointer">{st.cv_layout.length} avisos de maquetación</summary>
              <ul className="list-disc pl-5">{st.cv_layout.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </details>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {st.cv_pdf && <a className="btn-ghost" href={fileUrl(st.cv_pdf)} download="CV.pdf">Descargar PDF</a>}
          <button className="btn-primary" disabled={!!runId || apply.isPending} onClick={() => apply.mutate()}>
            {st.cv_pdf ? "Regenerar desde el perfil" : "Generar PDF"}
          </button>
        </div>
      </div>
      <ErrorBox error={apply.error} />
      {runId && (
        <div className="card">
          <RunLog runId={runId} compact onEnd={() => { setRunId(null); rendered(); }} />
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <CvStudio onRendered={rendered} />
        {st.cv_pdf ? (
          <iframe
            key={`${st.cv_pdf_at}-${stamp}`}
            title="CV maestro"
            src={`${fileUrl(st.cv_pdf)}&t=${encodeURIComponent(`${st.cv_pdf_at}-${stamp}`)}#view=FitH`}
            className="h-[80vh] w-full rounded-2xl border border-slate-200 bg-slate-100 dark:border-slate-800 dark:bg-slate-800"
          />
        ) : (
          <Empty>Aún no hay PDF: pulsa «Generar PDF» o pídeselo al chat.</Empty>
        )}
      </div>
      <CvReviewPanel />
    </div>
  );
}

// --- LinkedIn ---

const AREA_LABEL: Record<string, string> = {
  headline: "Titular", about: "Acerca de", experience: "Experiencia", education: "Formación", skills: "Aptitudes",
  projects: "Proyectos", certifications: "Licencias y certificaciones", languages: "Idiomas", featured: "Destacado", other: "Otro",
};
const ACTION_LABEL: Record<string, string> = { replace: "Cambiar", add: "Añadir", remove: "Quitar" };
const APPLIED_LABEL: Record<string, string> = { applied: "aplicado por Claude", skipped: "ya estaba", failed: "falló" };
const DETAILS: Record<string, string> = {
  experience: "experience", education: "education", skills: "skills", projects: "projects",
  certifications: "certifications", languages: "languages", featured: "featured",
};

function linkedinUrl(profileUrl: string, area: string): string {
  const slug = profileUrl.match(/linkedin\.com\/in\/([^/?#]+)/i)?.[1];
  const base = slug ? `https://www.linkedin.com/in/${slug}/` : "https://www.linkedin.com/in/me/";
  return DETAILS[area] ? `${base}details/${DETAILS[area]}/` : base;
}

function claudePrompt(profileUrl: string, changes: LinkedInChange[]): string {
  const list = changes.map((c, i) => {
    const where = `${AREA_LABEL[c.area] ?? c.area}${c.target ? ` (${c.target})` : ""}`;
    const what = c.action === "remove" ? "Quitar este contenido" : c.action === "add" ? "Añadir" : "Reemplazar por";
    return `${i + 1}. [${where}] ${what}:\n${c.action === "remove" ? c.current : c.proposed}`;
  }).join("\n\n");
  return `Ayúdame a actualizar mi perfil de LinkedIn (${profileUrl || "mi perfil"}) con los cambios de abajo.

Reglas:
- Trabaja solo en mi perfil de LinkedIn, en esta pestaña.
- Para cada cambio, muéstrame el texto actual y el propuesto y espera a que te diga «sí» antes de guardarlo.
- No cambies nada que no esté en la lista. No publiques posts, no envíes mensajes ni invitaciones, no cambies ajustes de la cuenta.
- Si una pantalla no coincide con lo esperado, detente y pregúntame.

Cambios:

${list}`;
}

interface LinkedInApplied { applied: Record<string, { status: "applied" | "skipped" | "failed"; note: string; at: string }>; runs: { at: string; status: string; summary: string; cost: number | null; pending: string[] }[] }

export function LinkedInTab() {
  const data = useCandidate();
  const qc = useQueryClient();
  const { plan, make } = usePlan<LinkedInPlan>("linkedin");
  const { done: localDone, toggle } = useDone(`jobpilot-linkedin-done:${fingerprint(plan)}`);
  const applied = useQuery({ queryKey: ["linkedin-applied", fingerprint(plan)], queryFn: () => api.get<LinkedInApplied>("/automation/linkedin"), enabled: !!plan });
  const [autoRun, setAutoRun] = useState<number | null>(null);
  const auto = useMutation({
    mutationFn: (backend: "chrome" | "agent") => api.post<{ run_id: number }>("/automation/linkedin", { backend }),
    onSuccess: (r) => setAutoRun(r.run_id),
  });
  const agentDone = Object.entries(applied.data?.applied ?? {}).filter(([, v]) => v.status !== "failed").map(([k]) => k);
  const done = [...new Set([...localDone, ...agentDone])];
  const [copied, setCopied] = useState(false);
  const profile = data.data?.profile;
  if (!data.data) return <ErrorBox error={data.error} />;
  if (!profile) return <NeedsProfile />;
  const profileUrl = profile.identity.linkedin;
  const pending = plan?.changes.filter((_, i) => !done.includes(`${i}`)) ?? [];

  return (
    <div className="space-y-4">
      <LinkedInScorecard />
      <div className="card space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-2xl">
            <h2 className="font-semibold">Alinear LinkedIn con tu perfil</h2>
            <p className="muted mt-1">
              Compara tu LinkedIn (el PDF exportado de «Auditoría») con tu perfil y propone cada cambio listo para pegar, resolviendo los
              arreglos del diagnóstico: titular con ancla, especialidad y prueba; «Acerca de» en cinco movimientos; experiencia como resultados.
              Aplícalos tú o con Claude in Chrome, que te pide confirmación antes de guardar cada uno.
            </p>
          </div>
          <button className="btn-primary" disabled={make.isPending} onClick={() => make.mutate()}>
            {make.isPending ? "Analizando…" : plan ? "Volver a analizar" : "Proponer cambios"}
          </button>
        </div>
        <ErrorBox error={make.error} />
        <p className="text-xs text-slate-500 dark:text-slate-400">
          JobPilot no edita LinkedIn por su cuenta: sus condiciones prohíben automatizar el perfil y podrían restringir tu cuenta.
          Exporta de nuevo el PDF tras los cambios para que el próximo análisis parta del estado real.
        </p>
      </div>

      {plan && (
        <>
          {plan.notes && <p className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60">{plan.notes}</p>}
          {!!pending.length && (
            <div className="card space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="max-w-2xl">
                  <h3 className="font-semibold">Aplicarlo automáticamente con Claude</h3>
                  <p className="muted mt-1">
                    Claude escribe los {pending.length} cambios pendientes en tu perfil, uno a uno, sin preguntar, y anota el resultado de
                    cada uno. «En mi Chrome» usa Claude in Chrome con tu sesión de siempre (recomendado para LinkedIn); «Chrome de JobPilot»
                    usa la ventana de JobPilot, donde debes haber iniciado sesión en LinkedIn.
                  </p>
                </div>
                <div className="flex gap-2">
                  <button className="btn-primary" disabled={auto.isPending || autoRun != null} onClick={() => auto.mutate("chrome")}>En mi Chrome</button>
                  <button className="btn-ghost" disabled={auto.isPending || autoRun != null} onClick={() => auto.mutate("agent")}>Chrome de JobPilot</button>
                </div>
              </div>
              <ErrorBox error={auto.error} />
              {autoRun && <RunLog runId={autoRun} compact onEnd={() => { setAutoRun(null); qc.invalidateQueries({ queryKey: ["linkedin-applied"] }); }} />}
              {applied.data?.runs.slice(-1).map((r) => (
                <p key={r.at} className="muted text-xs">Última pasada: {r.status} · {r.summary}{r.cost ? ` · $${r.cost.toFixed(3)}` : ""}</p>
              ))}
            </div>
          )}
          {!!pending.length && (
            <div className="card flex flex-wrap items-center justify-between gap-3">
              <div className="max-w-2xl">
                <h3 className="font-semibold">O revisando cada cambio tú, con Claude in Chrome</h3>
                <p className="muted mt-1">
                  Abre tu perfil de LinkedIn en Chrome, abre la extensión Claude y pega este encargo con los {pending.length} cambios pendientes.
                </p>
              </div>
              <div className="flex gap-2">
                <a className="btn-ghost" href={linkedinUrl(profileUrl, "headline")} target="_blank" rel="noreferrer">Abrir LinkedIn ↗</a>
                <button
                  className="btn-primary"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(claudePrompt(profileUrl, pending));
                      setCopied(true);
                      setTimeout(() => setCopied(false), 1800);
                    } catch {
                      /* clipboard blocked */
                    }
                  }}
                >
                  {copied ? "✓ Copiado" : "Copiar encargo"}
                </button>
              </div>
            </div>
          )}
          <div className="space-y-3">
            {plan.changes.map((c, i) => (
              <ChangeCard
                key={i}
                done={done.includes(`${i}`)}
                onToggle={() => toggle(`${i}`)}
                title={<>{AREA_LABEL[c.area] ?? c.area}{c.target && <span className="text-slate-500"> · {c.target}</span>}</>}
                badge={applied.data?.applied[String(i)] ? `${ACTION_LABEL[c.action]} · ${APPLIED_LABEL[applied.data.applied[String(i)].status]}` : ACTION_LABEL[c.action]}
                why={applied.data?.applied[String(i)]?.note ? `${c.why} · Claude: ${applied.data.applied[String(i)].note}` : c.why}
                actions={<a className="btn-ghost !h-8 text-xs" href={linkedinUrl(profileUrl, c.area)} target="_blank" rel="noreferrer">Editar en LinkedIn ↗</a>}
              >
                <div className={`grid gap-3 ${c.current && c.action !== "add" ? "lg:grid-cols-2" : ""}`}>
                  {c.current && c.action !== "add" && <TextBlock label="Ahora" text={c.current} muted />}
                  {c.action !== "remove" && <TextBlock label="Propuesto" text={c.proposed} copy />}
                </div>
              </ChangeCard>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

// --- portfolio ---

const PRIORITY: Record<string, string> = {
  high: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  low: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
};
const PRIORITY_LABEL: Record<string, string> = { high: "Alta", medium: "Media", low: "Baja" };

function portfolioBrief(site: string, plan: PortfolioPlan): string {
  const items = plan.changes.map((c, i) =>
    `${i + 1}. **${c.page} - ${c.area}** (${PRIORITY_LABEL[c.priority]}): ${c.change}${c.suggested_text ? `\n   Texto:\n   > ${c.suggested_text.replace(/\n/g, "\n   > ")}` : ""}`,
  ).join("\n");
  return `# Cambios para el portafolio ${site}\n\n${plan.summary}\n\n${items}\n\nUsa solo estos textos y datos; no inventes logros ni cifras.`;
}

export function PortfolioTab() {
  const data = useCandidate();
  const { plan, make } = usePlan<PortfolioPlan>("portfolio");
  const { done, toggle } = useDone(`jobpilot-portfolio-done:${fingerprint(plan)}`);
  const [copied, setCopied] = useState(false);
  const profile = data.data?.profile;
  if (!data.data) return <ErrorBox error={data.error} />;
  if (!profile) return <NeedsProfile />;
  const site = profile.identity.website;

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Alinear tu portafolio con tu perfil</h2>
          <p className="muted mt-1">
            Lee tu portafolio{site ? ` (${site})` : ""} y te dice qué cambiar en cada página, con los textos listos. Puedes pasarle la lista
            completa a quien lo mantenga, o a un agente en el repositorio del portafolio.
          </p>
        </div>
        <div className="flex gap-2">
          {plan && (
            <button
              className="btn-ghost"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(portfolioBrief(site, plan));
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1800);
                } catch {
                  /* clipboard blocked */
                }
              }}
            >
              {copied ? "✓ Copiado" : "Copiar instrucciones (Markdown)"}
            </button>
          )}
          <button className="btn-primary" disabled={make.isPending} onClick={() => make.mutate()}>
            {make.isPending ? "Analizando…" : plan ? "Volver a analizar" : "Analizar portafolio"}
          </button>
        </div>
      </div>
      <ErrorBox error={make.error} />
      {plan && (
        <>
          <p className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60">{plan.summary}</p>
          <div className="space-y-3">
            {plan.changes.map((c, i) => (
              <ChangeCard
                key={i}
                done={done.includes(`${i}`)}
                onToggle={() => toggle(`${i}`)}
                title={<>{c.page}<span className="text-slate-500"> · {c.area}</span></>}
                badge={PRIORITY_LABEL[c.priority]}
                badgeStyle={PRIORITY[c.priority]}
                why={c.why}
                actions={site && pageUrl(site, c.page) ? <a className="btn-ghost !h-8 text-xs" href={pageUrl(site, c.page)!} target="_blank" rel="noreferrer">Ver página ↗</a> : null}
              >
                <p className="text-sm">{c.change}</p>
                {c.suggested_text && <div className="mt-2"><TextBlock label="Texto sugerido" text={c.suggested_text} copy /></div>}
              </ChangeCard>
            ))}
          </div>
        </>
      )}
      <CaseStudies />
    </div>
  );
}

// --- shared ---

function ChangeCard({ title, badge, badgeStyle, why, done, onToggle, actions, children }: {
  title: ReactNode;
  badge?: string;
  badgeStyle?: string;
  why: string;
  done: boolean;
  onToggle: () => void;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={`card space-y-3 transition-opacity ${done ? "opacity-55" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <label className="flex cursor-pointer items-center gap-2.5 font-medium">
          <input type="checkbox" checked={done} onChange={onToggle} />
          <span className={done ? "line-through" : ""}>{title}</span>
          {badge && <span className={`badge ${badgeStyle ?? "bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200"}`}>{badge}</span>}
        </label>
        {actions}
      </div>
      {children}
      <p className="text-xs text-slate-500 dark:text-slate-400">{why}</p>
    </div>
  );
}

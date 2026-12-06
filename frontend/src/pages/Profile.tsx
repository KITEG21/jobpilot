import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { CvTab, LinkedInTab, PortfolioTab } from "./profile/Channels";
import { GitHubTab } from "./profile/GitHubTab";
import { ProfileEditor } from "./profile/ProfileEditor";
import { VacanciesTab } from "./profile/Vacancies";
import { useEffect, useState } from "react";
import { RunLog } from "../components/RunLog";
import { ErrorBox, PageHeader } from "../components/ui";
import { api, type ProviderInfo } from "../lib/api";

interface Inputs {
  cv_file: string | null;
  linkedin_file: string | null;
  github: string | null;
  portfolio: string | null;
  provider?: string | null;
}
interface ChannelPreview {
  channel: string;
  available: boolean;
  source: string;
  chars: number;
  excerpt: string | null;
  error: string | null;
  meta: Record<string, unknown>;
}
interface Improvement { title: string; why: string; suggestion: string; priority: "high" | "medium" | "low" }
interface ChannelReview { channel: string; available: boolean; score: number; strengths: string[]; issues: string[]; improvements: Improvement[] }
interface NewFact { section: string; line: string; evidence: string }
interface Report {
  overall_score: number;
  summary: string;
  channels: ChannelReview[];
  target_fit: { profile: string; score: number; matched_keywords: string[]; missing_keywords: string[]; advice: string }[];
  inconsistencies: { channels: string[]; detail: string; fix: string }[];
  new_facts: NewFact[];
  drafts: Record<string, string>;
}
interface Audit {
  id: number;
  created_at: string;
  model: string;
  overall_score: number;
  channels: Record<string, number>;
  report?: Report;
  applied_facts?: { line: string; date: string }[];
}

const CHANNEL_LABEL: Record<string, string> = { cv: "CV", linkedin: "LinkedIn", github: "GitHub", portfolio: "Portafolio" };
const DRAFT_LABEL: Record<string, string> = {
  linkedin_headline: "Titular de LinkedIn",
  linkedin_about: "«Acerca de» de LinkedIn",
  github_bio: "Bio de GitHub",
  github_profile_readme: "README de perfil de GitHub",
  cv_summary: "Resumen del CV",
};
const PRIORITY: Record<string, string> = {
  high: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  low: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
};

function AuditTab() {
  const qc = useQueryClient();
  const data = useQuery({
    queryKey: ["profile-inputs"],
    queryFn: () => api.get<{ inputs: Inputs; documents: { cv: string[]; linkedin: string[] } }>("/profile/inputs"),
  });
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api.get<{ providers: ProviderInfo[] }>("/settings/ai") });
  const audits = useQuery({ queryKey: ["audits"], queryFn: () => api.get<Audit[]>("/profile/audits") });
  const command = useQuery({ queryKey: ["audit-command"], queryFn: () => api.get<{ installed: boolean; available: boolean }>("/profile/command") });
  const [inputs, setInputs] = useState<Inputs | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [selected, setSelected] = useState<number | null>(null);

  useEffect(() => {
    if (data.data && !inputs) setInputs(data.data.inputs);
  }, [data.data, inputs]);
  useEffect(() => {
    if (!selected && audits.data?.length) setSelected(audits.data[0].id);
  }, [audits.data, selected]);

  const preview = useMutation({ mutationFn: () => api.post<ChannelPreview[]>("/profile/preview", inputs) });
  const audit = useMutation({ mutationFn: () => api.post<{ id: number }>("/profile/audit", inputs), onSuccess: (r) => setRunId(r.id) });
  const install = useMutation({ mutationFn: () => api.post("/profile/command"), onSuccess: () => qc.invalidateQueries({ queryKey: ["audit-command"] }) });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch("/api/profile/linkedin", { method: "POST", body: form });
      if (!res.ok) throw new Error((await res.json()).detail ?? "Error al subir");
      return (await res.json()) as { path: string };
    },
    onSuccess: (r) => {
      setInputs((prev) => (prev ? { ...prev, linkedin_file: r.path } : prev));
      qc.invalidateQueries({ queryKey: ["profile-inputs"] });
    },
  });

  const set = (k: keyof Inputs, v: string) => setInputs((prev) => (prev ? { ...prev, [k]: v || null } : prev));
  const providers = ai.data?.providers.filter((p) => p.configured) ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="muted max-w-3xl">Audita tu CV, LinkedIn, GitHub y portafolio frente a tus perfiles de búsqueda. Las propuestas solo usan hechos de tus fuentes; nada se escribe sin tu confirmación.</p>
        {command.data?.available && !command.data.installed ? (
            <button className="btn-ghost" disabled={install.isPending} onClick={() => install.mutate()} title="Copia .claude/commands/audit-profile.md al workspace">
              Instalar /audit-profile en el workspace
            </button>
          ) : command.data?.installed ? <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">/audit-profile instalado</span> : null}
      </div>
      <ErrorBox error={data.error || install.error} />

      {inputs && data.data && (
        <div className="card grid gap-4 md:grid-cols-2">
          <div>
            <label className="label">CV</label>
            <select className="input" value={inputs.cv_file ?? ""} onChange={(e) => set("cv_file", e.target.value)}>
              <option value="">— ninguno —</option>
              {data.data.documents.cv.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          <div>
            <label className="label">LinkedIn (PDF exportado: Perfil → Más → Guardar en PDF)</label>
            <div className="flex gap-2">
              <select className="input" value={inputs.linkedin_file ?? ""} onChange={(e) => set("linkedin_file", e.target.value)}>
                <option value="">— ninguno —</option>
                {data.data.documents.linkedin.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
              <label className="btn-ghost shrink-0 cursor-pointer">
                Subir PDF
                <input type="file" accept="application/pdf" className="hidden" onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
              </label>
            </div>
            <ErrorBox error={upload.error} />
          </div>
          <div>
            <label className="label">Usuario de GitHub</label>
            <input className="input" value={inputs.github ?? ""} onChange={(e) => set("github", e.target.value)} />
          </div>
          <div>
            <label className="label">URL del portafolio</label>
            <input className="input" value={inputs.portfolio ?? ""} onChange={(e) => set("portfolio", e.target.value)} />
          </div>
          <div>
            <label className="label">IA</label>
            <select className="input" value={inputs.provider ?? ""} onChange={(e) => set("provider", e.target.value)}>
              <option value="">Según Ajustes (auditoría del perfil)</option>
              {providers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </div>
          <div className="flex items-end gap-2">
            <button className="btn-ghost" disabled={preview.isPending} onClick={() => preview.mutate()}>
              {preview.isPending ? "Leyendo…" : "Vista previa de fuentes"}
            </button>
            <button className="btn-primary" disabled={audit.isPending} onClick={() => audit.mutate()}>Analizar con IA</button>
          </div>
          <div className="md:col-span-2"><ErrorBox error={preview.error || audit.error} /></div>
          {preview.data && (
            <div className="grid gap-3 md:col-span-2 md:grid-cols-2">
              {preview.data.map((c) => (
                <div key={c.channel} className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60">
                  <div className="flex items-center justify-between">
                    <b>{CHANNEL_LABEL[c.channel]}</b>
                    <span className="muted text-xs">{c.available ? `${c.chars} caracteres` : c.error}</span>
                  </div>
                  {c.available && <p className="mt-1 line-clamp-4 text-xs text-slate-600 dark:text-slate-400">{c.excerpt}</p>}
                  {typeof c.meta.guard === "string" && c.meta.guard !== "clean" && <p className="mt-1 text-xs text-amber-700">⚠ {c.meta.guard}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {runId && (
        <div className="card">
          <RunLog runId={runId} compact onEnd={() => { setSelected(null); qc.invalidateQueries({ queryKey: ["audits"] }); }} />
        </div>
      )}

      {!!audits.data?.length && (
        <div className="grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
          <div className="card h-fit overflow-hidden !p-0">
            <h2 className="border-b border-slate-200/80 px-4 py-3 text-sm font-semibold dark:border-slate-800">Historial</h2>
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {audits.data.map((a) => (
                <li key={a.id}>
                  <button className={`w-full px-4 py-3 text-left text-sm transition-colors ${selected === a.id ? "bg-indigo-50/80 shadow-[inset_3px_0_0_var(--color-indigo-500)] dark:bg-indigo-500/10" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}`} onClick={() => setSelected(a.id)}>
                    <div className="flex justify-between"><b>{a.overall_score}/100</b><span className="muted text-xs">{new Date(a.created_at).toLocaleDateString()}</span></div>
                    <div className="muted text-xs">{Object.entries(a.channels).map(([k, v]) => `${CHANNEL_LABEL[k] ?? k} ${v}`).join(" · ")}</div>
                  </button>
                </li>
              ))}
            </ul>
          </div>
          {selected && <AuditView id={selected} />}
        </div>
      )}
    </div>
  );
}

function AuditView({ id }: { id: number }) {
  const qc = useQueryClient();
  const audit = useQuery({ queryKey: ["audit", id], queryFn: () => api.get<Audit>(`/profile/audits/${id}`) });
  const [tab, setTab] = useState("cv");
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const apply = useMutation({
    mutationFn: (facts: NewFact[]) => api.post<{ added: string[]; skipped_existing: string[] }>(`/profile/audits/${id}/facts`, { facts }),
    onSuccess: () => {
      setChosen(new Set());
      qc.invalidateQueries({ queryKey: ["audit", id] });
    },
  });
  const r = audit.data?.report;
  if (!r) return <ErrorBox error={audit.error} />;
  const channel = r.channels.find((c) => c.channel === tab);
  const applied = new Set(audit.data?.applied_facts?.map((f) => f.line.replace(/^- /, "")) ?? []);

  return (
    <div className="min-w-0 space-y-6">
      <div className="card">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-3xl font-semibold">{r.overall_score}</span>
          <span className="muted">/100 · {audit.data?.model}</span>
        </div>
        <p className="mt-2 text-sm">{r.summary}</p>
      </div>

      <div className="card">
        <div className="mb-4 flex flex-wrap gap-1">
          {r.channels.map((c) => (
            <button key={c.channel} className={`btn ${tab === c.channel ? "bg-indigo-600 text-white" : "border border-slate-300 dark:border-slate-700"}`} onClick={() => setTab(c.channel)}>
              {CHANNEL_LABEL[c.channel]} {c.available ? c.score : "—"}
            </button>
          ))}
        </div>
        {channel && (
          <div className="space-y-4 text-sm">
            <div className="grid gap-4 md:grid-cols-2">
              <List title="Fortalezas" items={channel.strengths} />
              <List title="Problemas" items={channel.issues} />
            </div>
            <h3 className="font-semibold">Mejoras</h3>
            {channel.improvements.map((imp, i) => (
              <div key={i} className="rounded-xl border border-slate-200 p-3 dark:border-slate-800">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`badge ${PRIORITY[imp.priority]}`}>{imp.priority}</span>
                  <b>{imp.title}</b>
                </div>
                <p className="muted mt-1">{imp.why}</p>
                <Copyable text={imp.suggestion} />
              </div>
            ))}
          </div>
        )}
      </div>

      {!!r.target_fit.length && (
        <div className="card space-y-3 text-sm">
          <h3 className="font-semibold">Encaje con tus perfiles de búsqueda</h3>
          {r.target_fit.map((t) => (
            <div key={t.profile} className="rounded-xl bg-slate-100 p-3 dark:bg-slate-800/60">
              <div className="flex justify-between"><b>{t.profile}</b><span>{t.score}/100</span></div>
              <p className="mt-1">{t.advice}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {t.matched_keywords.map((k) => <span key={k} className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">{k}</span>)}
                {t.missing_keywords.map((k) => <span key={k} className="badge bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300">falta: {k}</span>)}
              </div>
            </div>
          ))}
        </div>
      )}

      {!!r.inconsistencies.length && (
        <div className="card space-y-2 text-sm">
          <h3 className="font-semibold">Incoherencias entre canales</h3>
          {r.inconsistencies.map((x, i) => (
            <div key={i} className="border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
              <span className="muted">{x.channels.map((c) => CHANNEL_LABEL[c] ?? c).join(" ↔ ")}:</span> {x.detail}
              <div className="text-emerald-700 dark:text-emerald-400">→ {x.fix}</div>
            </div>
          ))}
        </div>
      )}

      <div className="card space-y-4 text-sm">
        <h3 className="font-semibold">Borradores listos para copiar</h3>
        {Object.entries(r.drafts).map(([k, v]) => (
          <div key={k}>
            <div className="label">{DRAFT_LABEL[k] ?? k}</div>
            <Copyable text={v} />
          </div>
        ))}
      </div>

      {!!r.new_facts.length && (
        <div className="card space-y-3 text-sm">
          <h3 className="font-semibold">Hechos que tu perfil no recoge</h3>
          <p className="muted">
            Revisa cada uno: si es cierto, se añade al final de su sección en 01-candidate-profile.md (igual que /expand, solo añade). Así /apply podrá usarlo.
          </p>
          {r.new_facts.map((f, i) => {
            const done = applied.has(f.line.replace(/^- /, ""));
            return (
              <label key={i} className={`flex gap-2 rounded-xl border border-slate-200 p-2 dark:border-slate-800 ${done ? "opacity-60" : ""}`}>
                <input type="checkbox" disabled={done} checked={chosen.has(i)} onChange={(e) => {
                  const next = new Set(chosen);
                  if (e.target.checked) next.add(i);
                  else next.delete(i);
                  setChosen(next);
                }} />
                <span>
                  <span className="muted">{f.section} ·</span> <code className="text-xs">{f.line}</code>
                  <span className="muted block text-xs">Evidencia: {f.evidence}{done ? " · ya añadido" : ""}</span>
                </span>
              </label>
            );
          })}
          <button className="btn-primary" disabled={!chosen.size || apply.isPending} onClick={() => apply.mutate(r.new_facts.filter((_, i) => chosen.has(i)))}>
            Añadir {chosen.size} a 01-candidate-profile.md
          </button>
          <ErrorBox error={apply.error} />
          {apply.data && <p className="text-emerald-700 dark:text-emerald-400">Añadidos: {apply.data.added.length}{apply.data.skipped_existing.length ? ` · ya existían: ${apply.data.skipped_existing.length}` : ""}</p>}
        </div>
      )}
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <h4 className="mb-1 font-semibold">{title}</h4>
      <ul className="list-disc space-y-1 pl-5">{items.map((s, i) => <li key={i}>{s}</li>)}</ul>
    </div>
  );
}

function Copyable({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative mt-2">
      <pre className="whitespace-pre-wrap break-words rounded-xl bg-slate-100 p-3 pr-20 font-sans text-sm dark:bg-slate-800/60">{text}</pre>
      <button
        className="btn-ghost absolute top-2 right-2 !px-2 !py-0.5 text-xs"
        onClick={() => {
          navigator.clipboard.writeText(text).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
      >
        {copied ? "Copiado" : "Copiar"}
      </button>
    </div>
  );
}

const TABS = [
  { id: "perfil", label: "Perfil" },
  { id: "cv", label: "CV" },
  { id: "linkedin", label: "LinkedIn" },
  { id: "github", label: "GitHub" },
  { id: "portafolio", label: "Portafolio" },
  { id: "vacantes", label: "Vacantes" },
  { id: "auditoria", label: "Auditoría" },
] as const;

export default function ProfilePage() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((t) => t.id === params.get("tab"))?.id ?? "perfil";
  return (
    <div>
      <PageHeader
        title="Mi perfil"
        subtitle="Tu perfil es la fuente de verdad: el CV, LinkedIn y tu portafolio se alinean con él, y todos los workflows lo usan."
      />
      <div role="tablist" className="mb-6 flex gap-1 overflow-x-auto border-b border-slate-200 dark:border-slate-800">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setParams(t.id === "perfil" ? {} : { tab: t.id })}
            className={`-mb-px shrink-0 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
              tab === t.id
                ? "border-indigo-500 text-indigo-700 dark:text-indigo-300"
                : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div key={tab} className="animate-page-in">
        {tab === "perfil" && <ProfileEditor />}
        {tab === "cv" && <CvTab />}
        {tab === "linkedin" && <LinkedInTab />}
        {tab === "github" && <GitHubTab />}
        {tab === "portafolio" && <PortfolioTab />}
        {tab === "vacantes" && <VacanciesTab />}
        {tab === "auditoria" && <AuditTab />}
      </div>
    </div>
  );
}

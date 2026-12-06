import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { BigScore, CopyButton, KeywordChips, Meter, PriorityBadge, TextBlock, Warnings, useSaved, when } from "./kit";
import type { AtsCheck, BulletRewrite, Competency, CvReviewRecord } from "./types";

const STATUS: Record<AtsCheck["status"], string> = { pass: "✓", warn: "!", fail: "✕" };
const STATUS_STYLE: Record<AtsCheck["status"], string> = {
  pass: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300",
  warn: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  fail: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
};
const MISSING: Record<string, string> = { action: "verbo de acción", technical: "qué técnico", scale: "escala/impacto", technology: "tecnología" };
const WHERE: Record<string, string> = { summary: "Resumen", skills: "Habilidades", experience: "Experiencia", projects: "Proyectos" };

export function CvReviewPanel() {
  const { data, run } = useSaved<CvReviewRecord>("/optimizer/cv", "cv");
  const qc = useQueryClient();
  const skills = useMutation({
    mutationFn: (competencies: Competency[]) => api.post("/optimizer/cv/skills", { competencies }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["candidate"] }),
  });
  const r = data?.review;

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Análisis técnico y ATS</h2>
          <p className="muted mt-1">
            Comprueba lo que un ATS puede leer de tu CV y qué palabras clave de tus perfiles de búsqueda encuentra, y lo revisa como un
            reclutador técnico: habilidades por categoría, viñetas con la fórmula verbo + qué técnico + escala + tecnología, y proyectos.
            {data && ` Último análisis: ${when(data.created_at)} (${data.model}).`}
          </p>
        </div>
        <button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate({})}>
          {run.isPending ? "Analizando…" : data ? "Volver a analizar" : "Analizar CV"}
        </button>
      </div>
      <ErrorBox error={run.error} />

      {data && r && (
        <>
          <div className="grid gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
            <div className="card space-y-4">
              <BigScore score={data.ats.overall} caption="compatibilidad ATS" />
              <Meter label="Formato y estructura" score={data.ats.format_score} />
              {data.ats.keywords.score != null && <Meter label="Palabras clave objetivo" score={data.ats.keywords.score} />}
              <p className="muted text-xs">Analizado: {data.ats.source}</p>
            </div>
            <div className="card space-y-3">
              <ul className="space-y-1.5 text-sm">
                {data.ats.checks.map((c) => (
                  <li key={c.id} className="flex items-start gap-2">
                    <span className={`badge !px-1.5 ${STATUS_STYLE[c.status]}`}>{STATUS[c.status]}</span>
                    <span><b className="font-medium">{c.label}</b>{c.detail && <span className="muted"> · {c.detail}</span>}</span>
                  </li>
                ))}
              </ul>
              <KeywordChips match={data.ats.keywords} />
            </div>
          </div>

          <div className="card space-y-2 text-sm">
            <h3 className="font-semibold">Veredicto</h3>
            <p>{r.summary}</p>
            {!!r.section_order.length && <p className="muted">Orden recomendado: {r.section_order.join(" → ")}</p>}
          </div>

          {!!r.ats_fixes.length && (
            <div className="card space-y-2 text-sm">
              <h3 className="font-semibold">Arreglos para ATS</h3>
              {r.ats_fixes.map((f, i) => (
                <div key={i} className="flex gap-2 border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
                  <PriorityBadge priority={f.priority} />
                  <span><b className="font-medium">{f.issue}</b> <span className="text-emerald-700 dark:text-emerald-400">→ {f.fix}</span></span>
                </div>
              ))}
            </div>
          )}

          {!!r.bullet_rewrites.length && (
            <div className="space-y-3">
              <h3 className="section-title">Viñetas reescritas</h3>
              <p className="muted -mt-2">
                Edita el texto si hace falta, rellena los marcadores [..] con datos reales o quítalos, y aplícalo a tu perfil. Después, «Regenerar
                desde el perfil» actualiza el PDF.
              </p>
              {r.bullet_rewrites.map((b, i) => <BulletCard key={`${data.created_at}-${i}`} bullet={b} warnings={data.warnings.bullets[String(i)]} />)}
            </div>
          )}

          {!!r.skills.length && (
            <div className="card space-y-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">Habilidades reorganizadas por categoría</h3>
                <button className="btn-ghost" disabled={skills.isPending || skills.isSuccess} onClick={() => skills.mutate(r.skills)}>
                  {skills.isSuccess ? "✓ Aplicado al perfil" : "Aplicar al perfil"}
                </button>
              </div>
              <Warnings items={data.warnings.skills} />
              <ul className="space-y-1">{r.skills.map((c) => <li key={c.category}><b>{c.category}:</b> {c.items}</li>)}</ul>
              <ErrorBox error={skills.error} />
            </div>
          )}

          {!!r.keyword_placements.length && (
            <div className="card space-y-2 text-sm">
              <h3 className="font-semibold">Dónde colocar las palabras clave</h3>
              {r.keyword_placements.map((k, i) => (
                <div key={i} className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
                  <span><span className="badge bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200">{k.keyword}</span> <span className="muted">{WHERE[k.where] ?? k.where}:</span> {k.suggestion}</span>
                  <CopyButton text={k.suggestion} />
                </div>
              ))}
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            {!!r.projects.length && (
              <div className="card space-y-3 text-sm">
                <h3 className="font-semibold">Proyectos para destacar</h3>
                {r.projects.map((p) => (
                  <div key={p.name}>
                    <p className="muted mb-1"><b className="text-slate-800 dark:text-slate-200">{p.name}</b> · {p.why}</p>
                    <TextBlock label="Entrada para el CV" text={p.entry} copy />
                  </div>
                ))}
              </div>
            )}
            {!!r.gaps.length && (
              <div className="card space-y-2 text-sm">
                <h3 className="font-semibold">Carencias técnicas</h3>
                <p className="muted">Términos que buscan tus objetivos y tus fuentes no respaldan: no se añaden al CV.</p>
                {r.gaps.map((g) => <p key={g.skill}><b>{g.skill}</b> → {g.how_to_address}</p>)}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function BulletCard({ bullet, warnings }: { bullet: BulletRewrite; warnings?: string[] }) {
  const qc = useQueryClient();
  const [text, setText] = useState(bullet.improved);
  const apply = useMutation({
    mutationFn: () => api.post("/optimizer/cv/bullet", { role: bullet.role, current: bullet.current, improved: text }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["candidate"] }),
  });
  const placeholder = /\[[^\]]*\]/.test(text);
  return (
    <div className={`card space-y-2 text-sm ${apply.isSuccess ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b>{bullet.role}</b>
        {bullet.missing.map((m) => <span key={m} className="badge bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300">le faltaba: {MISSING[m] ?? m}</span>)}
      </div>
      <TextBlock label="Ahora" text={bullet.current} muted />
      <textarea className="input min-h-20" value={text} onChange={(e) => setText(e.target.value)} />
      <Warnings items={warnings} />
      <div className="flex flex-wrap items-center gap-2">
        <CopyButton text={text} />
        <button className="btn-primary !h-7 !px-2.5 text-xs" disabled={placeholder || apply.isPending || apply.isSuccess} onClick={() => apply.mutate()}
          title={placeholder ? "Rellena o quita los marcadores [..] primero" : "Sustituye la viñeta en tu perfil"}>
          {apply.isSuccess ? "✓ Aplicada" : "Aplicar al perfil"}
        </button>
        {placeholder && <span className="muted text-xs">Rellena o quita los marcadores [..] para aplicarla.</span>}
      </div>
      <ErrorBox error={apply.error} />
    </div>
  );
}

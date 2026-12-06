import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { BigScore, Meter, PRIORITY_STYLE, when } from "./kit";
import type { LinkedInAnswers, LinkedInCard } from "./types";

const SECTION: Record<string, string> = {
  headline: "Titular", about: "Acerca de", experience: "Experiencia", skills: "Aptitudes", featured: "Destacado",
  visuals: "Foto y banner", credibility: "Credibilidad",
};
const SEVERITY: Record<string, string> = { high: "Alta", medium: "Media", low: "Baja" };

/** Deterministic scorecard of the LinkedIn export (no AI): the "before", and the "after" once a plan exists. */
export function LinkedInScorecard() {
  const qc = useQueryClient();
  const card = useQuery({ queryKey: ["optimizer", "linkedin"], queryFn: () => api.get<LinkedInCard>("/optimizer/linkedin"), retry: false });
  const [showAll, setShowAll] = useState(false);
  const c = card.data;
  if (card.error) return <ErrorBox error={card.error} />;
  if (!c) return null;
  const after = Object.fromEntries((c.projected?.scorecard ?? []).map((s) => [s.section, s.score]));
  const fixes = showAll ? c.score.fixes : c.score.fixes.slice(0, 6);
  const previous = c.history.length > 1 ? c.history[c.history.length - 2] : null;

  return (
    <div className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Diagnóstico por secciones</h2>
          <p className="muted mt-1">
            Reglas fijas sobre tu PDF exportado ({c.source}), con pesos para búsqueda de empleo: la experiencia pesa más. Las secciones que
            el PDF no muestra solo se puntúan con tus respuestas de abajo; si no respondes, quedan fuera, no cuentan como cero.
          </p>
        </div>
        <div className="text-right">
          <BigScore score={c.score.overall} caption={c.projected ? `con los cambios: ${c.projected.overall}` : "puntuación actual"} />
          {previous && <p className="muted text-xs">Exportación anterior: {previous.overall} ({when(previous.date)})</p>}
        </div>
      </div>

      <div className="grid gap-x-8 gap-y-3 md:grid-cols-2">
        {c.score.scorecard.map((s) => (
          <Meter key={s.section} label={<>{SECTION[s.section] ?? s.section} <span className="muted text-xs">· peso {s.weight}</span></>} score={s.score} after={after[s.section]} />
        ))}
      </div>
      {!!c.score.not_assessed.length && (
        <p className="muted text-xs">Sin evaluar (faltan datos): {c.score.not_assessed.map((s) => SECTION[s] ?? s).join(", ")}</p>
      )}
      {!c.score.keywords.length && (
        <p className="text-xs text-amber-700 dark:text-amber-400">Sin términos objetivo: añade palabras clave de título a tus perfiles de búsqueda para comprobar titular, «Acerca de» y aptitudes.</p>
      )}

      {!!c.score.fixes.length && (
        <div className="space-y-2 text-sm">
          <h3 className="font-semibold">Arreglos por prioridad</h3>
          {fixes.map((f) => (
            <div key={f.id} className="rounded-xl border border-slate-200 p-2.5 dark:border-slate-800">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`badge ${PRIORITY_STYLE[f.severity]}`}>{SEVERITY[f.severity]}</span>
                <span className="muted text-xs">{SECTION[f.section]}</span>
                <b className="font-medium">{f.problem}</b>
              </div>
              <p className="muted mt-1 text-xs">Evidencia: {f.evidence}</p>
              <p className="mt-0.5 text-emerald-700 dark:text-emerald-400">→ {f.fix}</p>
            </div>
          ))}
          {c.score.fixes.length > 6 && (
            <button className="btn-ghost !h-8 text-xs" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Ver menos" : `Ver los ${c.score.fixes.length}`}
            </button>
          )}
        </div>
      )}
      <Questionnaire answers={c.answers} onSaved={(data) => qc.setQueryData(["optimizer", "linkedin"], data)} />
    </div>
  );
}

type Tri = boolean | null | undefined;

function Questionnaire({ answers, onSaved }: { answers: LinkedInAnswers; onSaved: (c: LinkedInCard) => void }) {
  const [a, setA] = useState<LinkedInAnswers>(answers);
  useEffect(() => setA(answers), [answers]);
  const save = useMutation({ mutationFn: () => api.put<LinkedInCard>("/optimizer/linkedin/answers", a), onSuccess: onSaved });
  const tri = (k: keyof LinkedInAnswers, label: string) => (
    <label className="text-sm">
      <span className="label">{label}</span>
      <select className="input" value={a[k] == null ? "" : String(a[k])}
        onChange={(e) => setA({ ...a, [k]: e.target.value === "" ? null : e.target.value === "true" })}>
        <option value="">— sin responder —</option>
        <option value="true">Sí</option>
        <option value="false">No</option>
      </select>
    </label>
  );
  const num = (k: keyof LinkedInAnswers, label: string) => (
    <label className="text-sm">
      <span className="label">{label}</span>
      <input className="input" type="number" min={0} value={(a[k] as number | null | undefined) ?? ""}
        onChange={(e) => setA({ ...a, [k]: e.target.value === "" ? null : Number(e.target.value) })} />
    </label>
  );
  const banner = a.banner_custom as Tri;
  return (
    <details className="rounded-xl bg-slate-100 p-3 dark:bg-slate-800/60">
      <summary className="cursor-pointer text-sm font-medium">Lo que el PDF no muestra (míralo en tu perfil, en el móvil)</summary>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tri("photo", "¿Foto de perfil reciente, solo tú?")}
        {tri("banner_custom", "¿Banner propio (no el de por defecto)?")}
        {banner && tri("banner_states_value", "¿El banner dice qué haces?")}
        {num("featured_count", "Elementos en «Destacado»")}
        {!!a.featured_count && tri("featured_has_project", "¿Alguno es un proyecto o caso?")}
        {num("recommendations", "Recomendaciones recibidas")}
        {!!a.recommendations && tri("recent_specific_recommendation", "¿Alguna reciente y concreta?")}
      </div>
      <button className="btn-primary mt-3" disabled={save.isPending} onClick={() => save.mutate()}>Guardar y recalcular</button>
      <ErrorBox error={save.error} />
    </details>
  );
}

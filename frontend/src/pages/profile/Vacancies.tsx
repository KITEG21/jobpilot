import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RunLog } from "../../components/RunLog";
import { ErrorBox } from "../../components/ui";
import { api, fileUrl, type Job } from "../../lib/api";
import { Bubble, Chip } from "./CvStudio";
import { BigScore, CopyButton, KeywordChips, Meter, TextBlock, Warnings, when } from "./kit";
import type { JobAnalysisRecord, JobSummary, Requirement } from "./types";

const BAND_STYLE: Record<string, string> = {
  excellent: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300",
  good: "bg-lime-100 text-lime-800 dark:bg-lime-900/50 dark:text-lime-300",
  overqualified: "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300",
  stretch: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  low: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
  dealbreaker: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
};
const MET: Record<Requirement["met"], string> = { yes: "✓", partial: "◐", no: "✕" };
const MET_STYLE: Record<Requirement["met"], string> = {
  yes: "text-emerald-700 dark:text-emerald-400", partial: "text-amber-700 dark:text-amber-400", no: "text-red-700 dark:text-red-400",
};
const GAP: Record<string, string> = { critical: "eliminatoria", major: "importante", minor: "menor" };
const KIND: Record<string, string> = { required: "Imprescindibles", preferred: "Deseables", soft: "Competencias blandas" };

type Mode = "job" | "url" | "text";

export function VacanciesTab() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const list = useQuery({ queryKey: ["optimizer", "jobs"], queryFn: () => api.get<JobSummary[]>("/optimizer/jobs") });
  const postings = useQuery({ queryKey: ["jobs", "for-analysis"], queryFn: () => api.get<{ items: Job[] }>("/jobs?status=ranked&status=new&limit=300") });
  const [mode, setMode] = useState<Mode>("job");
  const [jobKey, setJobKey] = useState(params.get("job") ?? "");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [selected, setSelected] = useState<string | null>(null);

  // Arriving from a posting ("Analizar encaje"): open its latest analysis, if any
  useEffect(() => {
    const key = params.get("job");
    if (key && list.data && !selected) setSelected(list.data.find((j) => j.job_key === key)?.slug ?? null);
  }, [params, list.data, selected]);
  useEffect(() => {
    if (!selected && !params.get("job") && list.data?.length) setSelected(list.data[0].slug);
  }, [list.data, selected, params]);

  const analyze = useMutation({
    mutationFn: () => api.post<JobAnalysisRecord>("/optimizer/jobs", mode === "job" ? { job_key: jobKey } : mode === "url" ? { url } : { text }),
    onSuccess: (r) => {
      qc.setQueryData(["optimizer", "job", r.slug], r);
      qc.invalidateQueries({ queryKey: ["optimizer", "jobs"] });
      setSelected(r.slug);
      if (params.get("job")) setParams({ tab: "vacantes" });
    },
  });
  const autoStarted = useRef(false);
  useEffect(() => {
    if (params.get("auto") === "1" && jobKey && list.data && !autoStarted.current && !analyze.isPending) {
      autoStarted.current = true;
      if (!list.data.some((j) => j.job_key === jobKey)) analyze.mutate();
    }
  }, [params, jobKey, list.data, analyze]);
  const ready = mode === "job" ? !!jobKey : mode === "url" ? /^https?:\/\//.test(url) : text.trim().length > 200;
  const items = postings.data?.items ?? [];

  return (
    <div className="space-y-4">
      <div className="card space-y-3">
        <div className="max-w-3xl">
          <h2 className="font-semibold">Analizar una vacante antes de adaptar el CV</h2>
          <p className="muted mt-1">
            Separa requisitos imprescindibles y deseables, comprueba cuáles cumples con evidencia de tu perfil, calcula el encaje (70 %
            imprescindibles, 30 % deseables), gradúa cada carencia, detecta señales de alarma y propone la estrategia. Después puedes generar
            un CV adaptado: reordena y enfatiza lo que ya tienes, sin tocar tu CV maestro.
          </p>
        </div>
        <div className="flex flex-wrap gap-1">
          {(["job", "url", "text"] as Mode[]).map((m) => (
            <button key={m} className={`btn !h-8 text-xs ${mode === m ? "bg-indigo-600 text-white" : "border border-slate-300 dark:border-slate-700"}`} onClick={() => setMode(m)}>
              {m === "job" ? "Oferta guardada" : m === "url" ? "URL" : "Pegar texto"}
            </button>
          ))}
        </div>
        {mode === "job" && (
          <select className="input" value={jobKey} onChange={(e) => setJobKey(e.target.value)}>
            <option value="">— elige una oferta —</option>
            {jobKey && !items.some((j) => j.key === jobKey) && <option value={jobKey}>{jobKey}</option>}
            {items.map((j) => <option key={j.key} value={j.key}>{j.rank_score != null ? `[${j.rank_score}] ` : ""}{j.title} · {j.company}</option>)}
          </select>
        )}
        {mode === "url" && <input className="input" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />}
        {mode === "text" && <textarea className="input min-h-40" placeholder="Pega aquí la descripción completa de la oferta" value={text} onChange={(e) => setText(e.target.value)} />}
        <button className="btn-primary" disabled={!ready || analyze.isPending} onClick={() => analyze.mutate()}>
          {analyze.isPending ? "Analizando…" : "Analizar vacante"}
        </button>
        <ErrorBox error={analyze.error || list.error} />
      </div>

      {!!list.data?.length && (
        <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <ul className="card h-fit divide-y divide-slate-100 !p-0 dark:divide-slate-800">
            {list.data.map((j) => (
              <li key={j.slug}>
                <button className={`w-full px-4 py-3 text-left text-sm ${selected === j.slug ? "bg-indigo-50/80 dark:bg-indigo-500/10" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}`}
                  onClick={() => setSelected(j.slug)}>
                  <div className="flex items-center justify-between gap-2">
                    <b className="truncate">{j.company}</b>
                    {j.score != null && <span className={`badge ${BAND_STYLE[j.band ?? ""] ?? ""}`}>{j.score}%</span>}
                  </div>
                  <div className="muted truncate text-xs">{j.title}</div>
                  <div className="muted text-xs">{when(j.created_at)}{j.tailored ? " · CV adaptado" : ""}</div>
                </button>
              </li>
            ))}
          </ul>
          {selected && <AnalysisView key={selected} slug={selected} onDeleted={() => setSelected(null)} />}
        </div>
      )}
    </div>
  );
}

function AnalysisView({ slug, onDeleted }: { slug: string; onDeleted: () => void }) {
  const qc = useQueryClient();
  const rec = useQuery({ queryKey: ["optimizer", "job", slug], queryFn: () => api.get<JobAnalysisRecord>(`/optimizer/jobs/${slug}`) });
  const [runId, setRunId] = useState<number | null>(null);
  const tailor = useMutation({ mutationFn: () => api.post<{ run_id: number }>(`/optimizer/jobs/${slug}/tailor`), onSuccess: (r) => setRunId(r.run_id) });
  const remove = useMutation({
    mutationFn: () => api.del(`/optimizer/jobs/${slug}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["optimizer", "jobs"] });
      onDeleted();
    },
  });
  const r = rec.data;
  if (!r) return <ErrorBox error={rec.error} />;
  const a = r.analysis;
  const m = r.match;
  const t = r.tailored;
  const byKind = (kind: string) => a.requirements.filter((x) => x.kind === kind);

  return (
    <div className="min-w-0 space-y-4">
      <div className="card space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold">{a.title}</h3>
            <p className="muted">{[a.company, a.location, a.seniority, a.salary].filter(Boolean).join(" · ")}</p>
            {r.url && <a className="text-xs text-indigo-700 hover:underline dark:text-indigo-300" href={r.url} target="_blank" rel="noreferrer">Ver oferta ↗</a>}
          </div>
          <div className="text-right">
            <BigScore score={m.score} caption="encaje" />
            <span className={`badge mt-1 ${BAND_STYLE[m.band]}`}>{m.label}</span>
          </div>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          {m.required.pct != null && <Meter label={`Imprescindibles (${m.required.met}/${m.required.total})`} score={m.required.pct} />}
          {m.preferred.pct != null && <Meter label={`Deseables (${m.preferred.met}/${m.preferred.total})`} score={m.preferred.pct} />}
        </div>
        {!!m.critical.length && <Warnings title="Requisitos eliminatorios" items={m.critical} />}
        {r.guard !== "clean" && <p className="text-xs text-amber-700 dark:text-amber-400">⚠ posting_guard: {r.guard}</p>}
        <p className="text-sm">{a.summary}</p>
        <p className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60"><b>Recomendación:</b> {a.recommendation}</p>
      </div>

      <div className="card space-y-4 text-sm">
        {(["required", "preferred", "soft"] as const).map((kind) => !!byKind(kind).length && (
          <div key={kind}>
            <h4 className="mb-1.5 font-semibold">{KIND[kind]}</h4>
            <ul className="space-y-1.5">
              {byKind(kind).map((q, i) => (
                <li key={i} className="flex gap-2">
                  <span className={`w-4 shrink-0 font-semibold ${MET_STYLE[q.met]}`}>{MET[q.met]}</span>
                  <span>
                    {q.text}
                    {q.gap !== "none" && <span className={`badge ml-1.5 ${q.gap === "critical" ? BAND_STYLE.dealbreaker : q.gap === "major" ? BAND_STYLE.stretch : BAND_STYLE.overqualified}`}>carencia {GAP[q.gap]}</span>}
                    {q.evidence && <span className="muted block text-xs">{q.evidence}</span>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
        <KeywordChips match={r.cv_keywords} label="de la oferta en tu perfil" />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {!!a.strengths.length && (
          <div className="card space-y-2 text-sm">
            <h4 className="font-semibold text-emerald-700 dark:text-emerald-400">Fortalezas para destacar</h4>
            {a.strengths.map((s, i) => <p key={i}><b>{s.point}</b> · {s.how_to_use}</p>)}
            {!!a.experience_order.length && <p className="muted">Empieza por: {a.experience_order.join(" → ")}</p>}
          </div>
        )}
        {!!a.gap_strategies.length && (
          <div className="card space-y-2 text-sm">
            <h4 className="font-semibold text-amber-700 dark:text-amber-400">Cómo tratar cada carencia</h4>
            {a.gap_strategies.map((g, i) => <p key={i}><b>{g.gap}</b> <span className="muted">({GAP[g.severity] ?? g.severity})</span> · {g.strategy}</p>)}
          </div>
        )}
        {(!!a.red_flags.length || !!a.positive_signals.length) && (
          <div className="card space-y-2 text-sm">
            <h4 className="font-semibold">Señales</h4>
            {a.red_flags.map((f, i) => <p key={i}>⚠ <b>«{f.phrase}»</b> · {f.interpretation}</p>)}
            {a.positive_signals.map((s, i) => <p key={i} className="text-emerald-700 dark:text-emerald-400">✓ {s}</p>)}
          </div>
        )}
        {!!a.cover_letter_points.length && (
          <div className="card space-y-2 text-sm">
            <div className="flex items-center justify-between gap-2">
              <h4 className="font-semibold">Puntos para la carta</h4>
              <CopyButton text={a.cover_letter_points.map((p) => `- ${p}`).join("\n")} />
            </div>
            <ul className="list-disc space-y-1 pl-5">{a.cover_letter_points.map((p, i) => <li key={i}>{p}</li>)}</ul>
          </div>
        )}
      </div>

      <div className="card space-y-3 text-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-2xl">
            <h4 className="font-semibold">CV adaptado a esta vacante</h4>
            <p className="muted mt-1">
              Parte de tu perfil: reescribe el resumen, reordena habilidades, experiencias y viñetas y elige proyectos, sin añadir hechos. Se
              guarda en cv/tailored/; tu CV maestro no cambia. Comprueba los avisos de veracidad antes de enviarlo.
            </p>
          </div>
          <div className="flex gap-2">
            <button className="btn-danger" disabled={remove.isPending} onClick={() => remove.mutate()}>Borrar análisis</button>
            <button className="btn-primary" disabled={!!runId || tailor.isPending} onClick={() => tailor.mutate()}>{t ? "Volver a adaptar" : "Adaptar CV"}</button>
          </div>
        </div>
        <ErrorBox error={tailor.error || remove.error} />
        {runId && <RunLog runId={runId} compact onEnd={() => { setRunId(null); qc.invalidateQueries({ queryKey: ["optimizer", "job", slug] }); qc.invalidateQueries({ queryKey: ["optimizer", "jobs"] }); }} />}
        {t && (
          <div className="space-y-3">
            {t.keywords_before.score != null && t.keywords_after.score != null && (
              <Meter label="Palabras clave de la oferta: antes → después" score={t.keywords_before.score} after={t.keywords_after.score} />
            )}
            <Warnings items={t.warnings} />
            <TextBlock label="Resumen adaptado" text={t.plan.summary} copy />
            {!!t.plan.changes.length && (
              <div>
                <div className="label">Cambios (guárdalos para preparar la entrevista)</div>
                <ul className="list-disc space-y-1 pl-5">{t.plan.changes.map((c, i) => <li key={i}>{c}</li>)}</ul>
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              {t.pdf && <a className="btn-ghost" href={fileUrl(t.pdf)} download>Descargar PDF</a>}
              <a className="btn-ghost" href={fileUrl(t.tex)} download>Descargar .tex</a>
            </div>
            <div className="grid gap-4 xl:grid-cols-[minmax(0,24rem)_minmax(0,1fr)]">
              <TailorFeedback slug={slug} record={r} />
              {t.pdf ? (
                <iframe key={t.created_at} title="CV adaptado" src={`${fileUrl(t.pdf)}&t=${encodeURIComponent(t.created_at)}#view=FitH`}
                  className="h-[70vh] w-full rounded-2xl border border-slate-200 bg-slate-100 dark:border-slate-800 dark:bg-slate-800" />
              ) : (
                <p className="muted">El PDF no compiló: revisa el registro de la última ejecución.</p>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}


const FEEDBACK_STARTERS = [
  "Que quepa en una sola página",
  "Destaca más la experiencia que pide la oferta",
  "Acorta el resumen y hazlo más directo",
  "Quita la sección de referencias",
];

/** Feedback on the CV tailored to this posting: each message revises it, re-renders it and can be undone. */
function TailorFeedback({ slug, record }: { slug: string; record: JobAnalysisRecord }) {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const started = (r: { run_id: number }) => setRunId(r.run_id);
  const send = useMutation({ mutationFn: (message: string) => api.post<{ run_id: number }>(`/optimizer/jobs/${slug}/feedback`, { message }), onSuccess: started });
  const undo = useMutation({ mutationFn: () => api.post<{ run_id: number }>(`/optimizer/jobs/${slug}/undo`), onSuccess: started });
  const busy = runId != null || send.isPending || undo.isPending;
  const t = record.tailored!;
  const messages = t.feedback ?? [];
  const lastAi = [...messages].reverse().find((m) => m.role === "assistant")?.suggestions ?? [];
  const chips = messages.length ? [...new Set([...lastAi, ...FEEDBACK_STARTERS])].slice(0, 5) : FEEDBACK_STARTERS;
  const submit = (message: string) => {
    const m = message.trim();
    if (!m || busy) return;
    setPending(m);
    setText("");
    send.mutate(m);
  };

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 p-3 dark:border-slate-800">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h5 className="font-semibold">Tu feedback sobre este CV</h5>
          <p className="muted text-xs">
            Solo cambia el CV de esta oferta.{t.pages != null && ` Ahora: ${t.pages} ${t.pages === 1 ? "página" : "páginas"}.`}
          </p>
        </div>
        <button className="btn-ghost !h-8 text-xs" disabled={busy || !record.can_undo} onClick={() => undo.mutate()}>Deshacer</button>
      </div>
      <div className="max-h-96 min-h-24 space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-3 dark:bg-slate-900/40">
        {!messages.length && !pending && <p className="muted text-sm">Dile qué cambiar: longitud, qué destacar, el tono del resumen, qué quitar…</p>}
        {messages.map((m, i) => <Bubble key={i} m={m} />)}
        {pending && <Bubble m={{ role: "user", text: pending, at: "" }} />}
        {runId && (
          <div className="rounded-xl border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
            <RunLog runId={runId} compact onEnd={() => {
              setRunId(null);
              setPending(null);
              qc.invalidateQueries({ queryKey: ["optimizer", "job", slug] });
            }} />
          </div>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {chips.map((c) => <Chip key={c} text={c} disabled={busy} onClick={() => submit(c)} />)}
      </div>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
        <textarea className="input min-h-11 flex-1 resize-none" rows={2} value={text} disabled={busy}
          placeholder="Ej.: «pon primero el proyecto de Python» o «menos técnico en el resumen»"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit(text);
            }
          }} />
        <button className="btn-primary self-end" disabled={busy || !text.trim()}>Enviar</button>
      </form>
      <ErrorBox error={send.error || undo.error} />
    </div>
  );
}

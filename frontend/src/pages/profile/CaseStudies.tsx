import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { CopyButton, Warnings, download, when } from "./kit";
import type { CaseStudyRecord, Project } from "./types";

interface Listing { items: { slug: string; project: string; created_at: string }[]; projects: Project[] }

export function CaseStudies() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["optimizer", "case-studies"], queryFn: () => api.get<Listing>("/optimizer/case-studies") });
  const [project, setProject] = useState("");
  const [repo, setRepo] = useState("");
  const [notes, setNotes] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const projects = list.data?.projects ?? [];

  useEffect(() => {
    if (!selected && list.data?.items.length) setSelected(list.data.items[0].slug);
  }, [list.data, selected]);

  const generate = useMutation({
    mutationFn: () => api.post<CaseStudyRecord>("/optimizer/case-studies", { project, repo_url: repo, notes }),
    onSuccess: (r) => {
      qc.setQueryData(["optimizer", "case-study", r.slug], r);
      qc.invalidateQueries({ queryKey: ["optimizer", "case-studies"] });
      setSelected(r.slug);
    },
  });

  return (
    <div className="space-y-4">
      <div className="card space-y-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Casos de estudio</h2>
          <p className="muted mt-1">
            Convierte un proyecto en un caso de estudio para tu portafolio: problema, enfoque, arquitectura y decisiones, solución, resultados
            y aprendizajes. Lee tu perfil y, si lo indicas, el README y la estructura del repositorio. Lo que falte queda como pregunta para ti,
            no se inventa.
          </p>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <label>
            <span className="label">Proyecto</span>
            <input className="input" list="profile-projects" value={project} placeholder="Nombre del proyecto"
              onChange={(e) => {
                setProject(e.target.value);
                const p = projects.find((x) => x.name === e.target.value);
                if (p?.url) setRepo(p.url);
              }} />
            <datalist id="profile-projects">{projects.map((p) => <option key={p.name} value={p.name} />)}</datalist>
          </label>
          <label>
            <span className="label">Repositorio de GitHub (opcional)</span>
            <input className="input" value={repo} placeholder="https://github.com/usuario/repo" onChange={(e) => setRepo(e.target.value)} />
          </label>
          <label className="md:col-span-2">
            <span className="label">Notas (opcional): datos que solo tú sabes, como equipo, duración, métricas o alternativas descartadas</span>
            <textarea className="input min-h-20" value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
        </div>
        <button className="btn-primary" disabled={!project.trim() || generate.isPending} onClick={() => generate.mutate()}>
          {generate.isPending ? "Escribiendo…" : "Generar caso de estudio"}
        </button>
        <ErrorBox error={generate.error || list.error} />
      </div>

      {!!list.data?.items.length && (
        <div className="grid gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
          <ul className="card h-fit divide-y divide-slate-100 !p-0 dark:divide-slate-800">
            {list.data.items.map((c) => (
              <li key={c.slug}>
                <button className={`w-full px-4 py-3 text-left text-sm ${selected === c.slug ? "bg-indigo-50/80 dark:bg-indigo-500/10" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}`}
                  onClick={() => setSelected(c.slug)}>
                  <b>{c.project}</b>
                  <div className="muted text-xs">{when(c.created_at)}</div>
                </button>
              </li>
            ))}
          </ul>
          {selected && <CaseStudyView slug={selected} onDeleted={() => setSelected(null)} />}
        </div>
      )}
    </div>
  );
}

function CaseStudyView({ slug, onDeleted }: { slug: string; onDeleted: () => void }) {
  const qc = useQueryClient();
  const cs = useQuery({ queryKey: ["optimizer", "case-study", slug], queryFn: () => api.get<CaseStudyRecord>(`/optimizer/case-studies/${slug}`) });
  const remove = useMutation({
    mutationFn: () => api.del(`/optimizer/case-studies/${slug}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["optimizer", "case-studies"] });
      onDeleted();
    },
  });
  const c = cs.data;
  if (!c) return <ErrorBox error={cs.error} />;
  return (
    <div className="min-w-0 space-y-4">
      <div className="card space-y-3 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold">{c.study.title}</h3>
          <div className="flex gap-2">
            <CopyButton text={c.markdown} label="Copiar Markdown" />
            <button className="btn-ghost !h-7 !px-2.5 text-xs" onClick={() => download(`${c.slug}.md`, c.markdown)}>Descargar .md</button>
            <button className="btn-danger !h-7 !px-2.5 text-xs" disabled={remove.isPending} onClick={() => remove.mutate()}>Borrar</button>
          </div>
        </div>
        <Warnings items={c.warnings} />
        {!!c.study.questions.length && (
          <div className="rounded-xl bg-amber-50/80 p-3 dark:bg-amber-950/30">
            <b>Para completarlo, responde:</b>
            <ul className="mt-1 list-disc pl-5">{c.study.questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
            <p className="muted mt-1 text-xs">Escribe las respuestas en «Notas» y vuelve a generarlo.</p>
          </div>
        )}
        {!!c.study.visuals.length && <p className="muted">Imágenes que necesita: {c.study.visuals.join(" · ")}</p>}
        <pre className="max-h-[36rem] overflow-auto whitespace-pre-wrap break-words rounded-xl bg-slate-100 p-3 font-mono text-xs dark:bg-slate-800/60">{c.markdown}</pre>
      </div>
    </div>
  );
}

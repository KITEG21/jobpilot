import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { RunLog } from "../../components/RunLog";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { EMPTY_PROFILE, when, type Profile, type ProfileResponse } from "./types";

const DRIFT_LABEL: Record<string, string> = { profile_md: "01-candidate-profile.md", claude: "CLAUDE.md", cv: "el CV maestro" };

/** The canonical profile: generate it from the sources, edit it, apply it to the engine. */
export function ProfileEditor() {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: ["candidate"], queryFn: () => api.get<ProfileResponse>("/candidate") });
  const [draft, setDraft] = useState<Profile | null>(null);
  const [runId, setRunId] = useState<{ id: number; kind: "generate" | "apply" } | null>(null);
  const saved = data.data?.profile ?? null;
  const st = data.data?.status;

  useEffect(() => {
    if (saved && !draft) setDraft(structuredClone(saved));
  }, [saved, draft]);

  const dirty = !!draft && JSON.stringify(draft) !== JSON.stringify(saved ?? null);
  const save = useMutation({
    mutationFn: (p: Profile) => api.put<ProfileResponse>("/candidate", p),
    onSuccess: (r) => {
      qc.setQueryData(["candidate"], r);
      setDraft(structuredClone(r.profile));
    },
  });
  const generate = useMutation({
    mutationFn: (useChannels: boolean) => api.post<{ run_id: number }>("/candidate/generate", { use_channels: useChannels }),
    onSuccess: (r) => setRunId({ id: r.run_id, kind: "generate" }),
  });
  const apply = useMutation({
    mutationFn: async () => {
      if (dirty && draft) await save.mutateAsync(draft);
      return api.post<{ run_id: number }>("/candidate/apply");
    },
    onSuccess: (r) => setRunId({ id: r.run_id, kind: "apply" }),
  });
  const busy = !!runId || generate.isPending || apply.isPending;
  const onRunEnd = () => {
    const kind = runId?.kind;
    setRunId(null);
    qc.invalidateQueries({ queryKey: ["candidate"] }).then(() => {
      // A fresh profile from the AI replaces the editor's contents
      if (kind === "generate") setDraft(null);
    });
  };

  if (!st) return <ErrorBox error={data.error} />;

  return (
    <div className="space-y-4 pb-20">
      <SourcesCard
        hasProfile={st.exists}
        busy={busy}
        onGenerate={() => (!st.exists || confirm("Se reconstruirá el perfil desde tus fuentes. Lo que editaste se usa como base y se conserva una copia. ¿Continuar?")) && generate.mutate(true)}
      />

      {!!st.drift.length && (
        <Banner tone="amber" action={<button className="btn-primary" disabled={busy} onClick={() => generate.mutate(false)}>Incorporar al perfil</button>}>
          Los agentes añadieron o cambiaron datos en {st.drift.map((d) => DRIFT_LABEL[d] ?? d).join(", ")} desde la última vez. Incorpóralos para que tu perfil siga siendo la fuente de verdad.
        </Banner>
      )}
      {st.exists && !dirty && (st.dirty || !st.applied_at) && (
        <Banner tone="indigo" action={<button className="btn-primary" disabled={busy} onClick={() => apply.mutate()}>Aplicar al motor</button>}>
          {st.applied_at ? "Hay cambios guardados que aún no están en el motor." : "Tu perfil aún no se ha aplicado al motor."} Al aplicar se regeneran
          01-candidate-profile.md, la sección de CLAUDE.md y el CV maestro (con copia de seguridad), y se compila el PDF.
        </Banner>
      )}
      {st.applied_at && !st.dirty && !st.drift.length && !dirty && (
        <p className="muted text-xs">Aplicado al motor el {when(st.applied_at)}. Los workflows (/apply, /redraft…) ya usan esta versión.</p>
      )}

      {runId && (
        <div className="card">
          <RunLog runId={runId.id} compact onEnd={onRunEnd} />
        </div>
      )}
      <ErrorBox error={generate.error || apply.error || save.error} />

      {!st.exists && !draft && !busy && (
        <div className="card flex flex-col items-center gap-3 py-10 text-center">
          <p className="max-w-lg text-sm text-slate-600 dark:text-slate-400">
            Genera tu perfil desde tus fuentes, o empieza uno vacío y rellénalo a mano. Será la fuente de verdad: tu CV, LinkedIn y portafolio se alinean con él.
          </p>
          <button className="btn-ghost" onClick={() => setDraft(structuredClone(EMPTY_PROFILE))}>Empezar vacío</button>
        </div>
      )}

      {draft && <Editor value={draft} onChange={setDraft} />}

      {dirty && (
        <div className="fixed right-4 bottom-4 left-4 z-30 mx-auto flex max-w-3xl animate-pop-in items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white/95 px-4 py-3 shadow-lift backdrop-blur md:left-72 dark:border-slate-700 dark:bg-slate-900/95">
          <span className="text-sm font-medium">Cambios sin guardar</span>
          <div className="flex gap-2">
            <button className="btn-ghost" onClick={() => setDraft(saved ? structuredClone(saved) : null)}>Descartar</button>
            <button className="btn-ghost" disabled={save.isPending} onClick={() => save.mutate(draft!)}>Guardar</button>
            <button className="btn-primary" disabled={busy} onClick={() => apply.mutate()}>Guardar y aplicar</button>
          </div>
        </div>
      )}
    </div>
  );
}

function Banner({ tone, action, children }: { tone: "amber" | "indigo"; action: ReactNode; children: ReactNode }) {
  const style = tone === "amber"
    ? "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
    : "border-indigo-200 bg-indigo-50 text-indigo-900 dark:border-indigo-900/60 dark:bg-indigo-950/40 dark:text-indigo-200";
  return (
    <div className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border p-4 text-sm ${style}`}>
      <p className="max-w-3xl">{children}</p>
      {action}
    </div>
  );
}

// --- sources ---

interface Inputs { cv_file: string | null; linkedin_file: string | null; github: string | null; portfolio: string | null }

function SourcesCard({ hasProfile, busy, onGenerate }: { hasProfile: boolean; busy: boolean; onGenerate: () => void }) {
  const qc = useQueryClient();
  const data = useQuery({
    queryKey: ["profile-inputs"],
    queryFn: () => api.get<{ inputs: Inputs; documents: { cv: string[]; linkedin: string[] } }>("/profile/inputs"),
  });
  const [inputs, setInputs] = useState<Inputs | null>(null);
  const [open, setOpen] = useState(!hasProfile);
  useEffect(() => {
    if (data.data && !inputs) setInputs(data.data.inputs);
  }, [data.data, inputs]);
  const saveInputs = useMutation({ mutationFn: (i: Inputs) => api.put("/profile/inputs", i), onSuccess: () => qc.invalidateQueries({ queryKey: ["profile-inputs"] }) });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch("/api/profile/linkedin", { method: "POST", body: form });
      if (!res.ok) throw new Error((await res.json()).detail ?? "Error al subir");
      return (await res.json()) as { path: string };
    },
    onSuccess: (r) => setInputs((prev) => (prev ? { ...prev, linkedin_file: r.path } : prev)),
  });
  if (!inputs || !data.data) return <ErrorBox error={data.error} />;
  const set = (k: keyof Inputs, v: string) => setInputs({ ...inputs, [k]: v || null });
  const docs = data.data.documents;
  const summary = [inputs.cv_file && "CV", inputs.linkedin_file && "LinkedIn", inputs.github && "GitHub", inputs.portfolio && "portafolio"].filter(Boolean).join(" · ");

  return (
    <div className="card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">Fuentes</h2>
          <p className="muted">{summary ? `Se usarán: ${summary}, además de tu perfil actual del motor.` : "Elige de dónde construir tu perfil."}</p>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" onClick={() => setOpen(!open)}>{open ? "Ocultar" : "Cambiar fuentes"}</button>
          <button className="btn-primary" disabled={busy || saveInputs.isPending} onClick={() => saveInputs.mutateAsync(inputs).then(onGenerate)}>
            {hasProfile ? "Regenerar desde fuentes" : "Generar mi perfil"}
          </button>
        </div>
      </div>
      {open && (
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label className="label">CV (PDF, .tex, .docx)</label>
            <select className="input" value={inputs.cv_file ?? ""} onChange={(e) => set("cv_file", e.target.value)}>
              <option value="">— ninguno —</option>
              {docs.cv.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          <div>
            <label className="label">LinkedIn (PDF exportado: Perfil → Más → Guardar como PDF)</label>
            <div className="flex gap-2">
              <select className="input" value={inputs.linkedin_file ?? ""} onChange={(e) => set("linkedin_file", e.target.value)}>
                <option value="">— ninguno —</option>
                {docs.linkedin.map((d) => <option key={d} value={d}>{d}</option>)}
                {inputs.linkedin_file && !docs.linkedin.includes(inputs.linkedin_file) && <option value={inputs.linkedin_file}>{inputs.linkedin_file}</option>}
              </select>
              <label className="btn-ghost shrink-0 cursor-pointer">
                Subir
                <input type="file" accept="application/pdf" className="hidden" onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
              </label>
            </div>
          </div>
          <div>
            <label className="label">GitHub (usuario o URL)</label>
            <input className="input" value={inputs.github ?? ""} onChange={(e) => set("github", e.target.value)} />
          </div>
          <div>
            <label className="label">Portafolio (URL)</label>
            <input className="input" value={inputs.portfolio ?? ""} onChange={(e) => set("portfolio", e.target.value)} />
          </div>
          <ErrorBox error={upload.error || saveInputs.error} />
        </div>
      )}
    </div>
  );
}

// --- editor ---

function Editor({ value: p, onChange }: { value: Profile; onChange: (p: Profile) => void }) {
  const up = <K extends keyof Profile>(k: K, v: Profile[K]) => onChange({ ...p, [k]: v });
  const id = p.identity;
  const setId = (k: keyof Profile["identity"], v: string) => up("identity", { ...id, [k]: v });

  return (
    <div className="space-y-4">
      <Card title="Identidad y contacto" open>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Text label="Nombre completo" value={id.full_name} onChange={(v) => setId("full_name", v)} />
          <Text label="Nombre (en el CV)" value={id.first_name} onChange={(v) => setId("first_name", v)} />
          <Text label="Apellidos (en el CV)" value={id.last_name} onChange={(v) => setId("last_name", v)} />
          <Text label="Titular del CV" value={id.headline} onChange={(v) => setId("headline", v)} placeholder="Backend Software Engineer" />
          <Text label="Ubicación" value={id.location} onChange={(v) => setId("location", v)} placeholder="Ciudad, País" />
          <Text label="Condiciones de ubicación" value={id.location_note} onChange={(v) => setId("location_note", v)} placeholder="remoto; presencial solo en…" />
          <Text label="Email" value={id.email} onChange={(v) => setId("email", v)} />
          <Text label="Teléfono" value={id.phone} onChange={(v) => setId("phone", v)} />
          <Text label="Idioma del CV" value={id.cv_language} onChange={(v) => setId("cv_language", v)} placeholder="English" />
          <Text label="LinkedIn" value={id.linkedin} onChange={(v) => setId("linkedin", v)} />
          <Text label="GitHub" value={id.github} onChange={(v) => setId("github", v)} />
          <Text label="Web / portafolio" value={id.website} onChange={(v) => setId("website", v)} />
        </div>
        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          <Text label="Situación actual y qué buscas" value={id.status} onChange={(v) => setId("status", v)} />
          <Text label="Titular de LinkedIn" value={id.linkedin_headline} onChange={(v) => setId("linkedin_headline", v)} />
        </div>
      </Card>

      <Card title="Resumen profesional" open>
        <Area value={p.summary} onChange={(v) => up("summary", v)} rows={4} placeholder="2-4 frases: quién eres, en qué destacas, logros clave." />
      </Card>

      <Card title="Experiencia" count={p.experience.length} open>
        <ListEditor
          items={p.experience}
          onChange={(v) => up("experience", v)}
          blank={{ title: "", company: "", location: "", start: "", end: "Present", note: "", bullets: [] }}
          addLabel="Añadir experiencia"
          head={(e) => `${e.title || "Puesto"} · ${e.company || "Empresa"}`}
          render={(e, set) => (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <Text label="Puesto" value={e.title} onChange={(v) => set({ ...e, title: v })} />
                <Text label="Empresa" value={e.company} onChange={(v) => set({ ...e, company: v })} />
                <Text label="Ubicación" value={e.location} onChange={(v) => set({ ...e, location: v })} />
                <Text label="Inicio" value={e.start} onChange={(v) => set({ ...e, start: v })} placeholder="Oct 2026" />
                <Text label="Fin" value={e.end} onChange={(v) => set({ ...e, end: v })} placeholder="Present" />
                <Text label="Nota" value={e.note} onChange={(v) => set({ ...e, note: v })} placeholder="Part-time" />
              </div>
              <Lines label="Logros (uno por línea)" value={e.bullets} onChange={(v) => set({ ...e, bullets: v })} rows={5} />
            </>
          )}
        />
      </Card>

      <Card title="Proyectos" count={p.projects.length}>
        <ListEditor
          items={p.projects}
          onChange={(v) => up("projects", v)}
          blank={{ name: "", stack: "", description: "", url: "" }}
          addLabel="Añadir proyecto"
          head={(x) => x.name || "Proyecto"}
          render={(x, set) => (
            <div className="grid gap-3 sm:grid-cols-3">
              <Text label="Nombre" value={x.name} onChange={(v) => set({ ...x, name: v })} />
              <Text label="Stack" value={x.stack} onChange={(v) => set({ ...x, stack: v })} />
              <Text label="URL" value={x.url} onChange={(v) => set({ ...x, url: v })} />
              <div className="sm:col-span-3"><Area label="Descripción" value={x.description} onChange={(v) => set({ ...x, description: v })} rows={2} /></div>
            </div>
          )}
        />
      </Card>

      <Card title="Competencias" count={p.competencies.length}>
        <ListEditor
          items={p.competencies}
          onChange={(v) => up("competencies", v)}
          blank={{ category: "", items: "" }}
          addLabel="Añadir categoría"
          head={(c) => c.category || "Categoría"}
          render={(c, set) => (
            <div className="grid gap-3 sm:grid-cols-[14rem_1fr]">
              <Text label="Categoría" value={c.category} onChange={(v) => set({ ...c, category: v })} />
              <Text label="Habilidades (separadas por comas)" value={c.items} onChange={(v) => set({ ...c, items: v })} />
            </div>
          )}
        />
      </Card>

      <Card title="Formación" count={p.education.length}>
        <ListEditor
          items={p.education}
          onChange={(v) => up("education", v)}
          blank={{ degree: "", institution: "", location: "", start: "", end: "", details: "" }}
          addLabel="Añadir formación"
          head={(e) => `${e.degree || "Título"} · ${e.institution || "Institución"}`}
          render={(e, set) => (
            <div className="grid gap-3 sm:grid-cols-3">
              <Text label="Título" value={e.degree} onChange={(v) => set({ ...e, degree: v })} />
              <Text label="Institución" value={e.institution} onChange={(v) => set({ ...e, institution: v })} />
              <Text label="Ubicación" value={e.location} onChange={(v) => set({ ...e, location: v })} />
              <Text label="Inicio" value={e.start} onChange={(v) => set({ ...e, start: v })} />
              <Text label="Fin" value={e.end} onChange={(v) => set({ ...e, end: v })} />
              <Text label="Detalles" value={e.details} onChange={(v) => set({ ...e, details: v })} />
            </div>
          )}
        />
      </Card>

      <Card title="Idiomas" count={p.languages.length}>
        <ListEditor
          items={p.languages}
          onChange={(v) => up("languages", v)}
          blank={{ language: "", level: "", notes: "" }}
          addLabel="Añadir idioma"
          head={(l) => `${l.language || "Idioma"} · ${l.level || "nivel"}`}
          render={(l, set) => (
            <div className="grid gap-3 sm:grid-cols-3">
              <Text label="Idioma" value={l.language} onChange={(v) => set({ ...l, language: v })} />
              <Text label="Nivel" value={l.level} onChange={(v) => set({ ...l, level: v })} placeholder="Native, C1…" />
              <Text label="Notas" value={l.notes} onChange={(v) => set({ ...l, notes: v })} />
            </div>
          )}
        />
      </Card>

      <Card title="Certificaciones, publicaciones y premios">
        <div className="grid gap-3 lg:grid-cols-3">
          <Lines label="Certificaciones (una por línea)" value={p.certifications} onChange={(v) => up("certifications", v)} />
          <Lines label="Publicaciones" value={p.publications} onChange={(v) => up("publications", v)} />
          <Lines label="Premios" value={p.awards} onChange={(v) => up("awards", v)} />
        </div>
        <div className="mt-3"><Text label="Referencias" value={p.references} onChange={(v) => up("references", v)} /></div>
      </Card>

      <Card title="Preferencias, condiciones y otros datos" count={p.sections.length}>
        <p className="muted mb-3 text-xs">
          Todo lo que no encaja arriba: condiciones de búsqueda, salario, disponibilidad, datos para formularios, deal-breakers… Los agentes lo leen al evaluar ofertas y rellenar formularios.
        </p>
        <ListEditor
          items={p.sections}
          onChange={(v) => up("sections", v)}
          blank={{ title: "", body: "", in_claude_md: false }}
          addLabel="Añadir sección"
          head={(s) => s.title || "Sección"}
          render={(s, set) => (
            <>
              <Text label="Título" value={s.title} onChange={(v) => set({ ...s, title: v })} />
              <Area label="Contenido (Markdown)" value={s.body} onChange={(v) => set({ ...s, body: v })} rows={6} />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={s.in_claude_md} onChange={(e) => set({ ...s, in_claude_md: e.target.checked })} />
                También en CLAUDE.md (lo leen todos los workflows: preferencias, deal-breakers, sectores objetivo)
              </label>
            </>
          )}
        />
      </Card>
    </div>
  );
}

// --- building blocks ---

function Card({ title, count, open, children }: { title: string; count?: number; open?: boolean; children: ReactNode }) {
  return (
    <details className="card group" open={open}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 select-none">
        <h3 className="flex items-center gap-2 font-semibold">
          {title}
          {count != null && <span className="badge bg-slate-100 tabular-nums text-slate-600 dark:bg-slate-800 dark:text-slate-300">{count}</span>}
        </h3>
        <span className="text-slate-400 transition-transform group-open:rotate-180">▾</span>
      </summary>
      <div className="mt-4">{children}</div>
    </details>
  );
}

function Text({ label, value, onChange, placeholder }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  return (
    <div>
      <label className="label">{label}</label>
      <input className="input" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

function Area({ label, value, onChange, rows = 3, placeholder }: { label?: string; value: string; onChange: (v: string) => void; rows?: number; placeholder?: string }) {
  return (
    <div>
      {label && <label className="label">{label}</label>}
      <textarea className="input leading-relaxed" rows={rows} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

/** One item per line; blank lines are dropped on blur, not while typing. */
function Lines({ label, value, onChange, rows = 3 }: { label: string; value: string[]; onChange: (v: string[]) => void; rows?: number }) {
  const [text, setText] = useState(value.join("\n"));
  useEffect(() => {
    if (text.split("\n").map((s) => s.trim()).filter(Boolean).join("\n") !== value.join("\n")) setText(value.join("\n"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return (
    <div className="mt-3 first:mt-0">
      <label className="label">{label}</label>
      <textarea
        className="input leading-relaxed"
        rows={rows}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          onChange(e.target.value.split("\n").map((s) => s.trim()).filter(Boolean));
        }}
      />
    </div>
  );
}

function ListEditor<T>({ items, onChange, blank, addLabel, head, render }: {
  items: T[];
  onChange: (v: T[]) => void;
  blank: T;
  addLabel: string;
  head: (item: T) => string;
  render: (item: T, set: (item: T) => void) => ReactNode;
}) {
  const set = (i: number, item: T) => onChange(items.map((x, j) => (j === i ? item : x)));
  const move = (i: number, d: number) => {
    const next = [...items];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    onChange(next);
  };
  return (
    <div className="space-y-3">
      {items.map((item, i) => (
        <div key={i} className="space-y-3 rounded-xl border border-slate-200/80 p-3 dark:border-slate-800">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-sm font-medium text-slate-600 dark:text-slate-300">{head(item)}</span>
            <div className="flex shrink-0 gap-1">
              <button type="button" className="btn-ghost !h-7 !px-2" title="Subir" disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
              <button type="button" className="btn-ghost !h-7 !px-2" title="Bajar" disabled={i === items.length - 1} onClick={() => move(i, 1)}>↓</button>
              <button type="button" className="btn-ghost !h-7 !px-2 hover:!text-red-600" title="Quitar" onClick={() => onChange(items.filter((_, j) => j !== i))}>✕</button>
            </div>
          </div>
          {render(item, (x) => set(i, x))}
        </div>
      ))}
      <button type="button" className="btn-ghost w-full border-dashed" onClick={() => onChange([...items, structuredClone(blank)])}>+ {addLabel}</button>
    </div>
  );
}

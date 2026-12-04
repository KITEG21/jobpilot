import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type CustomSource, type SourceKind } from "../lib/api";
import { ErrorBox, Modal } from "./ui";

interface Preset {
  slug: string;
  name: string;
  kind: SourceKind;
  notes: string;
  config: Record<string, unknown>;
  installed: boolean;
}

interface TestResult {
  count: number;
  items: { title: string; company: string; url: string; location: string | null; posted_date: string | null }[];
  errors: string[];
}

const KIND_LABEL: Record<SourceKind, string> = {
  json: "API JSON",
  rss: "RSS / Atom",
  html: "Página HTML",
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  workable: "Workable",
};
const ATS: SourceKind[] = ["greenhouse", "lever", "ashby", "workable"];
const FIELDS = ["title", "company", "url", "location", "posted_date", "description", "remote"] as const;

type Draft = Omit<CustomSource, "id" | "last_run_at" | "last_count" | "last_error">;

const EMPTY: Draft = { slug: "", name: "", kind: "json", config: { url: "", items: "", fields: {} }, notes: "", enabled: true };

export function SourcesSection() {
  const qc = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get<CustomSource[]>("/sources") });
  const presets = useQuery({ queryKey: ["source-presets"], queryFn: () => api.get<Preset[]>("/sources/presets") });
  const [editing, setEditing] = useState<{ id?: number; draft: Draft } | null>(null);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["sources"] });
    qc.invalidateQueries({ queryKey: ["source-presets"] });
  };
  const addPreset = useMutation({
    mutationFn: (p: Preset) => api.post("/sources", { slug: p.slug, name: p.name, kind: p.kind, config: p.config, notes: p.notes }),
    onSuccess: invalidate,
  });
  const toggle = useMutation({
    mutationFn: (s: CustomSource) => api.put(`/sources/${s.id}`, { ...s, enabled: !s.enabled }),
    onSuccess: invalidate,
  });
  const remove = useMutation({ mutationFn: (id: number) => api.del(`/sources/${id}`), onSuccess: invalidate });

  return (
    <section className="mt-10">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Fuentes sin código</h2>
          <p className="muted">
            APIs JSON, feeds RSS, páginas HTML y bolsas de empresas en Greenhouse, Lever, Ashby o Workable. Las usan tus perfiles de búsqueda igual que los portales.
          </p>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" onClick={() => setEditing({ draft: { ...EMPTY, kind: "greenhouse", config: { companies: [] } } })}>
            Bolsa de empresas
          </button>
          <button className="btn-primary" onClick={() => setEditing({ draft: { ...EMPTY } })}>Fuente personalizada</button>
        </div>
      </div>
      <ErrorBox error={sources.error || addPreset.error || toggle.error || remove.error} />

      {!!presets.data?.some((p) => !p.installed) && (
        <div className="card mb-4">
          <h3 className="mb-2 text-sm font-semibold">Fuentes listas para añadir</h3>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {presets.data.filter((p) => !p.installed).map((p) => (
              <div key={p.slug} className="flex items-start justify-between gap-2 rounded-xl border border-slate-200 p-3 dark:border-slate-800">
                <div className="min-w-0">
                  <div className="text-sm font-medium">{p.name}</div>
                  <div className="muted text-xs">{p.notes}</div>
                </div>
                <button className="btn-ghost shrink-0 !py-0.5" disabled={addPreset.isPending} onClick={() => addPreset.mutate(p)}>Añadir</button>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {sources.data?.map((s) => (
          <div key={s.id} className={`card space-y-2 ${s.enabled ? "" : "opacity-70"}`}>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <h3 className="font-semibold">{s.name}</h3>
                <p className="muted truncate">
                  {KIND_LABEL[s.kind]} · <code>{s.slug}</code>
                  {ATS.includes(s.kind) ? ` · ${(s.config.companies as { slug: string }[] | undefined)?.length ?? 0} empresas` : ""}
                </p>
              </div>
              <label className="flex shrink-0 items-center gap-2 text-sm">
                <input type="checkbox" checked={s.enabled} onChange={() => toggle.mutate(s)} /> {s.enabled ? "Activa" : "Inactiva"}
              </label>
            </div>
            {s.notes && <p className="text-sm text-slate-600 dark:text-slate-400">{s.notes}</p>}
            {s.last_run_at && (
              <p className={`text-xs ${s.last_error ? "text-amber-700 dark:text-amber-400" : "muted"}`}>
                Última ejecución: {new Date(s.last_run_at).toLocaleString()} · {s.last_count ?? 0} resultados
                {s.last_error ? ` · ${s.last_error}` : ""}
              </p>
            )}
            <div className="flex gap-2">
              <button className="btn-ghost" onClick={() => setEditing({ id: s.id, draft: { ...s } })}>Editar y probar</button>
              <button className="btn-danger" onClick={() => confirm(`¿Eliminar «${s.name}»? Las ofertas ya guardadas no se borran.`) && remove.mutate(s.id)}>
                Eliminar
              </button>
            </div>
          </div>
        ))}
      </div>
      {editing && <SourceForm id={editing.id} initial={editing.draft} onClose={() => setEditing(null)} />}
    </section>
  );
}

function SourceForm({ id, initial, onClose }: { id?: number; initial: Draft; onClose: () => void }) {
  const qc = useQueryClient();
  const [d, setD] = useState<Draft>(initial);
  const [queries, setQueries] = useState(".NET, backend");
  const [detectUrl, setDetectUrl] = useState("");
  const isAts = ATS.includes(d.kind);
  const cfg = d.config as Record<string, unknown>;
  const fields = (cfg.fields as Record<string, string>) ?? {};
  const companies = (cfg.companies as { slug: string; name?: string }[]) ?? [];

  const setCfg = (k: string, v: unknown) => setD((prev) => ({ ...prev, config: { ...prev.config, [k]: v } }));
  const setField = (k: string, v: string) => {
    const next = { ...fields };
    if (v) next[k] = v;
    else delete next[k];
    setCfg("fields", next);
  };
  const setKind = (kind: SourceKind) =>
    setD((prev) => ({
      ...prev,
      kind,
      config: ATS.includes(kind) ? { companies: (prev.config.companies as unknown[]) ?? [] } : { url: "", items: "", fields: {}, ...(ATS.includes(prev.kind) ? {} : prev.config) },
    }));

  const save = useMutation({
    mutationFn: () => (id ? api.put(`/sources/${id}`, d) : api.post("/sources", d)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["source-presets"] });
      onClose();
    },
  });
  const test = useMutation({
    mutationFn: () =>
      api.post<TestResult>("/sources/test", { kind: d.kind, config: d.config, queries: queries.split(",").map((q) => q.trim()).filter(Boolean) }),
  });
  const detect = useMutation({
    mutationFn: () => api.post<{ kind: SourceKind; slug: string }>("/sources/detect", { url: detectUrl }),
    onSuccess: (r) => {
      setD((prev) => {
        const sameKind = prev.kind === r.kind;
        const list = sameKind ? ((prev.config.companies as { slug: string }[]) ?? []) : [];
        return {
          ...prev,
          kind: r.kind,
          slug: prev.slug || `${r.kind}-companies`,
          name: prev.name || `Empresas en ${KIND_LABEL[r.kind]}`,
          config: { companies: list.some((c) => c.slug === r.slug) ? list : [...list, { slug: r.slug }] },
        };
      });
      setDetectUrl("");
    },
  });

  return (
    <Modal title={id ? `Editar «${initial.name}»` : "Nueva fuente"} onClose={onClose} wide>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <div>
          <label className="label">Nombre</label>
          <input className="input" required value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} />
        </div>
        <div>
          <label className="label">Identificador (se guarda como «portal» en seen_jobs.json)</label>
          <input className="input font-mono" required pattern="[a-z0-9][a-z0-9\-]{1,58}" value={d.slug} onChange={(e) => setD({ ...d, slug: e.target.value.toLowerCase() })} />
        </div>
        <div>
          <label className="label">Tipo</label>
          <select className="input" value={d.kind} onChange={(e) => setKind(e.target.value as SourceKind)}>
            {(Object.keys(KIND_LABEL) as SourceKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select>
        </div>
        <div>
          <label className="label">Notas</label>
          <input className="input" value={d.notes} onChange={(e) => setD({ ...d, notes: e.target.value })} />
        </div>

        {isAts ? (
          <div className="space-y-2 sm:col-span-2">
            <label className="label">Empresas: slug del ATS, una por línea, con «| Nombre» opcional</label>
            <textarea
              className="input min-h-[90px] font-mono"
              defaultValue={companies.map((c) => (c.name ? `${c.slug} | ${c.name}` : c.slug)).join("\n")}
              key={companies.map((c) => c.slug).join()}
              placeholder={"gitlab | GitLab\nstripe"}
              onBlur={(e) =>
                setCfg("companies", e.target.value.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
                  const [slug, name] = l.split("|").map((x) => x.trim());
                  return name ? { slug, name } : { slug };
                }))
              }
            />
            <div className="flex gap-2">
              <input className="input" value={detectUrl} placeholder="Pega la URL de una oferta o bolsa (boards.greenhouse.io/acme…)" onChange={(e) => setDetectUrl(e.target.value)} />
              <button type="button" className="btn-ghost shrink-0" disabled={!detectUrl || detect.isPending} onClick={() => detect.mutate()}>Detectar</button>
            </div>
            <ErrorBox error={detect.error} />
          </div>
        ) : (
          <>
            <div className="sm:col-span-2">
              <label className="label">URL; {"{query}"} y {"{location}"} se sustituyen. Sin {"{query}"} se lee una vez y se filtra por título.</label>
              <input className="input font-mono" required value={(cfg.url as string) ?? ""} onChange={(e) => setCfg("url", e.target.value)} />
            </div>
            {d.kind !== "rss" && (
              <div>
                <label className="label">{d.kind === "html" ? "Selector CSS de cada oferta" : "Ruta a la lista (vacío = raíz)"}</label>
                <input className="input font-mono" value={(cfg.items as string) ?? ""} placeholder={d.kind === "html" ? "div.job-card" : "jobs"} onChange={(e) => setCfg("items", e.target.value)} />
              </div>
            )}
            <div>
              <label className="label">Regex del título (grupos company / title)</label>
              <input className="input font-mono" value={(cfg.title_regex as string) ?? ""} placeholder="^(?P<company>[^:]+):\s*(?P<title>.+)$" onChange={(e) => setCfg("title_regex", e.target.value || undefined)} />
            </div>
            <div className="sm:col-span-2">
              <label className="label">
                Campos: {d.kind === "html" ? "selector CSS o «selector@atributo»" : d.kind === "rss" ? "nombre de la etiqueta del item" : "ruta con puntos"}
              </label>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {FIELDS.map((f) => (
                  <div key={f}>
                    <span className="text-xs text-slate-500">{f}</span>
                    <input className="input font-mono" value={fields[f] ?? ""} onChange={(e) => setField(f, e.target.value)} />
                  </div>
                ))}
              </div>
            </div>
          </>
        )}

        <div className="space-y-2 rounded-xl bg-slate-100 p-3 sm:col-span-2 dark:bg-slate-800/60">
          <div className="flex gap-2">
            <input className="input" value={queries} onChange={(e) => setQueries(e.target.value)} placeholder="queries de prueba, separadas por comas" />
            <button type="button" className="btn-ghost shrink-0" disabled={test.isPending} onClick={() => test.mutate()}>
              {test.isPending ? "Probando…" : "Probar"}
            </button>
          </div>
          <ErrorBox error={test.error} />
          {test.data && (
            <div className="text-sm">
              <p className="mb-1 font-medium">{test.data.count} ofertas{test.data.errors.length ? ` · ${test.data.errors.length} errores` : ""}</p>
              {test.data.errors.map((e, i) => <p key={i} className="text-xs text-red-600 dark:text-red-400">{e}</p>)}
              <ul className="max-h-60 space-y-1 overflow-y-auto">
                {test.data.items.map((j, i) => (
                  <li key={i}>
                    <a href={j.url} target="_blank" rel="noreferrer" className="font-medium hover:underline">{j.title}</a>{" "}
                    <span className="muted">· {j.company} · {j.location ?? "—"} · {j.posted_date ?? "sin fecha"}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="sm:col-span-2"><ErrorBox error={save.error} /></div>
        <div className="flex justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancelar</button>
          <button className="btn-primary" disabled={save.isPending}>Guardar</button>
        </div>
      </form>
    </Modal>
  );
}

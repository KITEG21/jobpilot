import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { RunLog } from "../../components/RunLog";
import { IconUpload } from "../../components/icons";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { EMPTY_PROFILE, when, type Profile, type ProfileResponse } from "./types";

const DRIFT_LABEL: Record<string, string> = { profile_md: "01-candidate-profile.md", claude: "CLAUDE.md", cv: "the master CV" };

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
      <TruthCard
        exists={st.exists || !!draft}
        appliedAt={st.applied_at}
        pending={st.exists && !dirty && (st.dirty || !st.applied_at)}
        busy={busy}
        onApply={() => apply.mutate()}
      />

      {!!st.drift.length && (
        <Banner tone="amber" action={<button className="btn-primary" disabled={busy} onClick={() => generate.mutate(false)}>Merge into profile</button>}>
          Agents added or changed data in {st.drift.map((d) => DRIFT_LABEL[d] ?? d).join(", ")} since the last time. Merge it so your profile stays the source of truth.
        </Banner>
      )}

      <SourcesCard
        hasProfile={st.exists}
        busy={busy}
        onGenerate={() => (!st.exists || confirm("The profile will be rebuilt from your sources. What you edited is used as a base and a copy is kept. Continue?")) && generate.mutate(true)}
      />

      {runId && (
        <div className="card">
          <RunLog runId={runId.id} compact onEnd={onRunEnd} />
        </div>
      )}
      <ErrorBox error={generate.error || apply.error || save.error} />

      {!st.exists && !draft && !busy && (
        <div className="card flex flex-col items-center gap-3 py-10 text-center">
          <p className="max-w-lg text-sm text-slate-600 dark:text-slate-400">
            Generate your profile from your sources, or start an empty one and fill it in by hand. It will be the source of truth: your CV, LinkedIn and portfolio are aligned with it.
          </p>
          <button className="btn-ghost" onClick={() => setDraft(structuredClone(EMPTY_PROFILE))}>Start empty</button>
        </div>
      )}

      {draft && <Editor value={draft} onChange={setDraft} />}

      {dirty && (
        <div className="fixed right-4 bottom-4 left-4 z-30 mx-auto flex max-w-3xl animate-pop-in items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white/95 px-4 py-3 shadow-lift backdrop-blur md:left-[calc(var(--sidebar-w)+1rem)] dark:border-slate-700 dark:bg-slate-900/95">
          <span className="text-sm font-medium">Unsaved changes</span>
          <div className="flex gap-2">
            <button className="btn-ghost" onClick={() => setDraft(saved ? structuredClone(saved) : null)}>Discard</button>
            <button className="btn-ghost" disabled={save.isPending} onClick={() => save.mutate(draft!)}>Save</button>
            <button className="btn-primary" disabled={busy} onClick={() => apply.mutate()}>Save and apply</button>
          </div>
        </div>
      )}
    </div>
  );
}

const FEEDS = ["Master CV", "LinkedIn", "GitHub", "Portfolio", "/apply and forms", "Job ranking"];

/** States what this page is: the one place facts live, and what reads them. */
function TruthCard({ exists, appliedAt, pending, busy, onApply }: { exists: boolean; appliedAt: string | null; pending: boolean; busy: boolean; onApply: () => void }) {
  return (
    <div className="card relative overflow-hidden border-indigo-200/80 dark:border-indigo-500/30">
      <div aria-hidden="true" className="pointer-events-none absolute -top-24 -right-24 size-64 rounded-full bg-indigo-500/10 blur-3xl" />
      <div className="relative flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold tracking-tight">Master profile</h2>
            <span className="badge bg-indigo-100 text-indigo-800 dark:bg-indigo-500/20 dark:text-indigo-200">Source of truth</span>
          </div>
          <p className="muted mt-1 leading-relaxed">
            Every fact about you lives here, once. Edit it here and apply: your CV, LinkedIn, GitHub, portfolio and the agents are rebuilt from it, never the other way round.
          </p>
        </div>
        {exists && (
          pending ? (
            <div className="flex flex-col items-end gap-1.5">
              <span className="badge bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300">
                <span className="size-1.5 rounded-full bg-current" />
                {appliedAt ? "Saved changes not applied" : "Not applied yet"}
              </span>
              <button className="btn-primary" disabled={busy} onClick={onApply}>Apply to the engine</button>
            </div>
          ) : appliedAt ? (
            <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" title={`Applied on ${when(appliedAt)}`}>
              <span className="size-1.5 rounded-full bg-current" />
              In sync · applied {when(appliedAt)}
            </span>
          ) : null
        )}
      </div>
      <div className="relative mt-4 flex flex-wrap items-center gap-1.5 text-xs">
        <span className="mr-1 font-medium text-slate-500 dark:text-slate-400">Feeds →</span>
        {FEEDS.map((f) => (
          <span key={f} className="rounded-full border border-slate-200 bg-white/70 px-2.5 py-0.5 text-slate-600 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-300">{f}</span>
        ))}
      </div>
      {pending && (
        <p className="muted relative mt-3 text-xs">
          Applying regenerates 01-candidate-profile.md, CLAUDE.md's section and the master CV (with a backup), and compiles the PDF.
        </p>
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
      if (!res.ok) throw new Error((await res.json()).detail ?? "Upload failed");
      return (await res.json()) as { path: string };
    },
    onSuccess: (r) => setInputs((prev) => (prev ? { ...prev, linkedin_file: r.path } : prev)),
  });
  if (!inputs || !data.data) return <ErrorBox error={data.error} />;
  const set = (k: keyof Inputs, v: string) => setInputs({ ...inputs, [k]: v || null });
  const docs = data.data.documents;
  const summary = [inputs.cv_file && "CV", inputs.linkedin_file && "LinkedIn", inputs.github && "GitHub", inputs.portfolio && "portfolio"].filter(Boolean).join(" · ");

  return (
    <div className="space-y-3 rounded-2xl border border-dashed border-slate-300 p-4 dark:border-slate-700">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-slate-100 text-lg text-slate-500 dark:bg-slate-800 dark:text-slate-400">
            <IconUpload />
          </span>
          <div className="min-w-0">
            <h2 className="font-semibold">Import from existing material</h2>
            <p className="muted">
              {summary ? `Reads ${summary} to build or refresh this profile.` : "Point at a CV file, a LinkedIn export, GitHub or your site to build this profile."} Only an input: after
              importing, edit the profile below.
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Choose files"}</button>
          <button className="btn-primary" disabled={busy || saveInputs.isPending} onClick={() => saveInputs.mutateAsync(inputs).then(onGenerate)}>
            {hasProfile ? "Re-import" : "Build my profile"}
          </button>
        </div>
      </div>
      {open && (
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label className="label">An existing CV file (PDF, .tex, .docx)</label>
            <select className="input" value={inputs.cv_file ?? ""} onChange={(e) => set("cv_file", e.target.value)}>
              <option value="">— none —</option>
              {docs.cv.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          <div>
            <label className="label">LinkedIn (exported PDF: Profile → More → Save to PDF)</label>
            <div className="flex gap-2">
              <select className="input" value={inputs.linkedin_file ?? ""} onChange={(e) => set("linkedin_file", e.target.value)}>
                <option value="">— none —</option>
                {docs.linkedin.map((d) => <option key={d} value={d}>{d}</option>)}
                {inputs.linkedin_file && !docs.linkedin.includes(inputs.linkedin_file) && <option value={inputs.linkedin_file}>{inputs.linkedin_file}</option>}
              </select>
              <label className="btn-ghost shrink-0 cursor-pointer">
                Upload
                <input type="file" accept="application/pdf" className="hidden" onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
              </label>
            </div>
          </div>
          <div>
            <label className="label">GitHub (username or URL)</label>
            <input className="input" value={inputs.github ?? ""} onChange={(e) => set("github", e.target.value)} />
          </div>
          <div>
            <label className="label">Portfolio (URL)</label>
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
      <Card title="Identity and contact" open>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Text label="Full name" value={id.full_name} onChange={(v) => setId("full_name", v)} />
          <Text label="First name (on the CV)" value={id.first_name} onChange={(v) => setId("first_name", v)} />
          <Text label="Last name (on the CV)" value={id.last_name} onChange={(v) => setId("last_name", v)} />
          <Text label="CV headline" value={id.headline} onChange={(v) => setId("headline", v)} placeholder="Backend Software Engineer" />
          <Text label="Location" value={id.location} onChange={(v) => setId("location", v)} placeholder="City, Country" />
          <Text label="Location conditions" value={id.location_note} onChange={(v) => setId("location_note", v)} placeholder="remote; on-site only in…" />
          <Text label="Email" value={id.email} onChange={(v) => setId("email", v)} />
          <Text label="Phone" value={id.phone} onChange={(v) => setId("phone", v)} />
          <Text label="CV language" value={id.cv_language} onChange={(v) => setId("cv_language", v)} placeholder="English" />
          <Text label="LinkedIn" value={id.linkedin} onChange={(v) => setId("linkedin", v)} />
          <Text label="GitHub" value={id.github} onChange={(v) => setId("github", v)} />
          <Text label="Website / portfolio" value={id.website} onChange={(v) => setId("website", v)} />
        </div>
        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          <Text label="Current situation and what you are looking for" value={id.status} onChange={(v) => setId("status", v)} />
          <Text label="LinkedIn headline" value={id.linkedin_headline} onChange={(v) => setId("linkedin_headline", v)} />
        </div>
      </Card>

      <Card title="Professional summary" open>
        <Area value={p.summary} onChange={(v) => up("summary", v)} rows={4} placeholder="2-4 sentences: who you are, what you excel at, key achievements." />
      </Card>

      <Card title="Experience" count={p.experience.length} open>
        <ListEditor
          items={p.experience}
          onChange={(v) => up("experience", v)}
          blank={{ title: "", company: "", location: "", start: "", end: "Present", note: "", bullets: [] }}
          addLabel="Add experience"
          head={(e) => `${e.title || "Role"} · ${e.company || "Company"}`}
          render={(e, set) => (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <Text label="Role" value={e.title} onChange={(v) => set({ ...e, title: v })} />
                <Text label="Company" value={e.company} onChange={(v) => set({ ...e, company: v })} />
                <Text label="Location" value={e.location} onChange={(v) => set({ ...e, location: v })} />
                <Text label="Start" value={e.start} onChange={(v) => set({ ...e, start: v })} placeholder="Oct 2026" />
                <Text label="End" value={e.end} onChange={(v) => set({ ...e, end: v })} placeholder="Present" />
                <Text label="Note" value={e.note} onChange={(v) => set({ ...e, note: v })} placeholder="Part-time" />
              </div>
              <Lines label="Achievements (one per line)" value={e.bullets} onChange={(v) => set({ ...e, bullets: v })} rows={5} />
            </>
          )}
        />
      </Card>

      <Card title="Projects" count={p.projects.length}>
        <ListEditor
          items={p.projects}
          onChange={(v) => up("projects", v)}
          blank={{ name: "", stack: "", description: "", url: "" }}
          addLabel="Add project"
          head={(x) => x.name || "Project"}
          render={(x, set) => (
            <div className="grid gap-3 sm:grid-cols-3">
              <Text label="Name" value={x.name} onChange={(v) => set({ ...x, name: v })} />
              <Text label="Stack" value={x.stack} onChange={(v) => set({ ...x, stack: v })} />
              <Text label="URL" value={x.url} onChange={(v) => set({ ...x, url: v })} />
              <div className="sm:col-span-3"><Area label="Description" value={x.description} onChange={(v) => set({ ...x, description: v })} rows={2} /></div>
            </div>
          )}
        />
      </Card>

      <Card title="Skills" count={p.competencies.length}>
        <ListEditor
          items={p.competencies}
          onChange={(v) => up("competencies", v)}
          blank={{ category: "", items: "" }}
          addLabel="Add category"
          head={(c) => c.category || "Category"}
          render={(c, set) => (
            <div className="grid gap-3 sm:grid-cols-[14rem_1fr]">
              <Text label="Category" value={c.category} onChange={(v) => set({ ...c, category: v })} />
              <Text label="Skills (comma-separated)" value={c.items} onChange={(v) => set({ ...c, items: v })} />
            </div>
          )}
        />
      </Card>

      <Card title="Education" count={p.education.length}>
        <ListEditor
          items={p.education}
          onChange={(v) => up("education", v)}
          blank={{ degree: "", institution: "", location: "", start: "", end: "", details: "" }}
          addLabel="Add education"
          head={(e) => `${e.degree || "Degree"} · ${e.institution || "Institution"}`}
          render={(e, set) => (
            <div className="grid gap-3 sm:grid-cols-3">
              <Text label="Degree" value={e.degree} onChange={(v) => set({ ...e, degree: v })} />
              <Text label="Institution" value={e.institution} onChange={(v) => set({ ...e, institution: v })} />
              <Text label="Location" value={e.location} onChange={(v) => set({ ...e, location: v })} />
              <Text label="Start" value={e.start} onChange={(v) => set({ ...e, start: v })} />
              <Text label="End" value={e.end} onChange={(v) => set({ ...e, end: v })} />
              <Text label="Details" value={e.details} onChange={(v) => set({ ...e, details: v })} />
            </div>
          )}
        />
      </Card>

      <Card title="Languages" count={p.languages.length}>
        <ListEditor
          items={p.languages}
          onChange={(v) => up("languages", v)}
          blank={{ language: "", level: "", notes: "" }}
          addLabel="Add language"
          head={(l) => `${l.language || "Language"} · ${l.level || "level"}`}
          render={(l, set) => (
            <div className="grid gap-3 sm:grid-cols-3">
              <Text label="Language" value={l.language} onChange={(v) => set({ ...l, language: v })} />
              <Text label="Level" value={l.level} onChange={(v) => set({ ...l, level: v })} placeholder="Native, C1…" />
              <Text label="Notes" value={l.notes} onChange={(v) => set({ ...l, notes: v })} />
            </div>
          )}
        />
      </Card>

      <Card title="Certifications, publications and awards">
        <div className="grid gap-3 lg:grid-cols-3">
          <Lines label="Certifications (one per line)" value={p.certifications} onChange={(v) => up("certifications", v)} />
          <Lines label="Publications" value={p.publications} onChange={(v) => up("publications", v)} />
          <Lines label="Awards" value={p.awards} onChange={(v) => up("awards", v)} />
        </div>
        <div className="mt-3"><Text label="References" value={p.references} onChange={(v) => up("references", v)} /></div>
      </Card>

      <Card title="Preferences, conditions and other data" count={p.sections.length}>
        <p className="muted mb-3 text-xs">
          Everything that does not fit above: search conditions, salary, availability, data for forms, deal-breakers… Agents read it when evaluating postings and filling in forms.
        </p>
        <ListEditor
          items={p.sections}
          onChange={(v) => up("sections", v)}
          blank={{ title: "", body: "", in_claude_md: false }}
          addLabel="Add section"
          head={(s) => s.title || "Section"}
          render={(s, set) => (
            <>
              <Text label="Title" value={s.title} onChange={(v) => set({ ...s, title: v })} />
              <Area label="Content (Markdown)" value={s.body} onChange={(v) => set({ ...s, body: v })} rows={6} />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={s.in_claude_md} onChange={(e) => set({ ...s, in_claude_md: e.target.checked })} />
                Also in CLAUDE.md (read by every workflow: preferences, deal-breakers, target sectors)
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
  // Items start collapsed to their one-line heading; a freshly added one opens for editing.
  const [added, setAdded] = useState<number | null>(null);
  // Buttons live in the <summary>: keep their clicks from toggling the item.
  const act = (fn: () => void) => (e: MouseEvent) => {
    e.preventDefault();
    fn();
  };
  return (
    <div className="space-y-2">
      {items.map((item, i) => (
        <details key={i} open={added === i} className="group/item rounded-xl border border-slate-200/80 transition-colors open:bg-slate-50/50 dark:border-slate-800 dark:open:bg-slate-800/20">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2.5 select-none">
            <span className="flex min-w-0 items-center gap-2">
              <span aria-hidden="true" className="text-xs text-slate-400 transition-transform group-open/item:rotate-90">▶</span>
              <span className="truncate text-sm font-medium text-slate-700 dark:text-slate-200">{head(item)}</span>
            </span>
            <span className="flex shrink-0 gap-1">
              <button type="button" className="btn-ghost !h-7 !px-2" title="Move up" aria-label="Move up" disabled={i === 0} onClick={act(() => move(i, -1))}>↑</button>
              <button type="button" className="btn-ghost !h-7 !px-2" title="Move down" aria-label="Move down" disabled={i === items.length - 1} onClick={act(() => move(i, 1))}>↓</button>
              <button type="button" className="btn-ghost !h-7 !px-2 hover:!text-red-600" title="Remove" aria-label="Remove" onClick={act(() => onChange(items.filter((_, j) => j !== i)))}>✕</button>
            </span>
          </summary>
          <div className="space-y-3 border-t border-slate-200/80 p-3 dark:border-slate-800">{render(item, (x) => set(i, x))}</div>
        </details>
      ))}
      <button
        type="button"
        className="btn-ghost w-full border-dashed"
        onClick={() => {
          setAdded(items.length);
          onChange([...items, structuredClone(blank)]);
        }}
      >
        + {addLabel}
      </button>
    </div>
  );
}

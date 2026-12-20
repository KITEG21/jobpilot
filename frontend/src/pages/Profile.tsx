import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { CvTab, LinkedInTab, PortfolioTab } from "./profile/Channels";
import { GitHubTab } from "./profile/GitHubTab";
import { ProfileEditor } from "./profile/ProfileEditor";
import type { ProfileResponse } from "./profile/types";
import { VacanciesTab } from "./profile/Vacancies";
import { useEffect, useState, type ComponentType, type ReactNode, type SVGProps } from "react";
import {
  IconArrowRight,
  IconClipboardCheck,
  IconCode,
  IconDatabase,
  IconFileText,
  IconGlobe,
  IconTarget,
  IconUsers,
} from "../components/icons";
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

const CHANNEL_LABEL: Record<string, string> = { cv: "CV", linkedin: "LinkedIn", github: "GitHub", portfolio: "Portfolio" };
const DRAFT_LABEL: Record<string, string> = {
  linkedin_headline: "LinkedIn headline",
  linkedin_about: "LinkedIn \"About\"",
  github_bio: "GitHub bio",
  github_profile_readme: "GitHub profile README",
  cv_summary: "CV summary",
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
      if (!res.ok) throw new Error((await res.json()).detail ?? "Upload failed");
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
        <p className="muted max-w-3xl">Audits your CV, LinkedIn, GitHub and portfolio against your search profiles. Suggestions only use facts from your sources; nothing is written without your confirmation.</p>
        {command.data?.available && !command.data.installed ? (
            <button className="btn-ghost" disabled={install.isPending} onClick={() => install.mutate()} title="Copies .claude/commands/audit-profile.md to the workspace">
              Install /audit-profile in the workspace
            </button>
          ) : command.data?.installed ? <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">/audit-profile installed</span> : null}
      </div>
      <ErrorBox error={data.error || install.error} />

      {inputs && data.data && (
        <div className="card grid gap-4 md:grid-cols-2">
          <div>
            <label className="label">CV</label>
            <select className="input" value={inputs.cv_file ?? ""} onChange={(e) => set("cv_file", e.target.value)}>
              <option value="">— none —</option>
              {data.data.documents.cv.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          <div>
            <label className="label">LinkedIn (exported PDF: Profile → More → Save to PDF)</label>
            <div className="flex gap-2">
              <select className="input" value={inputs.linkedin_file ?? ""} onChange={(e) => set("linkedin_file", e.target.value)}>
                <option value="">— none —</option>
                {data.data.documents.linkedin.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
              <label className="btn-ghost shrink-0 cursor-pointer">
                Upload PDF
                <input type="file" accept="application/pdf" className="hidden" onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
              </label>
            </div>
            <ErrorBox error={upload.error} />
          </div>
          <div>
            <label className="label">GitHub username</label>
            <input className="input" value={inputs.github ?? ""} onChange={(e) => set("github", e.target.value)} />
          </div>
          <div>
            <label className="label">Portfolio URL</label>
            <input className="input" value={inputs.portfolio ?? ""} onChange={(e) => set("portfolio", e.target.value)} />
          </div>
          <div>
            <label className="label">AI</label>
            <select className="input" value={inputs.provider ?? ""} onChange={(e) => set("provider", e.target.value)}>
              <option value="">As per Settings (profile audit)</option>
              {providers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </div>
          <div className="flex items-end gap-2">
            <button className="btn-ghost" disabled={preview.isPending} onClick={() => preview.mutate()}>
              {preview.isPending ? "Reading…" : "Preview sources"}
            </button>
            <button className="btn-primary" disabled={audit.isPending} onClick={() => audit.mutate()}>Analyze with AI</button>
          </div>
          <div className="md:col-span-2"><ErrorBox error={preview.error || audit.error} /></div>
          {preview.data && (
            <div className="grid gap-3 md:col-span-2 md:grid-cols-2">
              {preview.data.map((c) => (
                <div key={c.channel} className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60">
                  <div className="flex items-center justify-between">
                    <b>{CHANNEL_LABEL[c.channel]}</b>
                    <span className="muted text-xs">{c.available ? `${c.chars} characters` : c.error}</span>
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
            <h2 className="border-b border-slate-200/80 px-4 py-3 text-sm font-semibold dark:border-slate-800">History</h2>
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
              <List title="Strengths" items={channel.strengths} />
              <List title="Issues" items={channel.issues} />
            </div>
            <h3 className="font-semibold">Improvements</h3>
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
          <h3 className="font-semibold">Fit with your search profiles</h3>
          {r.target_fit.map((t) => (
            <div key={t.profile} className="rounded-xl bg-slate-100 p-3 dark:bg-slate-800/60">
              <div className="flex justify-between"><b>{t.profile}</b><span>{t.score}/100</span></div>
              <p className="mt-1">{t.advice}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {t.matched_keywords.map((k) => <span key={k} className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">{k}</span>)}
                {t.missing_keywords.map((k) => <span key={k} className="badge bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300">missing: {k}</span>)}
              </div>
            </div>
          ))}
        </div>
      )}

      {!!r.inconsistencies.length && (
        <div className="card space-y-2 text-sm">
          <h3 className="font-semibold">Inconsistencies between channels</h3>
          {r.inconsistencies.map((x, i) => (
            <div key={i} className="border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
              <span className="muted">{x.channels.map((c) => CHANNEL_LABEL[c] ?? c).join(" ↔ ")}:</span> {x.detail}
              <div className="text-emerald-700 dark:text-emerald-400">→ {x.fix}</div>
            </div>
          ))}
        </div>
      )}

      <div className="card space-y-4 text-sm">
        <h3 className="font-semibold">Ready-to-copy drafts</h3>
        {Object.entries(r.drafts).map(([k, v]) => (
          <div key={k}>
            <div className="label">{DRAFT_LABEL[k] ?? k}</div>
            <Copyable text={v} />
          </div>
        ))}
      </div>

      {!!r.new_facts.length && (
        <div className="card space-y-3 text-sm">
          <h3 className="font-semibold">Facts your profile does not capture</h3>
          <p className="muted">
            Review each one: if it is true, it is added at the end of its section in 01-candidate-profile.md (like /expand, add-only). That way /apply can use it.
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
                  <span className="muted block text-xs">Evidence: {f.evidence}{done ? " · already added" : ""}</span>
                </span>
              </label>
            );
          })}
          <button className="btn-primary" disabled={!chosen.size || apply.isPending} onClick={() => apply.mutate(r.new_facts.filter((_, i) => chosen.has(i)))}>
            Add {chosen.size} to 01-candidate-profile.md
          </button>
          <ErrorBox error={apply.error} />
          {apply.data && <p className="text-emerald-700 dark:text-emerald-400">Added: {apply.data.added.length}{apply.data.skipped_existing.length ? ` · already present: ${apply.data.skipped_existing.length}` : ""}</p>}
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
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

type TabId = "profile" | "cv" | "linkedin" | "github" | "portfolio" | "vacancies" | "audit";
type Tab = { id: TabId; label: string; icon: ComponentType<SVGProps<SVGSVGElement>> };

/** Channels are outputs: each one presents the master profile's facts in its own format. */
const CHANNELS: Tab[] = [
  { id: "cv", label: "CV", icon: IconFileText },
  { id: "linkedin", label: "LinkedIn", icon: IconUsers },
  { id: "github", label: "GitHub", icon: IconCode },
  { id: "portfolio", label: "Portfolio", icon: IconGlobe },
];
const CHECKS: Tab[] = [
  { id: "vacancies", label: "Job fit", icon: IconTarget },
  { id: "audit", label: "Audit", icon: IconClipboardCheck },
];
const TAB_IDS: TabId[] = ["profile", ...CHANNELS.map((t) => t.id), ...CHECKS.map((t) => t.id)];

function SubTab({ tab, active, onSelect, flag }: { tab: Tab; active: boolean; onSelect: () => void; flag?: string }) {
  return (
    <button
      role="tab"
      aria-selected={active}
      onClick={onSelect}
      className={`relative flex shrink-0 items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
        active
          ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-700 dark:text-indigo-200"
          : "text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
      }`}
    >
      <tab.icon className="text-base" />
      {tab.label}
      {flag && <span className="size-1.5 rounded-full bg-amber-500" title={flag} aria-label={flag} />}
    </button>
  );
}

function TabGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="mb-1.5 px-1 text-[0.68rem] font-semibold tracking-wider text-slate-400 uppercase dark:text-slate-500">{label}</div>
      <div className="flex gap-1 overflow-x-auto rounded-xl bg-slate-100 p-1 dark:bg-slate-800/60">{children}</div>
    </div>
  );
}

/** Profile → channels map: the master profile is the one hub, everything else hangs off it. */
function ProfileNav({ tab, select }: { tab: TabId; select: (id: TabId) => void }) {
  const candidate = useQuery({ queryKey: ["candidate"], queryFn: () => api.get<ProfileResponse>("/candidate") });
  const st = candidate.data?.status;
  const master = tab === "profile";
  return (
    <div role="tablist" aria-label="Profile sections" className="mb-8 flex flex-col gap-4 lg:flex-row lg:items-end">
      <button
        role="tab"
        aria-selected={master}
        onClick={() => select("profile")}
        className={`flex items-center gap-3 rounded-2xl border-2 px-4 py-2.5 text-left transition-colors lg:shrink-0 ${
          master
            ? "border-indigo-500 bg-indigo-50 dark:border-indigo-400 dark:bg-indigo-500/10"
            : "border-dashed border-indigo-300 hover:border-solid hover:bg-indigo-50/60 dark:border-indigo-500/40 dark:hover:bg-indigo-500/5"
        }`}
      >
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-linear-to-br from-indigo-500 to-violet-600 text-lg text-white shadow-glow">
          <IconDatabase />
        </span>
        <span className="leading-tight">
          <span className="block text-sm font-semibold text-slate-900 dark:text-white">Master profile</span>
          <span className="block text-xs font-medium text-indigo-600 dark:text-indigo-300">Source of truth</span>
        </span>
      </button>

      <div aria-hidden="true" className="hidden items-center self-center pt-5 text-slate-300 lg:flex dark:text-slate-600">
        <span className="h-px w-6 bg-current" />
        <IconArrowRight className="-ml-1 text-lg" />
      </div>

      <TabGroup label="Channels built from it">
        {CHANNELS.map((t) => (
          <SubTab
            key={t.id}
            tab={t}
            active={tab === t.id}
            onSelect={() => select(t.id)}
            flag={t.id === "cv" && st?.exists && st.dirty ? "Out of date with your profile" : undefined}
          />
        ))}
      </TabGroup>
      <TabGroup label="Check it">
        {CHECKS.map((t) => <SubTab key={t.id} tab={t} active={tab === t.id} onSelect={() => select(t.id)} />)}
      </TabGroup>
    </div>
  );
}

/** Reminder on every channel that facts live in the master profile, not here. */
function DerivedNote({ channel, onEdit }: { channel: string; onEdit: () => void }) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200/80 bg-white/60 px-4 py-2.5 text-sm dark:border-slate-800 dark:bg-slate-900/40">
      <p className="flex items-center gap-2 text-slate-600 dark:text-slate-400">
        <IconDatabase className="shrink-0 text-indigo-500" />
        <span>
          Your {channel} is built from the <b className="font-medium text-slate-900 dark:text-slate-100">master profile</b>. To change a fact (a role, a date, a skill), edit it there; here you only tune how it is presented.
        </span>
      </p>
      <button className="btn-ghost !h-8 text-xs" onClick={onEdit}>Edit master profile</button>
    </div>
  );
}

export default function ProfilePage() {
  const [params, setParams] = useSearchParams();
  const tab = TAB_IDS.find((t) => t === params.get("tab")) ?? "profile";
  const select = (id: TabId) => setParams(id === "profile" ? {} : { tab: id });
  const channel = CHANNELS.find((c) => c.id === tab);
  return (
    <div>
      <PageHeader
        title="My profile"
        subtitle="One master profile holds your facts. The CV, LinkedIn, GitHub and portfolio are built from it, and every workflow reads it."
      />
      <ProfileNav tab={tab} select={select} />
      <div key={tab} role="tabpanel" className="animate-page-in">
        {channel && <DerivedNote channel={channel.label} onEdit={() => select("profile")} />}
        {tab === "profile" && <ProfileEditor />}
        {tab === "cv" && <CvTab />}
        {tab === "linkedin" && <LinkedInTab />}
        {tab === "github" && <GitHubTab />}
        {tab === "portfolio" && <PortfolioTab />}
        {tab === "vacancies" && <VacanciesTab />}
        {tab === "audit" && <AuditTab />}
      </div>
    </div>
  );
}

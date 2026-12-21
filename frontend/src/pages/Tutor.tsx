import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Markdown } from "../components/Markdown";
import { RunLog } from "../components/RunLog";
import { ErrorBox, PageHeader } from "../components/ui";
import { api, type TutorPlan, type TutorPriority, type TutorProject, type TutorSkill, type TutorStatus } from "../lib/api";
import { Chip } from "./profile/CvStudio";

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  at: string;
  model?: string;
}
interface ChatState {
  messages: ChatMessage[];
  suggestions: string[];
}

const PRIORITY: Record<TutorPriority, { label: string; style: string }> = {
  high: { label: "High impact", style: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" },
  medium: { label: "Worth doing", style: "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300" },
  low: { label: "Optional", style: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" },
};
const KIND = { technology: "Technology", pattern: "Pattern", practice: "Practice" };
const LEVEL = { none: "Not in your profile", basic: "Basic level", working: "Working level" };
const STATUS: { value: TutorStatus; label: string }[] = [
  { value: "todo", label: "To do" },
  { value: "doing", label: "In progress" },
  { value: "done", label: "Done" },
];
const STARTERS = [
  "What should I learn first, and why?",
  "Give me a 4-week study plan",
  "Which pattern would make my backend experience stronger?",
  "Review how I would explain my main project in an interview",
];

function List({ title, items, ordered }: { title: string; items: string[]; ordered?: boolean }) {
  if (!items.length) return null;
  const Tag = ordered ? "ol" : "ul";
  return (
    <div>
      <div className="muted mb-1 text-xs font-medium uppercase tracking-wide">{title}</div>
      <Tag className={`space-y-1 pl-5 text-sm ${ordered ? "list-decimal" : "list-disc"}`}>{items.map((i) => <li key={i}>{i}</li>)}</Tag>
    </div>
  );
}

function StatusPicker({ value, disabled, onChange }: { value: TutorStatus; disabled: boolean; onChange: (s: TutorStatus) => void }) {
  return (
    <div className="inline-flex overflow-hidden rounded-lg border border-slate-200 text-xs dark:border-slate-700" role="group" aria-label="Progress">
      {STATUS.map((s) => (
        <button key={s.value} type="button" disabled={disabled} aria-pressed={value === s.value} onClick={() => onChange(s.value)}
          className={`px-2.5 py-1 transition-colors ${value === s.value ? "bg-indigo-600 text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>
          {s.label}
        </button>
      ))}
    </div>
  );
}

function SkillCard({ s, busy, onStatus, onAsk }: { s: TutorSkill; busy: boolean; onStatus: (s: TutorStatus) => void; onAsk: (q: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`space-y-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm dark:border-slate-800 dark:bg-slate-900 ${s.status === "done" ? "opacity-70" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{s.name}</h3>
          <p className="muted text-xs">{KIND[s.kind]} · {LEVEL[s.level_now]} · about {s.weeks} week{s.weeks !== 1 ? "s" : ""}</p>
        </div>
        <span className={`badge ${PRIORITY[s.priority].style}`}>{PRIORITY[s.priority].label}</span>
      </div>
      <p>{s.why}</p>
      {s.demand && <p className="muted text-xs">Market: {s.demand}</p>}
      {open && (
        <div className="space-y-3 border-t border-slate-100 pt-3 dark:border-slate-800">
          <List title="Learning path" items={s.learning_path} ordered />
          <List title="Get real experience" items={s.experience_ideas} />
          <List title="Resources" items={s.resources} />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <StatusPicker value={s.status} disabled={busy} onChange={onStatus} />
        <button className="btn-ghost" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide details" : "How to learn it"}</button>
        <button className="btn-ghost" onClick={() => onAsk(`Teach me ${s.name}: where do I start given my profile?`)}>Ask the tutor</button>
      </div>
    </div>
  );
}

function ProjectCard({ p, busy, onStatus, onAsk }: { p: TutorProject; busy: boolean; onStatus: (s: TutorStatus) => void; onAsk: (q: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`space-y-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm dark:border-slate-800 dark:bg-slate-900 ${p.status === "done" ? "opacity-70" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{p.name}</h3>
          <p className="muted text-xs">{p.difficulty} · about {p.weeks} week{p.weeks !== 1 ? "s" : ""}</p>
        </div>
        <span className={`badge ${PRIORITY[p.priority].style}`}>{PRIORITY[p.priority].label}</span>
      </div>
      <p>{p.pitch}</p>
      <div className="flex flex-wrap gap-1">
        {p.skills.map((k) => <span key={k} className="badge bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">{k}</span>)}
      </div>
      {open && (
        <div className="space-y-3 border-t border-slate-100 pt-3 dark:border-slate-800">
          <List title="Milestones" items={p.milestones} ordered />
          <List title="What makes it evidence" items={p.deliverables} />
          {p.cv_bullet && (
            <div>
              <div className="muted mb-1 text-xs font-medium uppercase tracking-wide">On your CV once it is done</div>
              <p className="rounded-lg bg-slate-50 p-2 dark:bg-slate-800/60">{p.cv_bullet}</p>
              <p className="muted mt-1 text-xs">Add it through the <Link className="font-medium text-indigo-600 hover:underline dark:text-indigo-300" to="/assistant">Assistant</Link> when it is really finished.</p>
            </div>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <StatusPicker value={p.status} disabled={busy} onChange={onStatus} />
        <button className="btn-ghost" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide details" : "See the roadmap"}</button>
        <button className="btn-ghost" onClick={() => onAsk(`Help me start the project "${p.name}": what do I build first?`)}>Ask the tutor</button>
      </div>
    </div>
  );
}

/** The tutor: a growth plan from your profile and what the market asked of you, and a chat to learn it with. */
export default function TutorPage() {
  const qc = useQueryClient();
  const plan = useQuery({ queryKey: ["tutor-plan"], queryFn: () => api.get<TutorPlan | null>("/tutor/plan") });
  const chat = useQuery({ queryKey: ["tutor-chat"], queryFn: () => api.get<ChatState>("/tutor/chat") });
  const [planRun, setPlanRun] = useState<number | null>(null);
  const [chatRun, setChatRun] = useState<number | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const generate = useMutation({ mutationFn: () => api.post<{ id: number }>("/tutor/plan"), onSuccess: (r) => setPlanRun(r.id) });
  const status = useMutation({
    mutationFn: (v: { id: string; status: TutorStatus }) => api.put<TutorPlan>(`/tutor/items/${v.id}`, { status: v.status }),
    onSuccess: (p) => qc.setQueryData(["tutor-plan"], p),
  });
  const send = useMutation({ mutationFn: (message: string) => api.post<{ run_id: number }>("/tutor/chat", { message }), onSuccess: (r) => setChatRun(r.run_id) });
  const clear = useMutation({ mutationFn: () => api.del("/tutor/chat"), onSuccess: () => qc.invalidateQueries({ queryKey: ["tutor-chat"] }) });
  const busy = chatRun != null || send.isPending;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [chat.data?.messages.length, pending, chatRun]);

  const ask = (message: string) => {
    const m = message.trim();
    if (!m || busy) return;
    setPending(m);
    setText("");
    send.mutate(m);
  };

  const p = plan.data;
  const done = p ? [...p.skills, ...p.projects].filter((i) => i.status === "done").length : 0;
  const total = p ? p.skills.length + p.projects.length : 0;
  const st = chat.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Tutor"
        subtitle="Your growth plan: what to learn, how to get real experience with it and which projects would prove it, built from your profile and what the postings you ranked asked for."
        actions={<button className="btn-primary" disabled={planRun != null || generate.isPending} onClick={() => generate.mutate()}>{p ? "Rebuild plan" : "Build my plan"}</button>}
      />
      <ErrorBox error={plan.error || generate.error || status.error} />
      {planRun && <RunLog runId={planRun} compact onEnd={() => { setPlanRun(null); qc.invalidateQueries({ queryKey: ["tutor-plan"] }); }} />}

      {!p && !planRun && plan.isSuccess && (
        <div className="card muted text-sm">
          No plan yet. Rank some postings first (Jobs) so the tutor can see what the market asks that your profile does not show, then build your plan.
          You can also ask the tutor below without one.
        </div>
      )}

      {p && (
        <>
          <section className="card space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold">{p.direction}</h2>
              <span className="muted text-xs">{done}/{total} done · {new Date(p.created_at).toLocaleDateString()} · {p.model}</span>
            </div>
            <p className="text-sm">{p.assessment}</p>
          </section>

          <section className="space-y-3">
            <h2 className="font-semibold">What to learn</h2>
            <div className="grid gap-3 lg:grid-cols-2">
              {p.skills.map((s) => <SkillCard key={s.id} s={s} busy={status.isPending} onAsk={ask} onStatus={(v) => status.mutate({ id: s.id, status: v })} />)}
            </div>
          </section>

          <section className="space-y-3">
            <h2 className="font-semibold">Projects to build</h2>
            <div className="grid gap-3 lg:grid-cols-2">
              {p.projects.map((pr) => <ProjectCard key={pr.id} p={pr} busy={status.isPending} onAsk={ask} onStatus={(v) => status.mutate({ id: pr.id, status: v })} />)}
            </div>
          </section>
        </>
      )}

      <section className="card flex min-h-[28rem] flex-col gap-3 !p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Ask the tutor</h2>
          <button className="btn-ghost" disabled={busy || clear.isPending || !st?.messages.length} onClick={() => clear.mutate()}>Clear chat</button>
        </div>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-3 dark:bg-slate-900/40" style={{ maxHeight: "55vh" }}>
          {st && !st.messages.length && !pending && (
            <div className="muted text-sm">
              <p>Ask anything about growing into the roles you want. For example:</p>
              <div className="mt-2 flex flex-wrap gap-1.5">{STARTERS.map((s) => <Chip key={s} text={s} disabled={busy} onClick={() => ask(s)} />)}</div>
            </div>
          )}
          {st?.messages.map((m, i) => <Bubble key={i} m={m} />)}
          {pending && <Bubble m={{ role: "user", text: pending, at: "" }} />}
          {chatRun && (
            <div className="rounded-xl border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
              <RunLog runId={chatRun} compact onEnd={() => { setChatRun(null); setPending(null); qc.invalidateQueries({ queryKey: ["tutor-chat"] }); }} />
            </div>
          )}
          <div ref={bottom} />
        </div>
        {!!st?.suggestions.length && <div className="flex flex-wrap gap-1.5">{st.suggestions.map((s) => <Chip key={s} text={s} disabled={busy} onClick={() => ask(s)} />)}</div>}
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(text); }}>
          <textarea
            className="input min-h-11 flex-1 resize-none"
            rows={2}
            placeholder='E.g. "How do I get real Docker experience if my job does not use it?"'
            value={text}
            disabled={busy}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                ask(text);
              }
            }}
          />
          <button className="btn-primary self-end" disabled={busy || !text.trim()}>Send</button>
        </form>
        <ErrorBox error={send.error || clear.error} />
      </section>
    </div>
  );
}

function Bubble({ m }: { m: ChatMessage }) {
  if (m.role === "user") {
    return <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">{m.text}</div>;
  }
  return (
    <div className="w-fit max-w-[92%] rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900">
      <Markdown>{m.text}</Markdown>
    </div>
  );
}

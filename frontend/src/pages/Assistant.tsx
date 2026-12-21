import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Markdown } from "../components/Markdown";
import { RunLog } from "../components/RunLog";
import { ErrorBox, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { Chip } from "./profile/CvStudio";

interface ActionResult {
  type: string;
  ok: boolean;
  label: string;
  link?: string;
  run_id?: number;
}
interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  at: string;
  actions?: ActionResult[];
  model?: string;
}
interface ChatState {
  messages: ChatMessage[];
  suggestions: string[];
}

const STARTERS = [
  "What are my best-ranked open jobs?",
  "Rank my new jobs with AI",
  "What closes this week?",
  "Run all my search profiles",
  "I have Docker and Kubernetes skills from my time at Acme: add them to my profile",
];

/** Chat with the assistant: it reads your jobs and tracker, and runs what you ask (discard, rank, prepare, change status…). */
export default function AssistantPage() {
  const qc = useQueryClient();
  const chat = useQuery({ queryKey: ["assistant"], queryFn: () => api.get<ChatState>("/assistant") });
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const send = useMutation({ mutationFn: (message: string) => api.post<{ run_id: number }>("/assistant", { message }), onSuccess: (r) => setRunId(r.run_id) });
  const clear = useMutation({ mutationFn: () => api.del("/assistant"), onSuccess: () => qc.invalidateQueries({ queryKey: ["assistant"] }) });
  const busy = runId != null || send.isPending;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [chat.data?.messages.length, pending, runId]);

  const submit = (message: string) => {
    const m = message.trim();
    if (!m || busy) return;
    setPending(m);
    setText("");
    send.mutate(m);
  };

  const st = chat.data;
  return (
    <div>
      <PageHeader
        title="Assistant"
        subtitle="Say what you want done with your search and it does it: it sees your open jobs, tracker, search profiles and profile, and can add skills and achievements to your profile. It never submits an application."
        actions={<button className="btn-ghost" disabled={busy || clear.isPending || !st?.messages.length} onClick={() => clear.mutate()}>Clear chat</button>}
      />
      <ErrorBox error={chat.error} />
      <div className="card flex min-h-[32rem] flex-col gap-3 !p-4">
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-3 dark:bg-slate-900/40" style={{ maxHeight: "60vh" }}>
          {st && !st.messages.length && !pending && (
            <div className="muted text-sm">
              <p>Ask about your jobs or tell me what to do. For example:</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {STARTERS.map((s) => <Chip key={s} text={s} disabled={busy} onClick={() => submit(s)} />)}
              </div>
            </div>
          )}
          {st?.messages.map((m, i) => <Bubble key={i} m={m} />)}
          {pending && <Bubble m={{ role: "user", text: pending, at: "" }} />}
          {runId && (
            <div className="rounded-xl border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
              <RunLog runId={runId} compact onEnd={() => {
                setRunId(null);
                setPending(null);
                qc.invalidateQueries({ queryKey: ["assistant"] });
              }} />
            </div>
          )}
          <div ref={bottom} />
        </div>

        {!!st?.suggestions.length && (
          <div className="flex flex-wrap gap-1.5">
            {st.suggestions.map((s) => <Chip key={s} text={s} disabled={busy} onClick={() => submit(s)} />)}
          </div>
        )}
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
          <textarea
            className="input min-h-11 flex-1 resize-none"
            rows={2}
            placeholder={'E.g. "apply to the Acme job" or "move Beta to interview"'}
            value={text}
            disabled={busy}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit(text);
              }
            }}
          />
          <button className="btn-primary self-end" disabled={busy || !text.trim()}>Send</button>
        </form>
        <ErrorBox error={send.error || clear.error} />
      </div>
    </div>
  );
}

function Bubble({ m }: { m: ChatMessage }) {
  if (m.role === "user") {
    return <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">{m.text}</div>;
  }
  return (
    <div className="w-fit max-w-[92%] space-y-2 rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900">
      <Markdown>{m.text}</Markdown>
      {!!m.actions?.length && <ul className="space-y-1.5">{m.actions.map((a, i) => <ActionRow key={i} a={a} />)}</ul>}
    </div>
  );
}

function ActionRow({ a }: { a: ActionResult }) {
  const [showRun, setShowRun] = useState(false);
  return (
    <li className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className={`badge ${a.ok ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" : "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300"}`}>
          {a.ok ? "Done" : "Failed"}
        </span>
        <span>{a.label}</span>
        {a.ok && a.link && <Link className="font-medium text-indigo-600 hover:underline dark:text-indigo-300" to={a.link}>Open →</Link>}
        {a.ok && a.run_id != null && (
          <button className="font-medium text-indigo-600 hover:underline dark:text-indigo-300" onClick={() => setShowRun(!showRun)}>
            {showRun ? "Hide progress" : "Show progress"}
          </button>
        )}
      </div>
      {showRun && a.run_id != null && <RunLog runId={a.run_id} compact />}
    </li>
  );
}

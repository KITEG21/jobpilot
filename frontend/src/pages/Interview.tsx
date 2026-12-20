import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Markdown } from "../components/Markdown";
import { Empty, ErrorBox, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { Chip } from "./profile/CvStudio";

interface ChatSummary { id: string; company: string; role: string; busy: boolean; last: string; at: string }
interface Message { role: "user" | "assistant"; text: string; at: string; error?: boolean }
interface Chat { id: string; company: string; role: string; messages: Message[]; busy: boolean; progress: string | null }

const STARTERS = [
  "Run a mock interview: one question at a time, with feedback on each answer",
  "What technical questions should I expect?",
  "Help me write my STAR stories",
  "How should I answer the salary question?",
];

/** Interview preparation as a conversation: the agent's answers, not its log. */
export default function InterviewPage() {
  const [params, setParams] = useSearchParams();
  const list = useQuery({ queryKey: ["interview-chats"], queryFn: () => api.get<ChatSummary[]>("/interview"), refetchInterval: 8000 });
  const current = params.get("chat") ?? list.data?.[0]?.id;

  return (
    <div>
      <PageHeader
        title="Interview"
        subtitle="Prepare for each interview by chatting: get your prep pack, practise a mock interview, polish your stories. Start one from a job or from the Pipeline."
      />
      <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <div className="space-y-3">
          {!!list.data?.length && (
            <div className="card h-fit overflow-hidden !p-0">
              <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                {list.data.map((c) => (
                  <li key={c.id}>
                    <button
                      className={`w-full px-4 py-3 text-left text-sm transition-colors ${current === c.id ? "bg-indigo-50/80 shadow-[inset_3px_0_0_var(--color-indigo-500)] dark:bg-indigo-500/10" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}`}
                      onClick={() => setParams({ chat: c.id })}
                    >
                      <div className="truncate font-medium">{c.role}</div>
                      <div className="muted truncate text-xs">{c.company}{c.busy ? " · working…" : ""}</div>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <NewChat onOpened={(id) => setParams({ chat: id })} />
        </div>
        {current ? <ChatView key={current} id={current} onDeleted={() => setParams({})} /> : list.isSuccess && (
          <Empty>No interview chats yet. Open a job and choose "Prepare interview", or add one on the left.</Empty>
        )}
      </div>
      <ErrorBox error={list.error} />
    </div>
  );
}

function NewChat({ onOpened }: { onOpened: (id: string) => void }) {
  const qc = useQueryClient();
  const [company, setCompany] = useState("");
  const [role, setRole] = useState("");
  const open = useMutation({
    mutationFn: () => api.post<Chat>("/interview", { company, role }),
    onSuccess: (c) => {
      setCompany("");
      setRole("");
      qc.invalidateQueries({ queryKey: ["interview-chats"] });
      onOpened(c.id);
    },
  });
  return (
    <details className="card !p-3">
      <summary className="cursor-pointer text-sm font-medium">New interview</summary>
      <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); open.mutate(); }}>
        <input className="input" placeholder="Company" value={company} onChange={(e) => setCompany(e.target.value)} />
        <input className="input" placeholder="Role" value={role} onChange={(e) => setRole(e.target.value)} />
        <button className="btn-primary w-full" disabled={open.isPending || !company.trim() || !role.trim()}>Start</button>
        <ErrorBox error={open.error} />
      </form>
    </details>
  );
}

function ChatView({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const qc = useQueryClient();
  const chat = useQuery({
    queryKey: ["interview", id],
    queryFn: () => api.get<Chat>(`/interview/${id}`),
    refetchInterval: (q) => (q.state.data?.busy ? 1500 : false),
  });
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const set = (c: Chat) => {
    qc.setQueryData(["interview", id], c);
    qc.invalidateQueries({ queryKey: ["interview-chats"] });
  };
  const send = useMutation({ mutationFn: (message: string) => api.post<Chat>(`/interview/${id}/message`, { message }), onSuccess: set });
  const retry = useMutation({ mutationFn: () => api.post<Chat>(`/interview/${id}/retry`), onSuccess: set });
  const stop = useMutation({ mutationFn: () => api.post(`/interview/${id}/cancel`) });
  const remove = useMutation({
    mutationFn: () => api.del(`/interview/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["interview-chats"] });
      onDeleted();
    },
  });

  const c = chat.data;
  const busy = !!c?.busy || send.isPending || retry.isPending;
  const failed = !busy && !!c?.messages.length && c.messages[c.messages.length - 1].error;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [c?.messages.length, c?.busy]);

  // When a turn finishes, refresh the sidebar (the "working…" label)
  const wasBusy = useRef(false);
  useEffect(() => {
    if (wasBusy.current && c && !c.busy) qc.invalidateQueries({ queryKey: ["interview-chats"] });
    wasBusy.current = !!c?.busy;
  }, [c?.busy, c, qc]);

  const submit = (message: string) => {
    const m = message.trim();
    if (!m || busy) return;
    setText("");
    send.mutate(m);
  };

  if (!c) return <ErrorBox error={chat.error} />;
  const answered = c.messages.some((m) => m.role === "assistant" && !m.error);

  return (
    <div className="card flex min-h-[34rem] min-w-0 flex-col gap-3 !p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="truncate font-semibold">{c.role}</h2>
          <p className="muted truncate text-xs">{c.company}</p>
        </div>
        <button className="btn-ghost !h-8 text-xs" disabled={remove.isPending}
          onClick={() => confirm("Delete this conversation? Your prep notes in documents/applications/ stay.") && remove.mutate()}>
          Delete chat
        </button>
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-3 dark:bg-slate-900/40" style={{ maxHeight: "62vh" }}>
        {c.messages.map((m, i) => (
          m.role === "user" ? (
            <div key={i} className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">{m.text}</div>
          ) : (
            <div key={i} className={`w-fit max-w-[95%] rounded-2xl rounded-bl-sm border px-3 py-2 text-sm ${m.error ? "border-red-200 bg-red-50 text-red-800 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"}`}>
              <Markdown>{m.text}</Markdown>
            </div>
          )
        ))}
        {c.busy && (
          <div className="flex w-fit items-center gap-2 rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900">
            <span className="flex gap-1">
              {[0, 1, 2].map((i) => <span key={i} className="size-1.5 animate-bounce rounded-full bg-indigo-400" style={{ animationDelay: `${i * 0.15}s` }} />)}
            </span>
            <span className="muted">{c.progress ?? "Thinking…"}</span>
            <button className="ml-2 text-xs text-red-600 hover:underline dark:text-red-400" onClick={() => stop.mutate()}>Stop</button>
          </div>
        )}
        {!c.messages.length && !c.busy && <p className="muted text-sm">Nothing here yet.</p>}
        <div ref={bottom} />
      </div>

      {failed && <div><button className="btn-ghost" disabled={retry.isPending} onClick={() => retry.mutate()}>Try again</button></div>}
      {answered && !busy && (
        <div className="flex flex-wrap gap-1.5">
          {STARTERS.map((s) => <Chip key={s} text={s} onClick={() => submit(s)} />)}
        </div>
      )}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
        <textarea
          className="input min-h-11 flex-1 resize-none"
          rows={2}
          placeholder={'Answer, ask, or say "start the mock interview"'}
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
      <ErrorBox error={send.error || retry.error || remove.error || chat.error} />
    </div>
  );
}

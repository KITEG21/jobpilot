import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { ErrorBox } from "./ui";
import { IconSparkles, IconX } from "./icons";
import { Markdown } from "./Markdown";

interface Turn {
  role: "user" | "assistant";
  text: string;
}
interface Picked {
  text: string;
  context: string;
  x: number;
  y: number;
}

const MIN = 3;
const MAX = 2000;
const QUICK = ["Explain this", "How do I fix it?", "Write it for me"];

/** The block of the page around the selection: climbs until there is enough text to understand it. */
function surrounding(node: Node | null): string {
  let el = node instanceof Element ? node : node?.parentElement ?? null;
  while (el && el.tagName !== "MAIN" && el.tagName !== "BODY") {
    const text = (el as HTMLElement).innerText ?? "";
    if (text.length >= 600) return text.slice(0, 4000);
    el = el.parentElement;
  }
  return ((el as HTMLElement | null)?.innerText ?? "").slice(0, 4000);
}

function pick(): Picked | null {
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
  const text = sel.toString().trim();
  if (text.length < MIN || text.length > MAX) return null;
  const range = sel.getRangeAt(0);
  const origin = range.commonAncestorContainer;
  const host = origin instanceof Element ? origin : origin.parentElement;
  const active = document.activeElement;
  if (host?.closest("[data-ask-ignore]") || (active && /^(INPUT|TEXTAREA)$/.test(active.tagName))) return null;
  const rects = range.getClientRects();
  const end = rects[rects.length - 1] ?? range.getBoundingClientRect();
  if (!end.width && !end.height) return null;
  return { text, context: surrounding(origin), x: end.right, y: end.bottom };
}

/** Select any text in the app and talk to the AI about it: explain it, fix it, or have it write what it asks for. */
export function AskAI() {
  const { pathname } = useLocation();
  const [picked, setPicked] = useState<Picked | null>(null);
  const [thread, setThread] = useState<{ selection: string; context: string } | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [copied, setCopied] = useState<number | null>(null);
  const pointerDown = useRef(false);
  const timer = useRef<number>(undefined);
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  const ask = useMutation({
    mutationFn: (v: { question: string; history: Turn[] }) =>
      api.post<{ reply: string }>("/ask", { selection: thread!.selection, context: thread!.context, page: pathname, question: v.question, history: v.history }),
    onSuccess: (r) => setTurns((t) => [...t, { role: "assistant", text: r.reply }]),
  });

  useEffect(() => {
    const check = () => {
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => !pointerDown.current && setPicked(pick()), 180);
    };
    const down = (e: Event) => {
      if ((e.target as Element | null)?.closest?.("[data-ask-ignore]")) return;
      pointerDown.current = true;
      setPicked(null);
    };
    const up = () => {
      pointerDown.current = false;
      check();
    };
    document.addEventListener("selectionchange", check);
    document.addEventListener("pointerdown", down);
    document.addEventListener("pointerup", up);
    return () => {
      window.clearTimeout(timer.current);
      document.removeEventListener("selectionchange", check);
      document.removeEventListener("pointerdown", down);
      document.removeEventListener("pointerup", up);
    };
  }, []);

  useEffect(() => {
    if (!thread) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setThread(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [thread]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, ask.isPending]);

  useEffect(() => {
    setThread(null);
    setPicked(null);
  }, [pathname]);

  const open = () => {
    if (!picked) return;
    setThread({ selection: picked.text, context: picked.context });
    setTurns([]);
    setText("");
    ask.reset();
    setPicked(null);
    window.getSelection()?.removeAllRanges();
    window.setTimeout(() => input.current?.focus(), 0);
  };

  const submit = (question: string) => {
    const q = question.trim();
    if (!q || ask.isPending || !thread) return;
    const history = turns;
    setTurns([...turns, { role: "user", text: q }]);
    setText("");
    ask.mutate({ question: q, history });
  };

  const copy = async (i: number, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(i);
      window.setTimeout(() => setCopied(null), 1500);
    } catch {
      /* clipboard blocked: the text stays selectable */
    }
  };

  return (
    <>
      {picked && !thread && (
        <button
          type="button"
          data-ask-ignore
          aria-label="Ask the AI about the selected text"
          onPointerDown={(e) => e.preventDefault()}
          onMouseDown={(e) => e.preventDefault()}
          onClick={open}
          style={{ left: Math.min(Math.max(picked.x, 8), window.innerWidth - 150), top: Math.min(picked.y + 8, window.innerHeight - 44) }}
          className="fixed z-[60] flex items-center gap-1.5 rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-lg transition-colors hover:bg-indigo-500"
        >
          <IconSparkles /> Ask AI
        </button>
      )}

      {thread && (
        <aside
          data-ask-ignore
          role="dialog"
          aria-label="Ask the AI"
          className="fixed right-4 bottom-4 z-[60] flex max-h-[80vh] w-[min(28rem,calc(100vw-2rem))] flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-2xl dark:border-slate-700 dark:bg-slate-900"
        >
          <div className="flex items-start justify-between gap-2">
            <span className="flex items-center gap-1.5 text-sm font-semibold"><IconSparkles /> Ask AI</span>
            <button type="button" aria-label="Close" className="rounded p-1 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setThread(null)}><IconX /></button>
          </div>
          <blockquote className="line-clamp-3 border-l-2 border-indigo-400 pl-3 text-xs text-slate-600 dark:text-slate-300" title={thread.selection}>{thread.selection}</blockquote>

          <div className="min-h-0 flex-1 space-y-2 overflow-y-auto">
            {!turns.length && (
              <div className="flex flex-wrap gap-1.5">
                {QUICK.map((q) => (
                  <button key={q} type="button" disabled={ask.isPending} onClick={() => submit(q)}
                    className="rounded-full border border-indigo-200 bg-indigo-50/70 px-3 py-1 text-xs text-indigo-800 hover:bg-indigo-100 disabled:opacity-50 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200">
                    {q}
                  </button>
                ))}
              </div>
            )}
            {turns.map((t, i) =>
              t.role === "user" ? (
                <div key={i} className="ml-auto w-fit max-w-[90%] rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">{t.text}</div>
              ) : (
                <div key={i} className="space-y-1 rounded-2xl rounded-bl-sm border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-950/40">
                  <Markdown>{t.text}</Markdown>
                  <button type="button" className="text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-300" onClick={() => copy(i, t.text)}>
                    {copied === i ? "Copied ✓" : "Copy"}
                  </button>
                </div>
              ),
            )}
            {ask.isPending && <div className="muted text-sm" role="status">Thinking…</div>}
            <div ref={bottom} />
          </div>

          <ErrorBox error={ask.error} />
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
            <textarea
              ref={input}
              className="input min-h-11 flex-1 resize-none"
              rows={2}
              placeholder="Ask about this, or tell the AI what to write…"
              value={text}
              disabled={ask.isPending}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submit(text);
                }
              }}
            />
            <button className="btn-primary self-end" disabled={ask.isPending || !text.trim()}>Send</button>
          </form>
        </aside>
      )}
    </>
  );
}

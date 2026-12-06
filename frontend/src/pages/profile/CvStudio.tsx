import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { RunLog } from "../../components/RunLog";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { Warnings } from "./kit";

interface CvSpec {
  max_pages: number | null;
  style: string;
  color: string;
  font_size: number;
  margin_scale: number;
  hidden_sections: string[];
  [k: string]: unknown;
}
export interface Message {
  role: "user" | "assistant";
  text: string;
  at: string;
  changes?: string[];
  fit?: string[];
  warnings?: string[];
  pages?: number | null;
  layout?: string[] | null;
  undone?: boolean;
}
interface ChatState { messages: Message[]; spec: CvSpec; preferences: string[]; suggestions: string[]; can_undo: boolean }

const STYLES: [string, string][] = [["banking", "Banking (moderno)"], ["classic", "Clásico"], ["casual", "Casual"], ["oldstyle", "Tradicional"], ["fancy", "Llamativo"]];
const COLORS: [string, string][] = [["blue", "Azul"], ["black", "Negro"], ["grey", "Gris"], ["green", "Verde"], ["orange", "Naranja"], ["red", "Rojo"], ["purple", "Morado"]];
const STARTERS = [
  "Quiero que el currículum solo tenga una página",
  "Hazlo más sobrio y clásico",
  "Prioriza mi experiencia en backend",
  "Acorta las viñetas sin perder las cifras",
];

/** Chat to shape the master CV, with a quick design bar for the common switches. */
export function CvStudio({ onRendered }: { onRendered: () => void }) {
  const qc = useQueryClient();
  const chat = useQuery({ queryKey: ["cv-chat"], queryFn: () => api.get<ChatState>("/candidate/cv/chat") });
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const started = (r: { run_id: number }) => setRunId(r.run_id);
  const send = useMutation({ mutationFn: (message: string) => api.post<{ run_id: number }>("/candidate/cv/chat", { message }), onSuccess: started });
  const undo = useMutation({ mutationFn: () => api.post<{ run_id: number }>("/candidate/cv/undo"), onSuccess: started });
  const reset = useMutation({ mutationFn: () => api.post<{ run_id: number }>("/candidate/cv/reset"), onSuccess: started });
  const design = useMutation({ mutationFn: (spec: CvSpec) => api.put<{ run_id: number }>("/candidate/cv/spec", spec), onSuccess: started });
  const busy = runId != null || send.isPending || undo.isPending || reset.isPending || design.isPending;

  // A block body: an effect's return value is its cleanup, and scrollIntoView's result is not a function
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [chat.data?.messages.length, pending]);

  const submit = (message: string) => {
    const m = message.trim();
    if (!m || busy) return;
    setPending(m);
    setText("");
    send.mutate(m);
  };
  const st = chat.data;
  if (!st) return <ErrorBox error={chat.error} />;
  const spec = st.spec;
  const setSpec = (patch: Partial<CvSpec>) => design.mutate({ ...spec, ...patch });

  return (
    <div className="card flex h-full min-h-[34rem] flex-col gap-3 !p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Diseña tu CV conversando</h2>
        <div className="flex gap-1.5">
          <button className="btn-ghost !h-8 text-xs" disabled={busy || !st.can_undo} onClick={() => undo.mutate()}>Deshacer</button>
          <button className="btn-ghost !h-8 text-xs" disabled={busy} onClick={() => reset.mutate()} title="Vuelve al diseño por defecto">Restablecer</button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Select label="Páginas" value={String(spec.max_pages ?? "")} disabled={busy}
          options={[["", "Sin límite"], ["1", "1 página"], ["2", "2 páginas"]]}
          onChange={(v) => setSpec({ max_pages: v ? Number(v) : null })} />
        <Select label="Estilo" value={spec.style} disabled={busy} options={STYLES} onChange={(v) => setSpec({ style: v })} />
        <Select label="Color" value={spec.color} disabled={busy} options={COLORS} onChange={(v) => setSpec({ color: v })} />
        <Select label="Letra" value={String(spec.font_size)} disabled={busy} options={[["10", "10 pt"], ["11", "11 pt"], ["12", "12 pt"]]}
          onChange={(v) => setSpec({ font_size: Number(v) })} />
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-3 dark:bg-slate-900/40" style={{ maxHeight: "28rem" }}>
        {!st.messages.length && !pending && (
          <div className="muted text-sm">
            <p>Dime cómo quieres tu CV y lo regenero desde tu perfil. Por ejemplo:</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {STARTERS.map((s) => <Chip key={s} text={s} disabled={busy} onClick={() => submit(s)} />)}
            </div>
          </div>
        )}
        {st.messages.map((m, i) => <Bubble key={i} m={m} />)}
        {pending && <Bubble m={{ role: "user", text: pending, at: "" }} />}
        {runId && (
          <div className="rounded-xl border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
            <RunLog runId={runId} compact onEnd={() => {
              setRunId(null);
              setPending(null);
              qc.invalidateQueries({ queryKey: ["cv-chat"] });
              onRendered();
            }} />
          </div>
        )}
        <div ref={bottom} />
      </div>

      {!!st.suggestions.length && (
        <div className="flex flex-wrap gap-1.5">
          {st.suggestions.map((s) => <Chip key={s} text={s} disabled={busy} onClick={() => submit(s)} />)}
        </div>
      )}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
        <textarea
          className="input min-h-11 flex-1 resize-none"
          rows={2}
          placeholder="Ej.: «Quiero que tenga una sola página» o «pon los proyectos antes de la formación»"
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
        <button className="btn-primary self-end" disabled={busy || !text.trim()}>Enviar</button>
      </form>
      <ErrorBox error={send.error || undo.error || reset.error || design.error} />
      {!!st.preferences.length && (
        <p className="muted text-xs">
          Preferencias que también siguen /apply y /redraft (CLAUDE.md): {st.preferences.join(" · ")}
        </p>
      )}
    </div>
  );
}

export function Bubble({ m }: { m: Message }) {
  if (m.role === "user") {
    return <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">{m.text}</div>;
  }
  return (
    <div className={`w-fit max-w-[92%] space-y-1.5 rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900 ${m.undone ? "opacity-60" : ""}`}>
      <p className="whitespace-pre-wrap">{m.text}</p>
      {!!m.changes?.length && <ul className="list-disc pl-5 text-xs text-slate-600 dark:text-slate-400">{m.changes.map((c, i) => <li key={i}>{c}</li>)}</ul>}
      {!!m.fit?.length && (
        <p className="text-xs text-slate-600 dark:text-slate-400">Ajuste automático para el límite de páginas: {m.fit.join(" · ")}</p>
      )}
      <Warnings items={m.warnings} />
      <div className="flex flex-wrap gap-1.5">
        {m.pages != null && <span className="badge bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300">{m.pages} {m.pages === 1 ? "página" : "páginas"}</span>}
        {!!m.layout?.length && <span className="badge bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300" title={m.layout.join("\n")}>{m.layout.length} avisos de maquetación</span>}
        {m.undone && <span className="badge bg-slate-100 text-slate-500 dark:bg-slate-800">deshecho</span>}
      </div>
    </div>
  );
}

export function Chip({ text, onClick, disabled }: { text: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick}
      className="rounded-full border border-indigo-200 bg-indigo-50/70 px-3 py-1 text-xs text-indigo-800 transition-colors hover:bg-indigo-100 disabled:opacity-50 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200">
      {text}
    </button>
  );
}

function Select({ label, value, options, onChange, disabled }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void; disabled?: boolean }) {
  return (
    <label className="text-xs">
      <span className="label !mb-1">{label}</span>
      <select className="input !py-1.5" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

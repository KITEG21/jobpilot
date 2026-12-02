import { useEffect, type ReactNode } from "react";
import { IconAlert, IconInbox, IconX } from "./icons";

export function ScoreBadge({ score, verdict }: { score?: number; verdict?: string }) {
  if (score == null) return <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">sin rankear</span>;
  const style =
    score >= 75
      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300"
      : score >= 60
        ? "bg-lime-100 text-lime-800 dark:bg-lime-900/50 dark:text-lime-300"
        : score >= 45
          ? "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300"
          : "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300";
  return (
    <span className={`badge ${style}`} title={verdict}>
      <span className="size-1.5 rounded-full bg-current opacity-70" />
      <span className="font-semibold tabular-nums">{score}</span>
      {verdict && <span className="opacity-80">· {verdict}</span>}
    </span>
  );
}

export function Gate({ label, value }: { label: string; value?: string }) {
  if (!value || value === "PASS") return null;
  const style = value === "FAIL" ? "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300" : "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300";
  return <span className={`badge ${style}`}>{label}: {value}</span>;
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <div role="alert" className="flex animate-fade-in items-start gap-2.5 rounded-xl border border-red-200 bg-red-50/80 p-3 text-sm text-red-800 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
      <IconAlert className="mt-0.5 shrink-0 text-base" />
      <span className="min-w-0 break-words">{error instanceof Error ? error.message : String(error)}</span>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0 max-w-3xl">
        <h1 className="h1">{title}</h1>
        {subtitle && <p className="muted mt-1.5 leading-relaxed">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Modal({ title, onClose, children, wide, xl }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean; xl?: boolean }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex animate-backdrop items-start justify-center overflow-y-auto bg-slate-950/40 p-4 pt-[6vh] backdrop-blur-sm"
      onMouseDown={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={`card w-full animate-pop-in !bg-white !p-0 shadow-lift dark:!bg-slate-900 ${xl ? "max-w-6xl" : wide ? "max-w-4xl" : "max-w-2xl"}`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-200/80 px-6 py-4 dark:border-slate-800">
          <h2 className="pt-1 text-lg font-semibold tracking-tight">{title}</h2>
          <button
            className="grid size-8 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 dark:hover:bg-slate-800 dark:hover:text-slate-100"
            onClick={onClose}
            aria-label="Cerrar"
          >
            <IconX />
          </button>
        </div>
        <div className="px-6 py-5">{children}</div>
      </div>
    </div>
  );
}

/** Comma/newline separated list input. */
export function ListInput({ value, onChange, placeholder }: { value: string[]; onChange: (v: string[]) => void; placeholder?: string }) {
  return (
    <textarea
      className="input min-h-[60px]"
      placeholder={placeholder}
      defaultValue={value.join("\n")}
      onBlur={(e) => onChange(e.target.value.split(/[\n;]+/).map((s) => s.trim()).filter(Boolean))}
    />
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="card flex flex-col items-center gap-3 border-dashed py-12 text-center text-sm text-slate-500 dark:text-slate-400">
      <div className="grid size-12 place-items-center rounded-2xl bg-slate-100 text-xl text-slate-400 dark:bg-slate-800 dark:text-slate-500">
        <IconInbox />
      </div>
      <div className="max-w-md leading-relaxed">{children}</div>
    </div>
  );
}

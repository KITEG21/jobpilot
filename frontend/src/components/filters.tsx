import { useEffect, useState, type ReactNode } from "react";
import { IconSearch, IconX } from "./icons";

export type Option = { value: string; label: string; group?: string };

/** A search field with its icon and a clear button; `onChange` fires once typing pauses. */
export function SearchInput({ value, onChange, placeholder, delay = 250, className = "" }: {
  value: string; onChange: (v: string) => void; placeholder?: string; delay?: number; className?: string;
}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  useEffect(() => {
    if (draft === value) return;
    const timer = setTimeout(() => onChange(draft), delay);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft]);

  return (
    <div className={`relative min-w-0 ${className}`}>
      <IconSearch className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-base text-slate-400" />
      <input
        className="input !rounded-full !pr-9 !pl-9"
        value={draft}
        placeholder={placeholder}
        aria-label={placeholder ?? "Search"}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && (setDraft(""), onChange(""))}
      />
      {draft && (
        <button
          className="absolute top-1/2 right-2 grid size-6 -translate-y-1/2 place-items-center rounded-full text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          aria-label="Clear the search"
          onClick={() => { setDraft(""); onChange(""); }}
        >
          <IconX className="text-sm" />
        </button>
      )}
    </div>
  );
}

/** A few mutually exclusive views, side by side; none is highlighted when `value` is not one of them. */
export function Segmented({ value, options, onChange, label }: {
  value: string; options: (Option & { count?: number })[]; onChange: (v: string) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex shrink-0 rounded-full bg-slate-100 p-1 dark:bg-slate-800/70">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={`rounded-full px-3 py-1 text-sm font-medium whitespace-nowrap transition-all duration-150 ${
              active
                ? "bg-white text-slate-900 shadow-soft dark:bg-slate-700 dark:text-white"
                : "text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
            }`}
          >
            {o.label}
            {o.count != null && <span className="ml-1.5 text-xs tabular-nums opacity-60">{o.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

function Chevron() {
  return (
    <svg viewBox="0 0 20 20" className="size-3.5 shrink-0 opacity-60" fill="currentColor" aria-hidden>
      <path d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.17l3.71-3.94a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06Z" />
    </svg>
  );
}

/** A compact "Label: value ▾" pill over a native select (keyboard and screen readers keep working). It turns indigo
 *  when it differs from `defaultValue`, so the active filters stand out at a glance. */
export function FilterPill({ label, value, options, onChange, defaultValue = "", icon }: {
  label: string; value: string; options: Option[]; onChange: (v: string) => void; defaultValue?: string; icon?: ReactNode;
}) {
  const active = value !== defaultValue;
  const current = options.find((o) => o.value === value)?.label ?? value;
  const groups = [...new Set(options.map((o) => o.group ?? ""))];
  return (
    <label
      className={`relative inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-full border px-3.5 text-sm transition-colors focus-within:ring-4 focus-within:ring-indigo-500/15 ${
        active
          ? "border-indigo-200 bg-indigo-50 text-indigo-800 dark:border-indigo-500/40 dark:bg-indigo-500/10 dark:text-indigo-200"
          : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 dark:border-slate-700/80 dark:bg-slate-900/60 dark:text-slate-200 dark:hover:border-slate-600"
      }`}
    >
      {icon}
      <span className={active ? "opacity-75" : "text-slate-500 dark:text-slate-400"}>{label}</span>
      <span className="max-w-[12rem] truncate font-medium">{current}</span>
      <Chevron />
      <select className="absolute inset-0 cursor-pointer opacity-0" value={value} aria-label={label} onChange={(e) => onChange(e.target.value)}>
        {groups.map((g) => {
          const items = options.filter((o) => (o.group ?? "") === g).map((o) => <option key={o.value} value={o.value}>{o.label}</option>);
          return g ? <optgroup key={g} label={g}>{items}</optgroup> : items;
        })}
      </select>
    </label>
  );
}

/** "Sort: Best match ▾", the same pill without the active highlight (an order is never "a filter"). */
export function SortPill({ value, options, onChange }: { value: string; options: Option[]; onChange: (v: string) => void }) {
  return (
    <FilterPill
      label="Sort"
      value={value}
      defaultValue={value}
      options={options}
      onChange={onChange}
      icon={
        <svg viewBox="0 0 20 20" className="size-4 text-slate-400" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" aria-hidden>
          <path d="M6 4v12m0 0-2.5-2.5M6 16l2.5-2.5M14 16V4m0 0-2.5 2.5M14 4l2.5 2.5" />
        </svg>
      }
    />
  );
}

/** The filter card: a main row (search, quick views, sort), then the pills, then the count and "Clear filters". */
export function FilterBar({ main, pills, count, onClear, canClear }: {
  main: ReactNode; pills?: ReactNode; count?: ReactNode; onClear?: () => void; canClear?: boolean;
}) {
  return (
    <div className="card mb-4 space-y-3">
      <div className="flex flex-wrap items-center gap-2">{main}</div>
      {(pills || count != null) && (
        <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3 dark:border-slate-800">
          {pills}
          <div className="ml-auto flex items-center gap-3 text-sm">
            {canClear && onClear && (
              <button className="font-medium text-indigo-600 transition-colors hover:text-indigo-800 dark:text-indigo-300 dark:hover:text-indigo-200" onClick={onClear}>
                Clear filters
              </button>
            )}
            {count != null && <span className="muted tabular-nums">{count}</span>}
          </div>
        </div>
      )}
    </div>
  );
}

/** Filters remembered per browser (they survive a reload); storage can be unavailable, so it is only a convenience. */
export function useStoredState<T>(key: string, initial: T): [T, (v: T | ((prev: T) => T)) => void] {
  const [state, setState] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key);
      return raw ? { ...initial, ...JSON.parse(raw) } : initial;
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(state));
    } catch {
      /* private window or blocked storage: filters just reset on reload */
    }
  }, [key, state]);
  return [state, setState];
}

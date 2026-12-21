import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { RunLog } from "../../components/RunLog";
import { ErrorBox } from "../../components/ui";
import { IconSparkles } from "../../components/icons";
import { api, type ProfileSuggestion, type SearchProfileDraft, type SearchSuggestions } from "../../lib/api";

const PRIORITY = {
  high: { label: "High impact", style: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300" },
  medium: { label: "Worth trying", style: "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-300" },
  low: { label: "Optional", style: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" },
};

function Chips({ label, items, style, prefix = "" }: { label: string; items: string[]; style: string; prefix?: string }) {
  if (!items.length) return null;
  return (
    <div>
      <div className="muted mb-1 text-xs">{label}</div>
      <div className="flex flex-wrap gap-1">{items.map((i) => <span key={i} className={`badge ${style}`}>{prefix}{i}</span>)}</div>
    </div>
  );
}

const QUERY = "bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300";
const STRONG = "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300";
const SKIP = "bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-300";

/** The AI's search plan: new profiles to add (as they are or after a review) and tweaks to the existing ones. */
export function Suggestions({ runId, onRun, onReview }: { runId: number | null; onRun: (id: number | null) => void; onReview: (draft: SearchProfileDraft) => void }) {
  const qc = useQueryClient();
  const saved = useQuery({ queryKey: ["profile-suggestions"], queryFn: () => api.get<SearchSuggestions | null>("/search-profiles/suggestions") });
  const [open, setOpen] = useState(true);
  const generate = useMutation({ mutationFn: () => api.post<{ id: number }>("/search-profiles/suggest"), onSuccess: (r) => onRun(r.id) });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["profiles"] });
    qc.invalidateQueries({ queryKey: ["profile-suggestions"] });
  };
  const add = useMutation({ mutationFn: (s: ProfileSuggestion) => api.post("/search-profiles", s.profile), onSuccess: refresh });
  const tweak = useMutation({ mutationFn: (i: number) => api.post(`/search-profiles/suggestions/tweaks/${i}/apply`), onSuccess: refresh });
  const plan = saved.data;

  if (!plan && !runId) return null;
  const pending = plan ? plan.profiles.filter((s) => !s.added).length + plan.tweaks.filter((t) => !t.applied).length : 0;

  return (
    <section className="card mb-6 space-y-4 border-indigo-200/70 bg-gradient-to-br from-indigo-50/60 to-white dark:border-indigo-500/20 dark:from-indigo-950/30 dark:to-slate-900/40">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <button className="flex items-start gap-3 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-indigo-500 text-white shadow-glow"><IconSparkles /></span>
          <span>
            <span className="block font-semibold">Suggested for your profile</span>
            <span className="muted block text-xs">
              {plan ? `${new Date(plan.created_at).toLocaleString()} · ${plan.model}${pending ? ` · ${pending} to review` : " · all reviewed"}` : "Planning…"}
            </span>
          </span>
        </button>
        <button className="btn-ghost" disabled={!!runId || generate.isPending} onClick={() => generate.mutate()}>Suggest again</button>
      </div>
      <ErrorBox error={generate.error || add.error || tweak.error} />
      {runId && <RunLog runId={runId} compact onEnd={() => { onRun(null); refresh(); }} />}

      {open && plan && !runId && (
        <>
          {plan.assessment && <p className="rounded-xl bg-white/70 p-3 text-sm dark:bg-slate-900/60">{plan.assessment}</p>}

          {!!plan.profiles.length && (
            <div className="grid gap-3 lg:grid-cols-2">
              {plan.profiles.map((s) => {
                const p = s.profile;
                return (
                  <div key={p.name} className={`flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm transition-opacity dark:border-slate-800 dark:bg-slate-900 ${s.added ? "opacity-60" : ""}`}>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h3 className="font-semibold">{p.name}</h3>
                        {p.description && <p className="muted">{p.description}</p>}
                      </div>
                      <span className={`badge ${PRIORITY[s.priority].style}`}>{PRIORITY[s.priority].label}</span>
                    </div>
                    <p className="text-slate-700 dark:text-slate-300"><span className="font-medium">Why: </span>{s.why}</p>
                    <Chips label="Searches" items={p.queries} style={QUERY} />
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Chips label="Strong match when the title says" items={p.title_keywords} style={STRONG} />
                      <Chips label="Skipped when the title says" items={p.exclude_keywords} style={SKIP} />
                    </div>
                    <p className="muted text-xs">
                      {p.location || "Anywhere"}{p.remote_only ? " · remote only" : ""} · last {p.jobage_days} days ·{" "}
                      {p.portals.length ? p.portals.join(", ") : "all active portals and sources"}
                    </p>
                    <div className="mt-auto flex gap-2">
                      {s.added ? (
                        <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">✓ Added to your profiles</span>
                      ) : (
                        <>
                          <button className="btn-primary" disabled={add.isPending} onClick={() => add.mutate(s)}>Add profile</button>
                          <button className="btn-ghost" onClick={() => onReview(p)}>Review first</button>
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {!!plan.tweaks.length && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Improvements to your profiles</h3>
              <ul className="space-y-2">
                {plan.tweaks.map((t, i) => (
                  <li key={i} className={`flex flex-wrap items-start gap-3 rounded-2xl border border-slate-200 bg-white p-3 text-sm dark:border-slate-800 dark:bg-slate-900 ${t.applied ? "opacity-60" : ""}`}>
                    <div className="min-w-0 flex-1 space-y-2">
                      <p><span className="font-semibold">{t.profile}</span> · {t.reason}</p>
                      <div className="flex flex-wrap gap-1">
                        {t.add_queries.map((q) => <span key={`aq${q}`} className={`badge ${QUERY}`}>+ {q}</span>)}
                        {t.remove_queries.map((q) => <span key={`rq${q}`} className="badge bg-slate-100 text-slate-500 line-through dark:bg-slate-800">{q}</span>)}
                        {t.add_title_keywords.map((q) => <span key={`tk${q}`} className={`badge ${STRONG}`}>+ match: {q}</span>)}
                        {t.add_exclude_keywords.map((q) => <span key={`ex${q}`} className={`badge ${SKIP}`}>+ skip: {q}</span>)}
                      </div>
                    </div>
                    {t.applied ? (
                      <span className="badge bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300">✓ Applied</span>
                    ) : (
                      <button className="btn-ghost" disabled={tweak.isPending} onClick={() => tweak.mutate(i)}>Apply</button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {!plan.profiles.length && !plan.tweaks.length && <p className="muted text-sm">Your searches already cover your profile well: nothing to add.</p>}
        </>
      )}
    </section>
  );
}

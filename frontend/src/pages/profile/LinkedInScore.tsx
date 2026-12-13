import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { BigScore, Meter, PRIORITY_STYLE, when } from "./kit";
import type { LinkedInAnswers, LinkedInCard } from "./types";

const SECTION: Record<string, string> = {
  headline: "Headline", about: "About", experience: "Experience", skills: "Skills", featured: "Featured",
  visuals: "Photo and banner", credibility: "Credibility",
};
const SEVERITY: Record<string, string> = { high: "High", medium: "Medium", low: "Low" };

/** Deterministic scorecard of the LinkedIn export (no AI): the "before", and the "after" once a plan exists. */
export function LinkedInScorecard() {
  const qc = useQueryClient();
  const card = useQuery({ queryKey: ["optimizer", "linkedin"], queryFn: () => api.get<LinkedInCard>("/optimizer/linkedin"), retry: false });
  const [showAll, setShowAll] = useState(false);
  const c = card.data;
  if (card.error) return <ErrorBox error={card.error} />;
  if (!c) return null;
  const after = Object.fromEntries((c.projected?.scorecard ?? []).map((s) => [s.section, s.score]));
  const fixes = showAll ? c.score.fixes : c.score.fixes.slice(0, 6);
  const previous = c.history.length > 1 ? c.history[c.history.length - 2] : null;

  return (
    <div className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Section-by-section diagnosis</h2>
          <p className="muted mt-1">
            Fixed rules over your exported PDF ({c.source}), weighted for a job search: experience weighs the most. Sections the PDF does
            not show are only scored from your answers below; if you do not answer, they are left out, not counted as zero.
          </p>
        </div>
        <div className="text-right">
          <BigScore score={c.score.overall} caption={c.projected ? `with the changes: ${c.projected.overall}` : "current score"} />
          {previous && <p className="muted text-xs">Previous export: {previous.overall} ({when(previous.date)})</p>}
        </div>
      </div>

      <div className="grid gap-x-8 gap-y-3 md:grid-cols-2">
        {c.score.scorecard.map((s) => (
          <Meter key={s.section} label={<>{SECTION[s.section] ?? s.section} <span className="muted text-xs">· weight {s.weight}</span></>} score={s.score} after={after[s.section]} />
        ))}
      </div>
      {!!c.score.not_assessed.length && (
        <p className="muted text-xs">Not assessed (missing data): {c.score.not_assessed.map((s) => SECTION[s] ?? s).join(", ")}</p>
      )}
      {!c.score.keywords.length && (
        <p className="text-xs text-amber-700 dark:text-amber-400">No target terms: add title keywords to your search profiles to check the headline, "About" and skills.</p>
      )}

      {!!c.score.fixes.length && (
        <div className="space-y-2 text-sm">
          <h3 className="font-semibold">Fixes by priority</h3>
          {fixes.map((f) => (
            <div key={f.id} className="rounded-xl border border-slate-200 p-2.5 dark:border-slate-800">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`badge ${PRIORITY_STYLE[f.severity]}`}>{SEVERITY[f.severity]}</span>
                <span className="muted text-xs">{SECTION[f.section]}</span>
                <b className="font-medium">{f.problem}</b>
              </div>
              <p className="muted mt-1 text-xs">Evidence: {f.evidence}</p>
              <p className="mt-0.5 text-emerald-700 dark:text-emerald-400">→ {f.fix}</p>
            </div>
          ))}
          {c.score.fixes.length > 6 && (
            <button className="btn-ghost !h-8 text-xs" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Show less" : `Show all ${c.score.fixes.length}`}
            </button>
          )}
        </div>
      )}
      <Questionnaire answers={c.answers} onSaved={(data) => qc.setQueryData(["optimizer", "linkedin"], data)} />
    </div>
  );
}

type Tri = boolean | null | undefined;

function Questionnaire({ answers, onSaved }: { answers: LinkedInAnswers; onSaved: (c: LinkedInCard) => void }) {
  const [a, setA] = useState<LinkedInAnswers>(answers);
  useEffect(() => setA(answers), [answers]);
  const save = useMutation({ mutationFn: () => api.put<LinkedInCard>("/optimizer/linkedin/answers", a), onSuccess: onSaved });
  const tri = (k: keyof LinkedInAnswers, label: string) => (
    <label className="text-sm">
      <span className="label">{label}</span>
      <select className="input" value={a[k] == null ? "" : String(a[k])}
        onChange={(e) => setA({ ...a, [k]: e.target.value === "" ? null : e.target.value === "true" })}>
        <option value="">— unanswered —</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    </label>
  );
  const num = (k: keyof LinkedInAnswers, label: string) => (
    <label className="text-sm">
      <span className="label">{label}</span>
      <input className="input" type="number" min={0} value={(a[k] as number | null | undefined) ?? ""}
        onChange={(e) => setA({ ...a, [k]: e.target.value === "" ? null : Number(e.target.value) })} />
    </label>
  );
  const banner = a.banner_custom as Tri;
  return (
    <details className="rounded-xl bg-slate-100 p-3 dark:bg-slate-800/60">
      <summary className="cursor-pointer text-sm font-medium">What the PDF does not show (check it on your profile, on mobile)</summary>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tri("photo", "Recent profile photo, just you?")}
        {tri("banner_custom", "Custom banner (not the default)?")}
        {banner && tri("banner_states_value", "Does the banner say what you do?")}
        {num("featured_count", "Items in \"Featured\"")}
        {!!a.featured_count && tri("featured_has_project", "Is any of them a project or case study?")}
        {num("recommendations", "Recommendations received")}
        {!!a.recommendations && tri("recent_specific_recommendation", "Any recent and specific one?")}
      </div>
      <button className="btn-primary mt-3" disabled={save.isPending} onClick={() => save.mutate()}>Save and recalculate</button>
      <ErrorBox error={save.error} />
    </details>
  );
}

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { BigScore, CopyButton, KeywordChips, Meter, PriorityBadge, TextBlock, Warnings, useSaved, when } from "./kit";
import type { AtsCheck, BulletRewrite, Competency, CvReviewRecord } from "./types";

const STATUS: Record<AtsCheck["status"], string> = { pass: "✓", warn: "!", fail: "✕" };
const STATUS_STYLE: Record<AtsCheck["status"], string> = {
  pass: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300",
  warn: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  fail: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
};
const MISSING: Record<string, string> = { action: "action verb", technical: "technical what", scale: "scale/impact", technology: "technology" };
const WHERE: Record<string, string> = { summary: "Summary", skills: "Skills", experience: "Experience", projects: "Projects" };

export function CvReviewPanel() {
  const { data, run } = useSaved<CvReviewRecord>("/optimizer/cv", "cv");
  const qc = useQueryClient();
  const skills = useMutation({
    mutationFn: (competencies: Competency[]) => api.post("/optimizer/cv/skills", { competencies }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["candidate"] }),
  });
  const r = data?.review;

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Technical and ATS analysis</h2>
          <p className="muted mt-1">
            Checks what an ATS can read from your CV and which keywords from your search profiles it finds, and reviews it like a
            technical recruiter: skills by category, bullets with the formula verb + technical what + scale + technology, and projects.
            {data && ` Last analysis: ${when(data.created_at)} (${data.model}).`}
          </p>
        </div>
        <button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate({})}>
          {run.isPending ? "Analyzing…" : data ? "Analyze again" : "Analyze CV"}
        </button>
      </div>
      <ErrorBox error={run.error} />

      {data && r && (
        <>
          <div className="grid gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
            <div className="card space-y-4">
              <BigScore score={data.ats.overall} caption="ATS compatibility" />
              <Meter label="Format and structure" score={data.ats.format_score} />
              {data.ats.keywords.score != null && <Meter label="Target keywords" score={data.ats.keywords.score} />}
              <p className="muted text-xs">Analyzed: {data.ats.source}</p>
            </div>
            <div className="card space-y-3">
              <ul className="space-y-1.5 text-sm">
                {data.ats.checks.map((c) => (
                  <li key={c.id} className="flex items-start gap-2">
                    <span className={`badge !px-1.5 ${STATUS_STYLE[c.status]}`}>{STATUS[c.status]}</span>
                    <span><b className="font-medium">{c.label}</b>{c.detail && <span className="muted"> · {c.detail}</span>}</span>
                  </li>
                ))}
              </ul>
              <KeywordChips match={data.ats.keywords} />
            </div>
          </div>

          <div className="card space-y-2 text-sm">
            <h3 className="font-semibold">Verdict</h3>
            <p>{r.summary}</p>
            {!!r.section_order.length && <p className="muted">Recommended order: {r.section_order.join(" → ")}</p>}
          </div>

          {!!r.ats_fixes.length && (
            <div className="card space-y-2 text-sm">
              <h3 className="font-semibold">ATS fixes</h3>
              {r.ats_fixes.map((f, i) => (
                <div key={i} className="flex gap-2 border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
                  <PriorityBadge priority={f.priority} />
                  <span><b className="font-medium">{f.issue}</b> <span className="text-emerald-700 dark:text-emerald-400">→ {f.fix}</span></span>
                </div>
              ))}
            </div>
          )}

          {!!r.bullet_rewrites.length && (
            <div className="space-y-3">
              <h3 className="section-title">Rewritten bullets</h3>
              <p className="muted -mt-2">
                Edit the text if needed, fill in the [..] placeholders with real data or remove them, and apply it to your profile. Then "Regenerate
                from profile" updates the PDF.
              </p>
              {r.bullet_rewrites.map((b, i) => <BulletCard key={`${data.created_at}-${i}`} bullet={b} warnings={data.warnings.bullets[String(i)]} />)}
            </div>
          )}

          {!!r.skills.length && (
            <div className="card space-y-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">Skills reorganized by category</h3>
                <button className="btn-ghost" disabled={skills.isPending || skills.isSuccess} onClick={() => skills.mutate(r.skills)}>
                  {skills.isSuccess ? "✓ Applied to profile" : "Apply to profile"}
                </button>
              </div>
              <Warnings items={data.warnings.skills} />
              <ul className="space-y-1">{r.skills.map((c) => <li key={c.category}><b>{c.category}:</b> {c.items}</li>)}</ul>
              <ErrorBox error={skills.error} />
            </div>
          )}

          {!!r.keyword_placements.length && (
            <div className="card space-y-2 text-sm">
              <h3 className="font-semibold">Where to place the keywords</h3>
              {r.keyword_placements.map((k, i) => (
                <div key={i} className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
                  <span><span className="badge bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200">{k.keyword}</span> <span className="muted">{WHERE[k.where] ?? k.where}:</span> {k.suggestion}</span>
                  <CopyButton text={k.suggestion} />
                </div>
              ))}
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            {!!r.projects.length && (
              <div className="card space-y-3 text-sm">
                <h3 className="font-semibold">Projects to feature</h3>
                {r.projects.map((p) => (
                  <div key={p.name}>
                    <p className="muted mb-1"><b className="text-slate-800 dark:text-slate-200">{p.name}</b> · {p.why}</p>
                    <TextBlock label="CV entry" text={p.entry} copy />
                  </div>
                ))}
              </div>
            )}
            {!!r.gaps.length && (
              <div className="card space-y-2 text-sm">
                <h3 className="font-semibold">Technical gaps</h3>
                <p className="muted">Terms your targets look for that your sources do not back up: they are not added to the CV.</p>
                {r.gaps.map((g) => <p key={g.skill}><b>{g.skill}</b> → {g.how_to_address}</p>)}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function BulletCard({ bullet, warnings }: { bullet: BulletRewrite; warnings?: string[] }) {
  const qc = useQueryClient();
  const [text, setText] = useState(bullet.improved);
  const apply = useMutation({
    mutationFn: () => api.post("/optimizer/cv/bullet", { role: bullet.role, current: bullet.current, improved: text }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["candidate"] }),
  });
  const placeholder = /\[[^\]]*\]/.test(text);
  return (
    <div className={`card space-y-2 text-sm ${apply.isSuccess ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b>{bullet.role}</b>
        {bullet.missing.map((m) => <span key={m} className="badge bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300">was missing: {MISSING[m] ?? m}</span>)}
      </div>
      <TextBlock label="Now" text={bullet.current} muted />
      <textarea className="input min-h-20" value={text} onChange={(e) => setText(e.target.value)} />
      <Warnings items={warnings} />
      <div className="flex flex-wrap items-center gap-2">
        <CopyButton text={text} />
        <button className="btn-primary !h-7 !px-2.5 text-xs" disabled={placeholder || apply.isPending || apply.isSuccess} onClick={() => apply.mutate()}
          title={placeholder ? "Fill in or remove the [..] placeholders first" : "Replaces the bullet in your profile"}>
          {apply.isSuccess ? "✓ Applied" : "Apply to profile"}
        </button>
        {placeholder && <span className="muted text-xs">Fill in or remove the [..] placeholders to apply it.</span>}
      </div>
      <ErrorBox error={apply.error} />
    </div>
  );
}

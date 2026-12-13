import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { RunLog } from "../../components/RunLog";
import { Empty, ErrorBox } from "../../components/ui";
import { api, fileUrl } from "../../lib/api";
import { CaseStudies } from "./CaseStudies";
import { CvReviewPanel } from "./CvReview";
import { CvStudio } from "./CvStudio";
import { TextBlock } from "./kit";
import { LinkedInScorecard } from "./LinkedInScore";
import { when, type LinkedInChange, type LinkedInPlan, type PortfolioPlan, type ProfileResponse } from "./types";

function useCandidate() {
  return useQuery({ queryKey: ["candidate"], queryFn: () => api.get<ProfileResponse>("/candidate") });
}

function usePlan<T>(channel: "linkedin" | "portfolio") {
  const qc = useQueryClient();
  const plan = useQuery({
    queryKey: ["plan", channel],
    queryFn: () => api.get<T>(`/candidate/plans/${channel}`).catch(() => null),
  });
  const make = useMutation({
    mutationFn: () => api.post<T>(`/candidate/plans/${channel}`),
    onSuccess: (data) => {
      qc.setQueryData(["plan", channel], data);
      // The LinkedIn scorecard projects the plan's changes
      qc.invalidateQueries({ queryKey: ["optimizer"] });
    },
  });
  return { plan: plan.data ?? null, make };
}

/** Done marks, kept in this browser only; a new plan (different fingerprint) starts clean. */
function useDone(key: string) {
  const read = (): string[] => {
    try {
      return JSON.parse(localStorage.getItem(key) ?? "[]");
    } catch {
      return [];
    }
  };
  const [done, setDone] = useState<string[]>(read);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => setDone(read()), [key]);
  const toggle = (id: string) => {
    const next = done.includes(id) ? done.filter((x) => x !== id) : [...done, id];
    setDone(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* storage unavailable */
    }
  };
  return { done, toggle };
}

function fingerprint(plan: unknown): string {
  const text = JSON.stringify(plan ?? "");
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0;
  return String(h);
}

function pageUrl(site: string, page: string): string | null {
  try {
    return new URL(page.startsWith("http") ? page : page || "/", site.startsWith("http") ? site : `https://${site}`).href;
  } catch {
    return null;
  }
}

function NeedsProfile() {
  return <Empty>First generate or fill in your profile in the "Profile" tab: this section is aligned with it.</Empty>;
}

// --- CV ---

export function CvTab() {
  const data = useCandidate();
  const qc = useQueryClient();
  const [runId, setRunId] = useState<number | null>(null);
  const apply = useMutation({ mutationFn: () => api.post<{ run_id: number }>("/candidate/apply"), onSuccess: (r) => setRunId(r.run_id) });
  // cv_pdf_at has minute precision: a local stamp reloads the preview after every render
  const [stamp, setStamp] = useState(0);
  const st = data.data?.status;
  if (!st) return <ErrorBox error={data.error} />;
  if (!st.exists) return <NeedsProfile />;
  const rendered = () => {
    setStamp(Date.now());
    qc.invalidateQueries({ queryKey: ["candidate"] });
  };

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">Master CV</h2>
          <p className="muted">
            Generated from your profile (cv/main_example.tex). It is the base /apply and /redraft start from for each posting.
            {st.cv_pdf_at && ` Compiled on ${when(st.cv_pdf_at)}`}
            {st.cv_pages != null && ` · ${st.cv_pages} ${st.cv_pages === 1 ? "page" : "pages"}`}
            {st.cv_pdf_at && "."}
          </p>
          {st.dirty && <p className="mt-1 text-sm text-amber-700 dark:text-amber-400">Your profile has changes that are not in this PDF yet.</p>}
          {!!st.cv_layout?.length && (
            <details className="mt-1 text-sm text-amber-700 dark:text-amber-400">
              <summary className="cursor-pointer">{st.cv_layout.length} layout warnings</summary>
              <ul className="list-disc pl-5">{st.cv_layout.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </details>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {st.cv_pdf && <a className="btn-ghost" href={fileUrl(st.cv_pdf)} download="CV.pdf">Download PDF</a>}
          <button className="btn-primary" disabled={!!runId || apply.isPending} onClick={() => apply.mutate()}>
            {st.cv_pdf ? "Regenerate from profile" : "Generate PDF"}
          </button>
        </div>
      </div>
      <ErrorBox error={apply.error} />
      {runId && (
        <div className="card">
          <RunLog runId={runId} compact onEnd={() => { setRunId(null); rendered(); }} />
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <CvStudio onRendered={rendered} />
        {st.cv_pdf ? (
          <iframe
            key={`${st.cv_pdf_at}-${stamp}`}
            title="Master CV"
            src={`${fileUrl(st.cv_pdf)}&t=${encodeURIComponent(`${st.cv_pdf_at}-${stamp}`)}#view=FitH`}
            className="h-[80vh] w-full rounded-2xl border border-slate-200 bg-slate-100 dark:border-slate-800 dark:bg-slate-800"
          />
        ) : (
          <Empty>No PDF yet: click "Generate PDF" or ask the chat.</Empty>
        )}
      </div>
      <CvReviewPanel />
    </div>
  );
}

// --- LinkedIn ---

const AREA_LABEL: Record<string, string> = {
  headline: "Headline", about: "About", experience: "Experience", education: "Education", skills: "Skills",
  projects: "Projects", certifications: "Licenses and certifications", languages: "Languages", featured: "Featured", other: "Other",
};
const ACTION_LABEL: Record<string, string> = { replace: "Replace", add: "Add", remove: "Remove" };
const APPLIED_LABEL: Record<string, string> = { applied: "applied by Claude", skipped: "already there", failed: "failed" };
const DETAILS: Record<string, string> = {
  experience: "experience", education: "education", skills: "skills", projects: "projects",
  certifications: "certifications", languages: "languages", featured: "featured",
};

function linkedinUrl(profileUrl: string, area: string): string {
  const slug = profileUrl.match(/linkedin\.com\/in\/([^/?#]+)/i)?.[1];
  const base = slug ? `https://www.linkedin.com/in/${slug}/` : "https://www.linkedin.com/in/me/";
  return DETAILS[area] ? `${base}details/${DETAILS[area]}/` : base;
}

function claudePrompt(profileUrl: string, changes: LinkedInChange[]): string {
  const list = changes.map((c, i) => {
    const where = `${AREA_LABEL[c.area] ?? c.area}${c.target ? ` (${c.target})` : ""}`;
    const what = c.action === "remove" ? "Remove this content" : c.action === "add" ? "Add" : "Replace with";
    return `${i + 1}. [${where}] ${what}:\n${c.action === "remove" ? c.current : c.proposed}`;
  }).join("\n\n");
  return `Help me update my LinkedIn profile (${profileUrl || "my profile"}) with the changes below.

Rules:
- Work only on my LinkedIn profile, in this tab.
- For each change, show me the current text and the proposed text and wait for me to say "yes" before saving it.
- Do not change anything that is not in the list. Do not publish posts, send messages or invitations, or change account settings.
- If a screen does not match what you expect, stop and ask me.

Changes:

${list}`;
}

interface LinkedInApplied { applied: Record<string, { status: "applied" | "skipped" | "failed"; note: string; at: string }>; runs: { at: string; status: string; summary: string; cost: number | null; pending: string[] }[] }

export function LinkedInTab() {
  const data = useCandidate();
  const qc = useQueryClient();
  const { plan, make } = usePlan<LinkedInPlan>("linkedin");
  const { done: localDone, toggle } = useDone(`jobpilot-linkedin-done:${fingerprint(plan)}`);
  const applied = useQuery({ queryKey: ["linkedin-applied", fingerprint(plan)], queryFn: () => api.get<LinkedInApplied>("/automation/linkedin"), enabled: !!plan });
  const [autoRun, setAutoRun] = useState<number | null>(null);
  const auto = useMutation({
    mutationFn: (backend: "chrome" | "agent") => api.post<{ run_id: number }>("/automation/linkedin", { backend }),
    onSuccess: (r) => setAutoRun(r.run_id),
  });
  const agentDone = Object.entries(applied.data?.applied ?? {}).filter(([, v]) => v.status !== "failed").map(([k]) => k);
  const done = [...new Set([...localDone, ...agentDone])];
  const [copied, setCopied] = useState(false);
  const profile = data.data?.profile;
  if (!data.data) return <ErrorBox error={data.error} />;
  if (!profile) return <NeedsProfile />;
  const profileUrl = profile.identity.linkedin;
  const pending = plan?.changes.filter((_, i) => !done.includes(`${i}`)) ?? [];

  return (
    <div className="space-y-4">
      <LinkedInScorecard />
      <div className="card space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-2xl">
            <h2 className="font-semibold">Align LinkedIn with your profile</h2>
            <p className="muted mt-1">
              Compares your LinkedIn (the PDF exported in "Audit") with your profile and proposes each change ready to paste, resolving the
              diagnosis fixes: anchored headline, specialty and proof; "About" in five moves; experience as results.
              Apply them yourself or with Claude in Chrome, which asks for confirmation before saving each one.
            </p>
          </div>
          <button className="btn-primary" disabled={make.isPending} onClick={() => make.mutate()}>
            {make.isPending ? "Analyzing…" : plan ? "Analyze again" : "Propose changes"}
          </button>
        </div>
        <ErrorBox error={make.error} />
        <p className="text-xs text-slate-500 dark:text-slate-400">
          JobPilot does not edit LinkedIn on its own: its terms forbid automating the profile and could restrict your account.
          Export the PDF again after the changes so the next analysis starts from the real state.
        </p>
      </div>

      {plan && (
        <>
          {plan.notes && <p className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60">{plan.notes}</p>}
          {!!pending.length && (
            <div className="card space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="max-w-2xl">
                  <h3 className="font-semibold">Apply automatically with Claude</h3>
                  <p className="muted mt-1">
                    Claude types the {pending.length} pending changes into your profile, one by one, without asking, and records the outcome of
                    each. "In my Chrome" uses Claude in Chrome with your usual session (recommended for LinkedIn); "JobPilot's Chrome"
                    uses JobPilot's window, where you must have signed in to LinkedIn.
                  </p>
                </div>
                <div className="flex gap-2">
                  <button className="btn-primary" disabled={auto.isPending || autoRun != null} onClick={() => auto.mutate("chrome")}>In my Chrome</button>
                  <button className="btn-ghost" disabled={auto.isPending || autoRun != null} onClick={() => auto.mutate("agent")}>JobPilot's Chrome</button>
                </div>
              </div>
              <ErrorBox error={auto.error} />
              {autoRun && <RunLog runId={autoRun} compact onEnd={() => { setAutoRun(null); qc.invalidateQueries({ queryKey: ["linkedin-applied"] }); }} />}
              {applied.data?.runs.slice(-1).map((r) => (
                <p key={r.at} className="muted text-xs">Last pass: {r.status} · {r.summary}{r.cost ? ` · $${r.cost.toFixed(3)}` : ""}</p>
              ))}
            </div>
          )}
          {!!pending.length && (
            <div className="card flex flex-wrap items-center justify-between gap-3">
              <div className="max-w-2xl">
                <h3 className="font-semibold">Or review each change yourself, with Claude in Chrome</h3>
                <p className="muted mt-1">
                  Open your LinkedIn profile in Chrome, open the Claude extension and paste this brief with the {pending.length} pending changes.
                </p>
              </div>
              <div className="flex gap-2">
                <a className="btn-ghost" href={linkedinUrl(profileUrl, "headline")} target="_blank" rel="noreferrer">Open LinkedIn ↗</a>
                <button
                  className="btn-primary"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(claudePrompt(profileUrl, pending));
                      setCopied(true);
                      setTimeout(() => setCopied(false), 1800);
                    } catch {
                      /* clipboard blocked */
                    }
                  }}
                >
                  {copied ? "✓ Copied" : "Copy brief"}
                </button>
              </div>
            </div>
          )}
          <div className="space-y-3">
            {plan.changes.map((c, i) => (
              <ChangeCard
                key={i}
                done={done.includes(`${i}`)}
                onToggle={() => toggle(`${i}`)}
                title={<>{AREA_LABEL[c.area] ?? c.area}{c.target && <span className="text-slate-500"> · {c.target}</span>}</>}
                badge={applied.data?.applied[String(i)] ? `${ACTION_LABEL[c.action]} · ${APPLIED_LABEL[applied.data.applied[String(i)].status]}` : ACTION_LABEL[c.action]}
                why={applied.data?.applied[String(i)]?.note ? `${c.why} · Claude: ${applied.data.applied[String(i)].note}` : c.why}
                actions={<a className="btn-ghost !h-8 text-xs" href={linkedinUrl(profileUrl, c.area)} target="_blank" rel="noreferrer">Edit on LinkedIn ↗</a>}
              >
                <div className={`grid gap-3 ${c.current && c.action !== "add" ? "lg:grid-cols-2" : ""}`}>
                  {c.current && c.action !== "add" && <TextBlock label="Now" text={c.current} muted />}
                  {c.action !== "remove" && <TextBlock label="Proposed" text={c.proposed} copy />}
                </div>
              </ChangeCard>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

// --- portfolio ---

const PRIORITY: Record<string, string> = {
  high: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300",
  low: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
};
const PRIORITY_LABEL: Record<string, string> = { high: "High", medium: "Medium", low: "Low" };

function portfolioBrief(site: string, plan: PortfolioPlan): string {
  const items = plan.changes.map((c, i) =>
    `${i + 1}. **${c.page} - ${c.area}** (${PRIORITY_LABEL[c.priority]}): ${c.change}${c.suggested_text ? `\n   Text:\n   > ${c.suggested_text.replace(/\n/g, "\n   > ")}` : ""}`,
  ).join("\n");
  return `# Changes for the portfolio ${site}\n\n${plan.summary}\n\n${items}\n\nUse only these texts and facts; do not invent achievements or figures.`;
}

export function PortfolioTab() {
  const data = useCandidate();
  const { plan, make } = usePlan<PortfolioPlan>("portfolio");
  const { done, toggle } = useDone(`jobpilot-portfolio-done:${fingerprint(plan)}`);
  const [copied, setCopied] = useState(false);
  const profile = data.data?.profile;
  if (!data.data) return <ErrorBox error={data.error} />;
  if (!profile) return <NeedsProfile />;
  const site = profile.identity.website;

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Align your portfolio with your profile</h2>
          <p className="muted mt-1">
            Reads your portfolio{site ? ` (${site})` : ""} and tells you what to change on each page, with the texts ready. You can hand the
            full list to whoever maintains it, or to an agent in the portfolio's repository.
          </p>
        </div>
        <div className="flex gap-2">
          {plan && (
            <button
              className="btn-ghost"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(portfolioBrief(site, plan));
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1800);
                } catch {
                  /* clipboard blocked */
                }
              }}
            >
              {copied ? "✓ Copied" : "Copy instructions (Markdown)"}
            </button>
          )}
          <button className="btn-primary" disabled={make.isPending} onClick={() => make.mutate()}>
            {make.isPending ? "Analyzing…" : plan ? "Analyze again" : "Analyze portfolio"}
          </button>
        </div>
      </div>
      <ErrorBox error={make.error} />
      {plan && (
        <>
          <p className="rounded-xl bg-slate-100 p-3 text-sm dark:bg-slate-800/60">{plan.summary}</p>
          <div className="space-y-3">
            {plan.changes.map((c, i) => (
              <ChangeCard
                key={i}
                done={done.includes(`${i}`)}
                onToggle={() => toggle(`${i}`)}
                title={<>{c.page}<span className="text-slate-500"> · {c.area}</span></>}
                badge={PRIORITY_LABEL[c.priority]}
                badgeStyle={PRIORITY[c.priority]}
                why={c.why}
                actions={site && pageUrl(site, c.page) ? <a className="btn-ghost !h-8 text-xs" href={pageUrl(site, c.page)!} target="_blank" rel="noreferrer">View page ↗</a> : null}
              >
                <p className="text-sm">{c.change}</p>
                {c.suggested_text && <div className="mt-2"><TextBlock label="Suggested text" text={c.suggested_text} copy /></div>}
              </ChangeCard>
            ))}
          </div>
        </>
      )}
      <CaseStudies />
    </div>
  );
}

// --- shared ---

function ChangeCard({ title, badge, badgeStyle, why, done, onToggle, actions, children }: {
  title: ReactNode;
  badge?: string;
  badgeStyle?: string;
  why: string;
  done: boolean;
  onToggle: () => void;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={`card space-y-3 transition-opacity ${done ? "opacity-55" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <label className="flex cursor-pointer items-center gap-2.5 font-medium">
          <input type="checkbox" checked={done} onChange={onToggle} />
          <span className={done ? "line-through" : ""}>{title}</span>
          {badge && <span className={`badge ${badgeStyle ?? "bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200"}`}>{badge}</span>}
        </label>
        {actions}
      </div>
      {children}
      <p className="text-xs text-slate-500 dark:text-slate-400">{why}</p>
    </div>
  );
}

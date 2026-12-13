import { ErrorBox } from "../../components/ui";
import { BigScore, CopyButton, Meter, PriorityBadge, TextBlock, Warnings, download, useSaved, when } from "./kit";
import type { GitHubPlanRecord } from "./types";

const CATEGORY: Record<string, string> = { readme: "Profile README", metadata: "Profile details", pinned: "Pinned repos", activity: "Activity" };
const FIELD: Record<string, string> = {
  name: "Name", bio: "Bio", company: "Company", location: "Location", website: "Website", social: "Social", status: "Status", photo: "Photo", settings: "Settings",
};

export function GitHubTab() {
  const { data, run } = useSaved<GitHubPlanRecord>("/optimizer/github", "github");
  const p = data?.plan;
  const user = data?.username;

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="font-semibold">Optimize your GitHub profile</h2>
          <p className="muted mt-1">
            Scores profile README, details, pinned repos and activity (4 × 10, via the GitHub API) and proposes a bio, README, what to pin and what to
            fix in each repo, using only facts from your sources. JobPilot changes nothing on GitHub: you copy and publish.
            {data && ` Last analysis: ${when(data.created_at)} (${data.model}).`}
          </p>
        </div>
        <button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate({})}>
          {run.isPending ? "Analyzing…" : data ? "Analyze again" : "Analyze GitHub"}
        </button>
      </div>
      <ErrorBox error={run.error} />

      {data && p && (
        <>
          <div className="grid gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
            <div className="card space-y-3">
              <BigScore score={data.score.total} max={40} caption={`@${user}`} />
              {Object.entries(data.score.scores).map(([k, v]) => <Meter key={k} label={CATEGORY[k] ?? k} score={v} max={10} />)}
              {!data.score.pinned_known && <p className="muted text-xs">Without GITHUB_TOKEN pinned repos are not read: your top 6 repos are evaluated.</p>}
            </div>
            <div className="card space-y-2 text-sm">
              <p>{p.summary}</p>
              {data.score.findings.map((f, i) => (
                <div key={i} className="flex gap-2 border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
                  <PriorityBadge priority={f.severity} />
                  <span><span className="muted text-xs">{CATEGORY[f.category]} ·</span> <b className="font-medium">{f.problem}</b> <span className="text-emerald-700 dark:text-emerald-400">→ {f.fix}</span></span>
                </div>
              ))}
            </div>
          </div>
          <Warnings items={data.warnings} />

          <div className="card space-y-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">Bio <span className="muted font-normal">({p.bio.length}/160)</span></h3>
              <a className="btn-ghost !h-8 text-xs" href="https://github.com/settings/profile" target="_blank" rel="noreferrer">Edit profile ↗</a>
            </div>
            <TextBlock label="Proposed bio" text={p.bio} copy />
          </div>

          <div className="card space-y-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">Profile README</h3>
              <div className="flex gap-2">
                <CopyButton text={p.readme} />
                <button className="btn-ghost !h-7 !px-2.5 text-xs" onClick={() => download("README.md", p.readme)}>Download README.md</button>
                <a className="btn-ghost !h-7 !px-2.5 text-xs" href={`https://github.com/${user}/${user}`} target="_blank" rel="noreferrer">{user}/{user} ↗</a>
              </div>
            </div>
            <p className="muted">It goes in the public repository <code>{user}/{user}</code>; if it does not exist, create it with that exact name.</p>
            <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-slate-100 p-3 font-mono text-xs dark:bg-slate-800/60">{p.readme}</pre>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            {!!p.pinned.length && (
              <div className="card space-y-2 text-sm">
                <h3 className="font-semibold">Repos to pin</h3>
                <ol className="list-decimal space-y-1 pl-5">
                  {p.pinned.map((r) => <li key={r.repo}><a className="font-medium text-indigo-700 hover:underline dark:text-indigo-300" href={`https://github.com/${user}/${r.repo}`} target="_blank" rel="noreferrer">{r.repo}</a> · {r.why}</li>)}
                </ol>
                <p className="muted text-xs">On your profile: "Customize your pins".</p>
              </div>
            )}
            {!!p.metadata.length && (
              <div className="card space-y-2 text-sm">
                <h3 className="font-semibold">Profile details</h3>
                {p.metadata.map((m, i) => (
                  <div key={i} className="flex items-start justify-between gap-2">
                    <span><b>{FIELD[m.field] ?? m.field}:</b> {m.value} <span className="muted text-xs">· {m.why}</span></span>
                    <CopyButton text={m.value} />
                  </div>
                ))}
              </div>
            )}
          </div>

          {!!p.repo_fixes.length && (
            <div className="space-y-3">
              <h3 className="section-title">Fixes per repository</h3>
              <div className="grid gap-3 lg:grid-cols-2">
                {p.repo_fixes.map((r) => (
                  <div key={r.repo} className="card space-y-2 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <b>{r.repo}</b>
                      <a className="btn-ghost !h-7 !px-2.5 text-xs" href={`https://github.com/${user}/${r.repo}`} target="_blank" rel="noreferrer">Open ↗</a>
                    </div>
                    {r.description && <TextBlock label={'Description ("About")'} text={r.description} copy />}
                    {!!r.topics.length && <div className="flex flex-wrap gap-1">{r.topics.map((t) => <span key={t} className="badge bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200">{t}</span>)}</div>}
                    {!!r.readme_gaps.length && <ul className="muted list-disc pl-5">{r.readme_gaps.map((g, i) => <li key={i}>README: {g}</li>)}</ul>}
                  </div>
                ))}
              </div>
            </div>
          )}

          {!!p.next_steps.length && (
            <div className="card text-sm">
              <h3 className="mb-2 font-semibold">Next steps</h3>
              <ol className="list-decimal space-y-1 pl-5">{p.next_steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
            </div>
          )}
        </>
      )}
    </div>
  );
}

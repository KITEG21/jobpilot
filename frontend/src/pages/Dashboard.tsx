import { useQuery } from "@tanstack/react-query";
import type { ComponentType, SVGProps } from "react";
import { Link } from "react-router-dom";
import { IconArrowRight, IconBriefcase, IconKanban, IconSend, IconSparkles } from "../components/icons";
import { ErrorBox, PageHeader, ScoreBadge } from "../components/ui";
import { api, type Job, type TrackerRow } from "../lib/api";

interface Dashboard {
  funnel: Record<string, number>;
  jobs: { by_status: Record<string, number>; open_by_portal: Record<string, number> };
  closing_soon: Job[];
  top_ranked: Job[];
  open_applications: TrackerRow[];
  next_scheduled: Record<string, string>;
}

const FUNNEL = ["drafted", "applied", "interview", "offer", "hired", "rejected", "no_response", "withdrawn"];
const FUNNEL_STYLE: Record<string, string> = {
  drafted: "bg-slate-400",
  applied: "bg-sky-500",
  interview: "bg-indigo-500",
  offer: "bg-violet-500",
  hired: "bg-emerald-500",
  rejected: "bg-red-400",
  no_response: "bg-amber-400",
  withdrawn: "bg-slate-300 dark:bg-slate-600",
};

export default function DashboardPage() {
  const { data, error } = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get<Dashboard>("/dashboard") });
  const ws = useQuery({ queryKey: ["workspace"], queryFn: () => api.get<{ path: string; ok: boolean; error: string | null }>("/settings/workspace") });

  return (
    <div className="space-y-6">
      <PageHeader title="Panel" subtitle={ws.data ? `Workspace: ${ws.data.path}` : undefined} />
      {ws.data && !ws.data.ok && <ErrorBox error={ws.data.error} />}
      <ErrorBox error={error} />
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            <Stat label="Ofertas nuevas" value={data.jobs.by_status.new ?? 0} to="/ofertas" icon={IconBriefcase} tone="sky" />
            <Stat label="Rankeadas" value={data.jobs.by_status.ranked ?? 0} to="/ofertas" icon={IconSparkles} tone="violet" />
            <Stat label="Aplicaciones abiertas" value={(data.funnel.applied ?? 0) + (data.funnel.interview ?? 0)} to="/pipeline" icon={IconSend} tone="indigo" />
            <Stat label="Borradores sin enviar" value={data.funnel.drafted ?? 0} to="/pipeline" icon={IconKanban} tone="amber" />
          </div>

          <Funnel funnel={data.funnel} />

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="card">
              <h2 className="section-title">Mejor rankeadas</h2>
              <JobList jobs={data.top_ranked} empty="Aún no hay ofertas con 60+ puntos." />
            </div>
            <div className="card">
              <h2 className="section-title">Cierran en 7 días</h2>
              <JobList jobs={data.closing_soon} empty="Nada cierra esta semana." showDeadline />
            </div>
          </div>

          <div className="card">
            <h2 className="section-title">Ofertas abiertas por portal</h2>
            <div className="flex flex-wrap gap-2">
              {Object.entries(data.jobs.open_by_portal).sort((a, b) => b[1] - a[1]).map(([p, n]) => (
                <span key={p} className="badge bg-slate-100 py-1 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                  {p} <span className="font-semibold tabular-nums text-slate-900 dark:text-white">{n}</span>
                </span>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

const TONES = {
  sky: "bg-sky-50 text-sky-600 dark:bg-sky-500/15 dark:text-sky-300",
  violet: "bg-violet-50 text-violet-600 dark:bg-violet-500/15 dark:text-violet-300",
  indigo: "bg-indigo-50 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300",
  amber: "bg-amber-50 text-amber-600 dark:bg-amber-500/15 dark:text-amber-300",
};

function Stat({ label, value, to, icon: Icon, tone }: { label: string; value: number; to: string; icon: ComponentType<SVGProps<SVGSVGElement>>; tone: keyof typeof TONES }) {
  return (
    <Link to={to} className="card-interactive group block">
      <div className="flex items-start justify-between">
        <div className={`grid size-10 place-items-center rounded-xl text-lg ${TONES[tone]}`}>
          <Icon />
        </div>
        <IconArrowRight className="text-slate-300 transition-all duration-200 group-hover:translate-x-0.5 group-hover:text-indigo-500 dark:text-slate-600" />
      </div>
      <div className="mt-4 text-3xl font-semibold tracking-tight tabular-nums">{value}</div>
      <div className="muted mt-0.5">{label}</div>
    </Link>
  );
}

function Funnel({ funnel }: { funnel: Record<string, number> }) {
  const steps = FUNNEL.filter((s) => funnel[s]);
  const total = steps.reduce((n, s) => n + funnel[s], 0);
  return (
    <div className="card">
      <h2 className="section-title">Embudo del tracker</h2>
      {!total ? (
        <p className="muted">Aún no hay aplicaciones en el tracker.</p>
      ) : (
        <>
          <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
            {steps.map((s) => (
              <div key={s} className={`${FUNNEL_STYLE[s]} transition-all duration-500`} style={{ width: `${(funnel[s] / total) * 100}%` }} title={`${s}: ${funnel[s]}`} />
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2">
            {steps.map((s) => (
              <div key={s} className="flex items-center gap-2 text-sm">
                <span className={`size-2.5 rounded-full ${FUNNEL_STYLE[s]}`} />
                <span className="font-semibold tabular-nums">{funnel[s]}</span>
                <span className="muted">{s}</span>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function JobList({ jobs, empty, showDeadline }: { jobs: Job[]; empty: string; showDeadline?: boolean }) {
  if (!jobs.length) return <p className="muted">{empty}</p>;
  return (
    <ul className="-mx-2 space-y-0.5">
      {jobs.map((j) => (
        <li key={j.key} className="flex items-center justify-between gap-3 rounded-xl px-2 py-2.5 transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <div className="min-w-0">
            <a href={j.url} target="_blank" rel="noreferrer" className="block truncate text-sm font-medium transition-colors hover:text-indigo-600 dark:hover:text-indigo-300">{j.title}</a>
            <div className="muted truncate">{j.company}{showDeadline && j.deadline ? ` · cierra ${j.deadline}` : ""}</div>
          </div>
          <ScoreBadge score={j.rank_score} verdict={j.rank_verdict} />
        </li>
      ))}
    </ul>
  );
}

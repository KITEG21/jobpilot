export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(message, res.status);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  del: <T>(path: string) => request<T>("DELETE", path),
};

// --- Types (mirror the backend) ---

export interface Job {
  key: string;
  title: string;
  company: string;
  url: string;
  location?: string | null;
  posted_date?: string | null;
  deadline?: string | null;
  salary?: string | null;
  remote?: "remote" | "hybrid" | "onsite" | null;
  employment_type?: string | null;
  /** Its row in the tracker (job_search_tracker.csv): drafted, applied, interview…; null when it has none */
  application?: string | null;
  first_seen?: string;
  fit?: "high" | "medium" | "low";
  status: string;
  portal?: string;
  source?: string;
  rank_score?: number;
  rank_verdict?: string;
  rank_date?: string;
  location_verdict?: string;
  language_gate?: string;
  language_note?: string;
  strengths?: string[];
  gaps?: string[];
  guard?: string;
  skip_reason?: string;
  last_fetch_error?: string;
  tracker?: TrackerRow | null;
}

export interface TrackerRow {
  id: number;
  date: string;
  company: string;
  sector: string;
  role: string;
  role_type: string;
  channel: string;
  status: string;
  contact_person: string;
  fit_rating: string;
  notes: string;
  cv_file: string;
  cover_letter_file: string;
  source: string;
  deadline: string;
  is_final: boolean;
}

export interface SearchProfile {
  id: number;
  name: string;
  description: string;
  queries: string[];
  title_keywords: string[];
  exclude_keywords: string[];
  location: string | null;
  remote_only: boolean;
  portals: string[];
  jobage_days: number;
  limit_per_query: number;
  schedule_hours: number;
  auto_rank: boolean;
  auto_rank_limit: number;
  min_score: number;
  cv_variant: string | null;
  active: boolean;
  last_run_at: string | null;
  job_count: number;
  open_count: number;
}

export type SearchProfileDraft = Omit<SearchProfile, "id" | "last_run_at" | "job_count" | "open_count">;

/** A search profile the AI proposes, ready to create (`added` once a profile with its name exists) */
export interface ProfileSuggestion {
  why: string;
  priority: "high" | "medium" | "low";
  profile: SearchProfileDraft;
  added: boolean;
}

/** A change the AI proposes to an existing search profile */
export interface ProfileTweak {
  profile_id: number;
  profile: string;
  reason: string;
  add_queries: string[];
  remove_queries: string[];
  add_title_keywords: string[];
  add_exclude_keywords: string[];
  applied: boolean;
}

export interface SearchSuggestions {
  created_at: string;
  model: string;
  assessment: string;
  profiles: ProfileSuggestion[];
  tweaks: ProfileTweak[];
}

export interface Portal {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  version: string | null;
  flags: string[];
  required_flags: string[];
  has_cli: boolean;
}

export type SourceKind = "json" | "rss" | "html" | "greenhouse" | "lever" | "ashby" | "workable";

export interface CustomSource {
  id: number;
  slug: string;
  name: string;
  kind: SourceKind;
  config: Record<string, unknown>;
  notes: string;
  enabled: boolean;
  last_run_at: string | null;
  last_count: number | null;
  last_error: string | null;
}

export interface ProviderInfo {
  id: string;
  label: string;
  kind: "api" | "cli";
  model: string | null;
  configured: boolean;
  detail: string;
}

export interface RunEvent {
  kind: "info" | "text" | "tool" | "result" | "error";
  text: string;
  t: number;
  session_id?: string;
  cost_usd?: number;
}

export interface Run {
  id: number;
  kind: string;
  title: string;
  provider: string | null;
  command: string | null;
  arguments: string | null;
  status: "running" | "succeeded" | "failed" | "cancelled";
  session_id: string | null;
  summary: Record<string, unknown> | null;
  started_at: string;
  finished_at: string | null;
  events?: RunEvent[];
}

export function startWorkflow(command: string, args = "", provider?: string, resume?: string) {
  return api.post<{ id: number }>("/runs/workflow", { command, arguments: args, provider, resume });
}

/** A posting added from its text alone: its link is a placeholder, with no page or form behind it. */
export function isTextOnly(url?: string | null) {
  return !!url && url.startsWith("https://jobpilot.local/");
}

export function fileUrl(path: string) {
  return `/api/tracker/file?path=${encodeURIComponent(path)}`;
}

// --- Tutor ---

export type TutorStatus = "todo" | "doing" | "done";
export type TutorPriority = "high" | "medium" | "low";

export interface TutorSkill {
  id: string;
  name: string;
  kind: "technology" | "pattern" | "practice";
  why: string;
  demand: string;
  level_now: "none" | "basic" | "working";
  priority: TutorPriority;
  weeks: number;
  learning_path: string[];
  experience_ideas: string[];
  resources: string[];
  status: TutorStatus;
}

export interface TutorProject {
  id: string;
  name: string;
  pitch: string;
  skills: string[];
  milestones: string[];
  deliverables: string[];
  difficulty: "easy" | "moderate" | "hard";
  weeks: number;
  cv_bullet: string;
  priority: TutorPriority;
  status: TutorStatus;
}

export interface TutorPlan {
  created_at: string;
  model: string;
  assessment: string;
  direction: string;
  skills: TutorSkill[];
  projects: TutorProject[];
}

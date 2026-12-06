export interface Identity {
  full_name: string;
  first_name: string;
  last_name: string;
  headline: string;
  location: string;
  location_note: string;
  email: string;
  phone: string;
  linkedin: string;
  github: string;
  website: string;
  status: string;
  linkedin_headline: string;
  cv_language: string;
}
export interface Competency { category: string; items: string }
export interface Experience { title: string; company: string; location: string; start: string; end: string; note: string; bullets: string[] }
export interface Project { name: string; stack: string; description: string; url: string }
export interface Education { degree: string; institution: string; location: string; start: string; end: string; details: string }
export interface Language { language: string; level: string; notes: string }
export interface Section { title: string; body: string; in_claude_md: boolean }

export interface Profile {
  identity: Identity;
  summary: string;
  competencies: Competency[];
  experience: Experience[];
  projects: Project[];
  education: Education[];
  languages: Language[];
  certifications: string[];
  publications: string[];
  awards: string[];
  references: string;
  sections: Section[];
}

export interface ProfileStatus {
  exists: boolean;
  saved_at: string | null;
  applied_at: string | null;
  dirty: boolean;
  drift: string[];
  cv_pdf: string | null;
  cv_pdf_at: string | null;
  linkedin_plan: boolean;
  portfolio_plan: boolean;
  cv_pages: number | null;
  cv_layout: string[] | null;
}

export interface ProfileResponse {
  profile: Profile | null;
  status: ProfileStatus;
}

export const EMPTY_PROFILE: Profile = {
  identity: {
    full_name: "", first_name: "", last_name: "", headline: "", location: "", location_note: "", email: "", phone: "",
    linkedin: "", github: "", website: "", status: "", linkedin_headline: "", cv_language: "English",
  },
  summary: "",
  competencies: [],
  experience: [],
  projects: [],
  education: [],
  languages: [],
  certifications: [],
  publications: [],
  awards: [],
  references: "Available upon request.",
  sections: [],
};

export interface LinkedInChange { area: string; target: string; action: "replace" | "add" | "remove"; current: string; proposed: string; why: string }
export interface LinkedInPlan { changes: LinkedInChange[]; notes: string }
export interface PortfolioChange { page: string; area: string; change: string; why: string; priority: "high" | "medium" | "low"; suggested_text: string }
export interface PortfolioPlan { summary: string; changes: PortfolioChange[] }

export const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");

// --- optimizer ---

export type Priority = "high" | "medium" | "low";
export interface KeywordMatch { rows: { term: string; count: number }[]; matched: number; total: number; score: number | null }
export interface AtsCheck { id: string; status: "pass" | "warn" | "fail"; label: string; detail: string }
export interface AtsReport { source: string; checks: AtsCheck[]; keywords: KeywordMatch; format_score: number; overall: number }
export interface BulletRewrite { role: string; current: string; improved: string; missing: string[] }
export interface CvReview {
  summary: string;
  section_order: string[];
  skills: Competency[];
  bullet_rewrites: BulletRewrite[];
  projects: { name: string; why: string; entry: string }[];
  ats_fixes: { issue: string; fix: string; priority: Priority }[];
  keyword_placements: { keyword: string; where: string; suggestion: string }[];
  gaps: { skill: string; how_to_address: string }[];
}
export interface CvReviewRecord {
  created_at: string;
  model: string;
  ats: AtsReport;
  review: CvReview;
  warnings: { bullets: Record<string, string[]>; skills: string[] };
}

export interface LinkedInFix { id: string; section: string; severity: Priority; problem: string; evidence: string; fix: string }
export interface LinkedInScore {
  overall: number;
  scorecard: { section: string; score: number; weight: number; findings: number; status: string }[];
  fixes: LinkedInFix[];
  not_assessed: string[];
  keywords: string[];
}
export interface LinkedInAnswers {
  photo?: boolean | null;
  banner_custom?: boolean | null;
  banner_states_value?: boolean | null;
  featured_count?: number | null;
  featured_has_project?: boolean | null;
  recommendations?: number | null;
  recent_specific_recommendation?: boolean | null;
}
export interface LinkedInCard {
  source: string;
  score: LinkedInScore;
  projected: LinkedInScore | null;
  history: { date: string; overall: number; sections: Record<string, number> }[];
  answers: LinkedInAnswers;
  parsed: { headline: string | null; about_chars: number; roles: number; top_skills: string[] | null; custom_url: string | null };
}

export interface GitHubScore {
  scores: Record<"readme" | "metadata" | "pinned" | "activity", number>;
  total: number;
  findings: { category: string; problem: string; fix: string; severity: Priority }[];
  pinned_known: boolean;
  evaluated_repos: string[];
}
export interface GitHubPlanRecord {
  created_at: string;
  model: string;
  username: string;
  score: GitHubScore;
  warnings: string[];
  plan: {
    summary: string;
    bio: string;
    readme: string;
    pinned: { repo: string; why: string }[];
    repo_fixes: { repo: string; description: string; topics: string[]; readme_gaps: string[] }[];
    metadata: { field: string; value: string; why: string }[];
    next_steps: string[];
  };
}

export interface CaseStudyRecord {
  slug: string;
  project: string;
  repo_url: string;
  created_at: string;
  model: string;
  markdown: string;
  warnings: string[];
  study: { title: string; questions: string[]; visuals: string[] };
}

export interface Requirement {
  text: string;
  kind: "required" | "preferred" | "soft";
  category: string;
  met: "yes" | "partial" | "no";
  evidence: string;
  gap: "none" | "minor" | "major" | "critical";
}
export interface JobMatch {
  score: number;
  band: string;
  label: string;
  critical: string[];
  required: { met: number; total: number; pct: number | null };
  preferred: { met: number; total: number; pct: number | null };
}
export interface JobAnalysisRecord {
  slug: string;
  created_at: string;
  model: string;
  job_key: string | null;
  url: string | null;
  guard: string;
  match: JobMatch;
  cv_keywords: KeywordMatch;
  analysis: {
    title: string;
    company: string;
    location: string;
    salary: string;
    seniority: string;
    summary: string;
    requirements: Requirement[];
    keywords: { term: string; kind: string; importance: string }[];
    strengths: { point: string; how_to_use: string }[];
    gap_strategies: { gap: string; severity: string; strategy: string }[];
    red_flags: { phrase: string; interpretation: string }[];
    positive_signals: string[];
    experience_order: string[];
    cover_letter_points: string[];
    recommendation: string;
  };
  tailored?: {
    created_at: string;
    model: string;
    tex: string;
    pdf: string | null;
    warnings: string[];
    keywords_before: KeywordMatch;
    keywords_after: KeywordMatch;
    plan: { summary: string; keywords_added: string[]; changes: string[] };
    pages?: number | null;
    fit?: string[];
    layout?: { max_pages: number | null; font_size: number | null; hidden_sections: string[] };
    feedback?: { role: "user" | "assistant"; text: string; at: string; changes?: string[]; fit?: string[]; warnings?: string[]; pages?: number | null; suggestions?: string[] }[];
  };
  can_undo?: boolean;
}
export interface JobSummary { slug: string; title: string; company: string; created_at: string; job_key: string | null; score: number | null; band: string | null; tailored: boolean }

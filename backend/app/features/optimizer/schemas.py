"""AI output contracts of the optimizer, one per skill. Field descriptions reach the model through the JSON schema."""

from typing import Literal

from pydantic import BaseModel, Field

from app.features.candidate.schemas import Competency

Priority = Literal["high", "medium", "low"]


# --- tech-resume-optimizer + resume-ats-optimizer ---


class BulletRewrite(BaseModel):
    role: str = Field(description="'Title - Company' of the experience the bullet belongs to")
    current: str = Field(description="The bullet exactly as the CV has it")
    improved: str = Field(description="Action verb + technical what + scale/impact + technology. Only facts from the sources; "
                                      "a missing number becomes a placeholder like [X%] or [N users]")
    missing: list[Literal["action", "technical", "scale", "technology"]] = Field(description="Parts the current bullet lacks")


class ProjectHighlight(BaseModel):
    name: str
    why: str
    entry: str = Field(description="CV entry: 'Name | stack | link' plus 1-2 bullets, only facts from the sources")


class Fix(BaseModel):
    issue: str
    fix: str
    priority: Priority


class KeywordPlacement(BaseModel):
    keyword: str
    where: Literal["summary", "skills", "experience", "projects"]
    suggestion: str = Field(description="The sentence or list item with the keyword, ready to paste")


class Gap(BaseModel):
    skill: str
    how_to_address: str = Field(description="Honest: a related skill to emphasize, a project to build, or how to word it in a cover letter")


class CvReview(BaseModel):
    summary: str = Field(description="3-5 sentences: the verdict for technical recruiters and for ATS")
    section_order: list[str] = Field(description="Recommended section order for this candidate")
    skills: list[Competency] = Field(description="Skills section restructured by category (Languages, Frameworks, Databases, "
                                                 "Cloud/DevOps, Tools...), most relevant to the targets first; ONLY skills the sources state")
    bullet_rewrites: list[BulletRewrite] = Field(description="The weakest bullets first, at most 10")
    projects: list[ProjectHighlight] = Field(description="Projects worth featuring on the CV, at most 4")
    ats_fixes: list[Fix] = Field(description="Explain each failed or warned automated check and any content issue ATS would trip on")
    keyword_placements: list[KeywordPlacement] = Field(description="Only for target keywords the candidate's experience supports")
    gaps: list[Gap] = Field(description="Target keywords the sources do not support")


# --- github-profile ---


class RepoFix(BaseModel):
    repo: str = Field(description="Exact name of one of the candidate's repositories")
    description: str = Field(description="One-line description, <= 100 characters, front-loaded; empty if the current one is fine")
    topics: list[str] = Field(description="3-5 lowercase topics to add; empty if fine")
    readme_gaps: list[str] = Field(description="What the README lacks: what it does, stack, how to run, screenshot/demo, the candidate's part")


class MetadataChange(BaseModel):
    field: Literal["name", "bio", "company", "location", "website", "social", "status", "photo", "settings"]
    value: str = Field(description="The value to set, or the exact step")
    why: str


class PinnedRepo(BaseModel):
    repo: str = Field(description="Exact name of one of the candidate's repositories")
    why: str


class GitHubPlan(BaseModel):
    summary: str
    bio: str = Field(description="Role + primary stack + distinguishing trait, <= 160 characters, only facts from the sources")
    readme: str = Field(description="Full profile README in Markdown, 400-800 words: identity -> current work -> stack -> featured "
                                    "projects (with links) -> contact links. No third-party stats widgets. Only facts from the sources")
    pinned: list[PinnedRepo] = Field(description="Up to 6 repositories to pin, best first: aligned with the targets, documented, varied")
    repo_fixes: list[RepoFix] = Field(description="The pinned candidates first")
    metadata: list[MetadataChange]
    next_steps: list[str] = Field(description="What to push or change in GitHub settings, in order")


# --- portfolio-case-study-writer ---


class Decision(BaseModel):
    decision: str
    alternatives: str = Field(description="Options considered; '' when the sources do not say")
    rationale: str


class ResultRow(BaseModel):
    metric: str
    before: str
    after: str
    note: str = ""


class CaseStudy(BaseModel):
    title: str
    role: str
    context: str = Field(description="Company or 'Independent project'")
    timeline: str = Field(description="'' when the sources do not say")
    team: str = Field(description="'' when the sources do not say")
    stack: str
    impact: str = Field(description="One-line result")
    overview: str = Field(description="2-3 sentences")
    problem: str = Field(description="Context, pain points, goal and constraints, in Markdown")
    approach: str = Field(description="How the candidate tackled it: research, approach, in Markdown")
    architecture: str = Field(description="Components and how data flows between them, in Markdown; a ```mermaid block is welcome "
                                          "when the sources show enough structure")
    decisions: list[Decision]
    solution: str = Field(description="What was built and how it addresses the problem, in Markdown")
    results: list[ResultRow] = Field(description="Only results the sources state; placeholders like [X] for the candidate to fill")
    learnings: str = Field(description="What worked, what the candidate would do differently, skills developed, in Markdown")
    visuals: list[str] = Field(description="Screenshots/diagrams the case study needs")
    questions: list[str] = Field(description="What the candidate must answer to complete it (missing metrics, team, timeline...)")


# --- job-description-analyzer ---


class Requirement(BaseModel):
    text: str = Field(description="The requirement as the posting states it")
    kind: Literal["required", "preferred", "soft"] = Field(
        description="required: must/required/'you have'/under Requirements/mentioned 3+ times; preferred: nice to have/bonus/ideally/a plus")
    category: Literal["skill", "experience", "education", "certification", "language", "domain", "location", "other"]
    met: Literal["yes", "partial", "no"]
    evidence: str = Field(description="Where the candidate's sources show it; '' when they do not")
    gap: Literal["none", "minor", "major", "critical"] = Field(
        description="critical = dealbreaker (license, clearance, location, required degree, 50%+ fewer years); major = significant "
                    "but addressable; minor = easy to learn or 'any of'")


class Keyword(BaseModel):
    term: str = Field(description="Exact phrasing from the posting, as an ATS would search it; short (1-3 words)")
    kind: Literal["hard", "soft", "industry"]
    importance: Literal["critical", "important"]


class Strength(BaseModel):
    point: str
    how_to_use: str


class GapStrategy(BaseModel):
    gap: str
    severity: Literal["minor", "major", "critical"]
    strategy: str = Field(description="Honest: address in the cover letter, emphasize a related skill, or don't mention")


class Flag(BaseModel):
    phrase: str
    interpretation: str


class JobAnalysis(BaseModel):
    title: str
    company: str
    location: str
    salary: str = Field(description="'' when not stated")
    seniority: str
    summary: str = Field(description="What the role really is, 2-3 sentences")
    requirements: list[Requirement]
    keywords: list[Keyword] = Field(description="10-25 terms")
    strengths: list[Strength] = Field(description="Top 3 selling points")
    gap_strategies: list[GapStrategy]
    red_flags: list[Flag]
    positive_signals: list[str]
    experience_order: list[str] = Field(description="Which of the candidate's roles/projects to lead with, most relevant first")
    cover_letter_points: list[str] = Field(description="Talking points grounded in the candidate's real experience")
    recommendation: str = Field(description="Apply or not, and why, 2-4 sentences")


# --- resume-tailor ---


class ExperienceEdit(BaseModel):
    index: int = Field(description="Index of the role in <master_profile>.experience")
    bullets: list[str] = Field(description="The role's bullets reordered (most relevant first), lightly rephrased with the posting's "
                                           "terms where truthful. Same facts and numbers; may drop the least relevant ones")


class ProjectEdit(BaseModel):
    index: int = Field(description="Index of the project in <master_profile>.projects")
    description: str = Field(description="The project's description in the CV's language. Same facts and numbers")


class TailorPlan(BaseModel):
    language: Literal["", "English", "Spanish", "Portuguese"] = Field(
        "", description="'' keeps the master CV's language. Otherwise the CV is translated into this language: every text the "
                        "CV shows (summary, headline, skill categories, bullets, project descriptions) must then be in it")
    headline: str = Field("", description="The line under the name, in the CV's language; '' = the master CV's")
    project_texts: list[ProjectEdit] = Field(default_factory=list, description="Project descriptions rewritten or translated; "
                                                                               "projects not listed keep the master's text")
    summary: str = Field(description="Profile statement rewritten for this role: names the job function, 3-4 sentences, only true facts")
    competencies: list[Competency] = Field(description="Categories and items reordered by relevance; may add a posting term only when "
                                                       "the master profile shows the candidate has it under another name")
    experience: list[ExperienceEdit] = Field(description="Every role, in the recommended order")
    projects: list[int] = Field(description="Indexes of <master_profile>.projects to keep, most relevant first")
    keywords_added: list[str]
    changes: list[str] = Field(description="What changed and why, one line each, for interview prep")


# --- feedback on a tailored CV ---


class TailorLayout(BaseModel):
    """Design choices for this posting's CV only; null / empty = follow the master CV's design."""

    max_pages: int | None = Field(description="Page limit for this CV; null = the master CV's")
    font_size: Literal[10, 11, 12] | None = Field(description="null = the master CV's")
    hidden_sections: list[Literal["summary", "competencies", "experience", "projects", "education", "languages",
                                  "certifications", "publications", "awards", "references"]] = Field(
        description="Sections left out of this CV only")


class TailorFeedbackReply(BaseModel):
    reply: str = Field(description="Your answer to the candidate: what you changed and why, or the question you need answered. Short")
    plan: TailorPlan = Field(description="The complete revised plan; the current one unchanged when you only answer or ask")
    layout: TailorLayout
    changes: list[str] = Field(description="One line per change made; empty when none")
    suggestions: list[str] = Field(description="2-4 next requests the candidate could make, in their voice and language, short")

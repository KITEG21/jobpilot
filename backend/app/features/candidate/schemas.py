"""The candidate's canonical profile: the one JobPilot edits, and the engine's profile files are generated from."""

from typing import Literal

from pydantic import BaseModel, Field


class Identity(BaseModel):
    full_name: str = ""
    first_name: str = Field("", description="Given names, as on the CV header")
    last_name: str = Field("", description="Surnames, as on the CV header")
    headline: str = Field("", description="Professional title under the name on the CV, e.g. 'Backend Software Engineer'")
    location: str = Field("", description="City, Country - no parentheses")
    location_note: str = Field("", description="Remote / relocation / on-site conditions, one line")
    email: str = ""
    phone: str = ""
    linkedin: str = Field("", description="Full URL")
    github: str = Field("", description="Full URL")
    website: str = Field("", description="Full URL")
    status: str = Field("", description="Current employment status and what the candidate is looking for, one line")
    linkedin_headline: str = ""
    cv_language: str = "English"


class Competency(BaseModel):
    category: str
    items: str = Field(description="Comma-separated skills, as one CV line")


class Experience(BaseModel):
    title: str
    company: str
    location: str = ""
    start: str = Field(description="e.g. 'Oct 2026'")
    end: str = Field("Present", description="e.g. 'Mar 2024' or 'Present'")
    note: str = Field("", description="Short qualifier such as 'Part-time'; empty when none")
    bullets: list[str] = Field(default_factory=list, description="Achievement bullets, most important first")


class Project(BaseModel):
    name: str
    stack: str = ""
    description: str
    url: str = ""


class Education(BaseModel):
    degree: str
    institution: str
    location: str = ""
    start: str = ""
    end: str = ""
    details: str = ""


class Language(BaseModel):
    language: str
    level: str
    notes: str = ""


class Section(BaseModel):
    title: str = Field(description="e.g. 'Job search preferences', 'Behavioral profile', 'Deal-breakers', 'Application form facts'")
    body: str = Field(description="Markdown. Keep every fact, including confirmation dates such as '(confirmed 2026-11-26)'")
    in_claude_md: bool = Field(
        False, description="Also summarised in CLAUDE.md: true for preferences, target sectors, deal-breakers and behavioral profile"
    )


class Profile(BaseModel):
    identity: Identity = Field(default_factory=Identity)
    summary: str = Field("", description="Profile statement at the top of the CV, 2-4 sentences")
    competencies: list[Competency] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list, description="Most recent first")
    projects: list[Project] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    publications: list[str] = Field(default_factory=list)
    awards: list[str] = Field(default_factory=list)
    references: str = "Available upon request."
    sections: list[Section] = Field(default_factory=list, description="Everything else the sources state, verbatim where possible")


# --- syncing the other channels to the profile ---

LinkedInArea = Literal["headline", "about", "experience", "education", "skills", "projects", "certifications", "languages", "featured", "other"]


class LinkedInChange(BaseModel):
    area: LinkedInArea
    target: str = Field("", description="Which entry, e.g. the company for an experience; empty for single sections")
    action: Literal["replace", "add", "remove"]
    current: str = Field("", description="What the LinkedIn export shows now; empty when adding")
    proposed: str = Field("", description="Ready-to-paste text, within LinkedIn's limits (headline 220 chars, about 2600)")
    why: str


class LinkedInPlan(BaseModel):
    changes: list[LinkedInChange]
    notes: str = Field("", description="Anything the candidate should know; empty when nothing")


class PortfolioChange(BaseModel):
    page: str = Field(description="Page or URL path, e.g. '/' or '/projects'")
    area: str = Field(description="Section of the page, e.g. 'hero', 'about', 'projects list'")
    change: str = Field(description="What to change, as a concrete instruction")
    why: str
    priority: Literal["high", "medium", "low"]
    suggested_text: str = Field("", description="Ready-to-paste copy when the change is textual; empty otherwise")


class PortfolioPlan(BaseModel):
    summary: str
    changes: list[PortfolioChange]

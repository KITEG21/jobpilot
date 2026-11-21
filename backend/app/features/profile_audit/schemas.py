from typing import Literal

from pydantic import BaseModel, Field

ChannelName = Literal["cv", "linkedin", "github", "portfolio"]


class Improvement(BaseModel):
    title: str = Field(description="Short imperative, e.g. 'Quantify the Mojito360 migration'")
    why: str = Field(description="Why it matters to recruiters / ATS / the target roles")
    suggestion: str = Field(description="Ready-to-paste text or a concrete step; only facts present in the sources")
    priority: Literal["high", "medium", "low"]


class ChannelReview(BaseModel):
    channel: ChannelName
    available: bool
    score: int = Field(description="0-100; 0 when the channel is not available")
    strengths: list[str]
    issues: list[str]
    improvements: list[Improvement]


class TargetFit(BaseModel):
    profile: str = Field(description="Search profile name")
    score: int = Field(description="0-100: how well the combined presence sells the candidate for this target")
    matched_keywords: list[str]
    missing_keywords: list[str] = Field(description="Terms the target postings ask for that no channel shows")
    advice: str


class Inconsistency(BaseModel):
    channels: list[str]
    detail: str
    fix: str


class NewFact(BaseModel):
    """A fact found in a channel (e.g. a GitHub repo) that 01-candidate-profile.md does not record."""

    section: Literal["Independent Projects", "Technical Skills"]
    line: str = Field(description="Markdown bullet to append, in the section's existing style")
    evidence: str = Field(description="Where it was found, e.g. 'GitHub repo melia-tl README'")


class Drafts(BaseModel):
    linkedin_headline: str
    linkedin_about: str
    github_bio: str
    github_profile_readme: str
    cv_summary: str


class ProfileReport(BaseModel):
    overall_score: int = Field(description="0-100")
    summary: str
    channels: list[ChannelReview]
    target_fit: list[TargetFit]
    inconsistencies: list[Inconsistency]
    new_facts: list[NewFact]
    drafts: Drafts


class AuditInputs(BaseModel):
    cv_file: str | None = None
    linkedin_file: str | None = None
    github: str | None = None
    portfolio: str | None = None
    provider: str | None = None

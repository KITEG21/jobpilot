from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_list(values: list[str]) -> list[str]:
    seen, out = set(), []
    for v in values:
        v = " ".join(str(v).split())
        if v and v.casefold() not in seen:
            seen.add(v.casefold())
            out.append(v)
    return out


class SearchProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    queries: list[str] = Field(default_factory=list)
    title_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    location: str | None = None
    remote_only: bool = True
    portals: list[str] = Field(default_factory=list)
    jobage_days: int = Field(14, ge=1, le=60)
    limit_per_query: int = Field(20, ge=1, le=100)
    schedule_hours: int = Field(0, ge=0, le=24 * 7)
    auto_rank: bool = False
    auto_rank_limit: int = Field(10, ge=1, le=50)
    min_score: int = Field(0, ge=0, le=100)
    cv_variant: str | None = None
    active: bool = True

    _lists = field_validator("queries", "title_keywords", "exclude_keywords", "portals")(_clean_list)


class SearchProfileOut(SearchProfileIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    last_run_at: datetime | None
    created_at: datetime
    job_count: int = 0
    open_count: int = 0

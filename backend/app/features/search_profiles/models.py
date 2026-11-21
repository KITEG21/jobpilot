from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SearchProfile(Base):
    """A target the candidate searches for (".NET Backend", "Data/Integraciones"...)."""

    __tablename__ = "search_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    queries: Mapped[list] = mapped_column(JSON, default=list)  # keyword strings, any language
    title_keywords: Mapped[list] = mapped_column(JSON, default=list)  # a hit in the title = high fit
    exclude_keywords: Mapped[list] = mapped_column(JSON, default=list)  # a hit in the title = skipped
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    remote_only: Mapped[bool] = mapped_column(Boolean, default=True)
    portals: Mapped[list] = mapped_column(JSON, default=list)  # empty = every enabled portal
    jobage_days: Mapped[int] = mapped_column(Integer, default=14)
    limit_per_query: Mapped[int] = mapped_column(Integer, default=20)
    schedule_hours: Mapped[int] = mapped_column(Integer, default=0)  # 0 = manual only
    auto_rank: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_rank_limit: Mapped[int] = mapped_column(Integer, default=10)
    min_score: Mapped[int] = mapped_column(Integer, default=0)
    cv_variant: Mapped[str | None] = mapped_column(String(300), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class ProfileJob(Base):
    """Which search profile found which seen_jobs.json entry (the feed per profile)."""

    __tablename__ = "profile_jobs"
    __table_args__ = (UniqueConstraint("profile_id", "job_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("search_profiles.id", ondelete="CASCADE"), index=True)
    job_key: Mapped[str] = mapped_column(String(300), index=True)
    found_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

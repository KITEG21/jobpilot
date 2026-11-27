from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ApplySession(Base):
    """One assisted application: the browser tab, the form's fields and what JobPilot put in them."""

    __tablename__ = "apply_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    tracker_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    company: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(Text)
    form_url: Mapped[str] = mapped_column(Text)
    ats: Mapped[str] = mapped_column(String(40))
    # opening | review | submitted | cancelled | failed
    status: Mapped[str] = mapped_column(String(20), default="opening")
    cv_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    fields: Mapped[list] = mapped_column(JSON, default=list)
    captcha: Mapped[bool] = mapped_column(Boolean, default=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    has_screenshot: Mapped[bool] = mapped_column(Boolean, default=False)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Ready-to-paste answers for applying by hand in the candidate's own browser
    kit: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # playwright | agent (Claude Code attached to JobPilot's Chrome) | chrome (Claude in Chrome, the candidate's browser)
    mode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    agent_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    agent_log: Mapped[list | None] = mapped_column(JSON, nullable=True)  # what the agent reported, per pass
    autopilot: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

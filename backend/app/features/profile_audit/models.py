from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ProfileAudit(Base):
    __tablename__ = "profile_audits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    model: Mapped[str] = mapped_column(String(200))
    overall_score: Mapped[int] = mapped_column(Integer)
    inputs: Mapped[dict] = mapped_column(JSON)  # sources used, chars, guard verdicts
    report: Mapped[dict] = mapped_column(JSON)
    applied_facts: Mapped[list] = mapped_column(JSON, default=list)

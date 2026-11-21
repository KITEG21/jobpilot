from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TaskRoute(Base):
    """Which providers serve an AI task, in fallback order."""

    __tablename__ = "task_routes"

    task: Mapped[str] = mapped_column(String(50), primary_key=True)
    providers: Mapped[list] = mapped_column(JSON, default=list)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | int | bool | None] = mapped_column(JSON, nullable=True)

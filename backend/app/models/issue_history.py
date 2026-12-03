"""issue_history: 이슈 조치 이력 (2026-12-02 팀장 결정, 마이그레이션 0007).

이슈의 조치 내용·결과·팀장 메모 칸은 최신 값만 남기고, 바뀔 때마다 이 표에 한 줄씩 쌓는다.
추가만 한다(앱 DB 계정은 SELECT·INSERT만, scripts/db_roles.sql). 상태 변경과 같은 트랜잭션에서 기록한다.
기존 이슈의 이력은 소급해 만들지 않는다.
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk
from app.models.enums import ISSUE_HISTORY_ACTIONS, in_check


class IssueHistory(Base):
    __tablename__ = "issue_history"
    __table_args__ = (
        CheckConstraint(in_check("action", ISSUE_HISTORY_ACTIONS), name="action"),
        Index(None, "issue_id", "id"),
    )

    id: Mapped[int] = pk()
    issue_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("issues.id"), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

"""issues: R2·R3 판정으로 등록되는 이슈와 부서 조치 (docs/prd.md 6.2, 8.5).

IN_PROGRESS로 바꿀 때 action_note, RESOLVED로 바꿀 때 action_result가 필요하다.
해결된 이슈와 같은 상품·문의 유형이 다시 판정되면 recurrence_of로 이전 이슈를 연결한다.
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk
from app.models.enums import DEPARTMENTS, ISSUE_RULES, ISSUE_STATUSES, in_check


class Issue(Base):
    __tablename__ = "issues"
    __table_args__ = (
        CheckConstraint(in_check("rule", ISSUE_RULES), name="rule"),
        CheckConstraint(in_check("status", ISSUE_STATUSES), name="status"),
        CheckConstraint(in_check("department", DEPARTMENTS), name="department"),
        CheckConstraint("status <> 'IN_PROGRESS' OR action_note IS NOT NULL", name="in_progress_needs_note"),
        CheckConstraint("status <> 'RESOLVED' OR action_result IS NOT NULL", name="resolved_needs_result"),
        Index(None, "department", "status"),
    )

    id: Mapped[int] = pk()
    report_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("reports.id"), nullable=False, index=True)
    rule: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    product_or_type: Mapped[str] = mapped_column(Text, nullable=False)
    department: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="OPEN")
    action_note: Mapped[str | None] = mapped_column(Text)
    action_result: Mapped[str | None] = mapped_column(Text)
    recurrence_of: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("issues.id"))
    note: Mapped[str | None] = mapped_column(Text)  # 검토자만 쓰는 메모
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

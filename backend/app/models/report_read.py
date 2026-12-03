"""report_reads: 열람 기록. (report_id, user_id) 유일, 본인 기록만 만들고 첫 열람 시각을 유지한다."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk


class ReportRead(Base):
    __tablename__ = "report_reads"
    __table_args__ = (UniqueConstraint("report_id", "user_id"),)

    id: Mapped[int] = pk()
    report_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("reports.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    first_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

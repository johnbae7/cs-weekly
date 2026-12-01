"""uploads: 올린 파일 정보. 기간은 접수일시(한국 시간 날짜)의 최소·최대로 계산한다 (T2-1-2)."""

from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, pk
from app.models.enums import FILE_TYPES, in_check


class Upload(Base):
    __tablename__ = "uploads"
    __table_args__ = (
        CheckConstraint(in_check("file_type", FILE_TYPES), name="file_type"),
        CheckConstraint("period_start <= period_end", name="period_order"),
        CheckConstraint("row_count >= 0 AND file_size >= 0", name="non_negative"),
    )

    id: Mapped[int] = pk()
    uploader_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    week_key: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(Text, nullable=False)
    encoding: Mapped[str | None] = mapped_column(Text)  # csv만. utf-8 / utf-8-sig / cp949
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    overlap_warning: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at()

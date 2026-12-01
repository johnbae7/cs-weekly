"""deliveries: 전달 이력. error는 잘라서 저장한다(비밀값이 섞이지 않게)."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk
from app.models.enums import DELIVERY_ERROR_MAX, DELIVERY_STATUSES, in_check


class Delivery(Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint(in_check("status", DELIVERY_STATUSES), name="status"),
        CheckConstraint(f"error IS NULL OR char_length(error) <= {DELIVERY_ERROR_MAX}", name="error_length"),
    )

    id: Mapped[int] = pk()
    report_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("reports.id"), nullable=False, index=True)
    recipient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("recipients.id"))
    email: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

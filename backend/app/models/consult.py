"""consults: 상담기록 행 (docs/prd.md 5.1, 업로드 파일 15개 열).

개인정보 열(customer_name, phone, email, address, order_no)과 agent는 LLM 입력·로그·메일에 넣지 않는다.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk
from app.models.enums import CHANNELS, CONSULT_STATUSES, INQUIRY_TYPES, in_check


class Consult(Base):
    __tablename__ = "consults"
    __table_args__ = (
        UniqueConstraint("upload_id", "consult_id"),
        Index(None, "upload_id", "received_at"),
        Index(None, "week_key"),
        CheckConstraint(in_check("channel", CHANNELS), name="channel"),
        CheckConstraint(in_check("inquiry_type", INQUIRY_TYPES), name="inquiry_type"),
        CheckConstraint(in_check("status", CONSULT_STATUSES), name="status"),
        CheckConstraint("satisfaction IS NULL OR satisfaction BETWEEN 1 AND 5", name="satisfaction"),
    )

    id: Mapped[int] = pk()
    consult_id: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    week_key: Mapped[str] = mapped_column(Text, nullable=False)
    upload_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("uploads.id"), nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    customer_name: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    order_no: Mapped[str | None] = mapped_column(Text)
    product_name: Mapped[str | None] = mapped_column(Text)
    inquiry_type: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    resolution: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    satisfaction: Mapped[int | None] = mapped_column(SmallInteger)

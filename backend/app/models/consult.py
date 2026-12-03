"""consults: 상담기록 행 (docs/prd.md 5.1, 업로드 파일 15개 열).

개인정보 열(customer_name, phone, email, address, order_no)과 agent는 LLM 입력·로그·메일에 넣지 않는다.
"""

from datetime import datetime
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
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
    # 0009: 업로드 때 이 행에서 발견한 민감정보 종류(R1, 같은 행 대조 포함). None이면 검사 전(예전 업로드), []이면 없음
    pii_kinds: Mapped[list[Any] | None] = mapped_column(JSONB)
    # 보관 기간이 지나 개인정보 칸을 비운 시각(scripts/purge_pii.py)
    pii_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

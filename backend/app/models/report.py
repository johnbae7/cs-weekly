"""reports: 보고서 (docs/prd.md 6.1, 7장).

- metrics_json(숫자 절)은 코드만 쓴다. sections_json(문장 절)은 PENDING_APPROVAL일 때만 수정한다.
- 상태 전환은 UPDATE … WHERE status = :expected 로 하고 영향 행이 0이면 409.
- 다시 생성은 새 행을 만든다. 생성 시작 시각은 created_at.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, pk
from app.models.enums import EXTRA_REQUEST_MAX, REPORT_STATUSES, REPORT_TRACKS, in_check


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint(in_check("status", REPORT_STATUSES), name="status"),
        CheckConstraint("track IS NULL OR " + in_check("track", REPORT_TRACKS), name="track"),
        CheckConstraint("risk_score IS NULL OR risk_score BETWEEN 0 AND 100", name="risk_score"),
        CheckConstraint(f"extra_request IS NULL OR char_length(extra_request) <= {EXTRA_REQUEST_MAX}", name="extra_request"),
        Index(None, "status", "created_at"),
    )

    id: Mapped[int] = pk()
    upload_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("uploads.id"), nullable=False, index=True)
    compare_upload_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("uploads.id"))
    requested_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="GENERATING")
    track: Mapped[str | None] = mapped_column(Text)  # 생성 중에는 비어 있음
    # 위험도: 코드 수식 점수(docs/prd.md 7.3.1), 소수 첫째 자리. 파이썬에서는 float로 읽는다(마이그레이션 0006)
    risk_score: Mapped[float | None] = mapped_column(Numeric(4, 1, asdecimal=False))
    # 위험도 근거: [{"rule": "R2"|"R3"|None, "reason": "R2, 무선 이어폰 T5, 4건 / 기준 5건", "s_r2", "s_r3"}]
    # 2026-12-01 이전 보고서는 AI가 낸 [{"consult_id", "reason"}] 형식이다
    risk_reasons: Mapped[list[Any] | None] = mapped_column(JSONB)
    metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    sections_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    review_reasons: Mapped[list[Any] | None] = mapped_column(JSONB)
    extra_request: Mapped[str | None] = mapped_column(Text)
    llm_provider: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_reason: Mapped[str | None] = mapped_column(Text)
    # 생성 입력과 수정 기록(마이그레이션 0008, 2026-12-02). 기존 보고서는 소급하지 않는다
    request_review: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"), default=False)
    resubmit_of: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("reports.id"))  # 서버가 검증한 원래 보고서
    edited_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))  # 문장을 고친 팀장
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_of: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("reports.id"), unique=True)  # 다시 생성한 실패 보고서
    # 0009: 승인 시각, 반려한 팀장과 시각
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

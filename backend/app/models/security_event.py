"""security_events: 보안 이벤트. 앱은 insert만 한다.

문의 원문·개인정보·토큰·비밀번호를 넣지 않는다. 로그인 실패처럼 사용자를 모르면 user_id는 비운다.
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, pk
from app.models.enums import SECURITY_RESULTS, in_check


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        CheckConstraint(in_check("result", SECURITY_RESULTS), name="result"),
        Index(None, "created_at"),
    )

    id: Mapped[int] = pk()
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(Text)  # 0009: 접속 IP(core/rate_limit.client_ip와 같은 규칙)
    created_at: Mapped[datetime] = created_at()

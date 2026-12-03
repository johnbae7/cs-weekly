"""users: 계정·역할·수신 그룹 (docs/prd.md 4장, 5장).

- email은 소문자로 저장하고 UNIQUE. 탈퇴·삭제하면 deleted-{id}로 바꿔 같은 이메일로 다시 가입할 수 있게 한다.
- role·recipient_group은 열람 승인 전에는 비어 있다. recipient_group은 role이 recipient일 때 필수.
- 행은 지우지 않는다(앱 DB 계정에 DELETE 권한 없음).
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, pk
from app.models.enums import RECIPIENT_GROUPS, ROLES, USER_STATUSES, in_check


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(in_check("status", USER_STATUSES), name="status"),
        CheckConstraint("role IS NULL OR " + in_check("role", ROLES), name="role"),
        CheckConstraint(
            "recipient_group IS NULL OR " + in_check("recipient_group", RECIPIENT_GROUPS),
            name="recipient_group",
        ),
        CheckConstraint("role IS DISTINCT FROM 'recipient' OR recipient_group IS NOT NULL", name="recipient_needs_group"),
        CheckConstraint("status <> 'ACTIVE' OR role IS NOT NULL", name="active_needs_role"),
        CheckConstraint("email = lower(email)", name="email_lower"),
    )

    id: Mapped[int] = pk()
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    recipient_group: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    # Google 로그인: Google 계정 고유 번호(sub). 처음 Google로 로그인할 때 채운다
    google_sub: Mapped[str | None] = mapped_column(Text, unique=True)
    # 로그인 시도 제한: 연속 실패 횟수와 잠금 해제 시각 (services/accounts.login)
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 삭제된 계정을 검토자가 '목록에서 지우기' 한 시각. 값이 있으면 사용자 목록에 보여 주지 않는다(행은 남긴다)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 로그아웃·비밀번호 변경 때 올린다. 토큰의 ver와 다르면 그 토큰은 받지 않는다(T-04)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", default=0)
    approved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    # 0009: 열람 승인 시각, 마지막 로그인 성공 시각(토큰을 받은 때)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()

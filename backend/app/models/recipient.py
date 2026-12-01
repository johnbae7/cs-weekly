"""recipients: 메일 허용 목록. 메일은 이 목록의 active 주소로만 보낸다(요청에 든 주소는 쓰지 않음).

발송 직전 같은 이메일의 계정이 DISABLED·SUSPENDED이면 제외하고, 계정 삭제·탈퇴 때 active=false로 바꾼다.
"""

from sqlalchemy import Boolean, CheckConstraint, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk
from app.models.enums import RECIPIENT_GROUPS, in_check


class Recipient(Base):
    __tablename__ = "recipients"
    __table_args__ = (
        CheckConstraint(in_check("recipient_group", RECIPIENT_GROUPS), name="recipient_group"),
        CheckConstraint("email = lower(email)", name="email_lower"),
    )

    id: Mapped[int] = pk()
    recipient_group: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

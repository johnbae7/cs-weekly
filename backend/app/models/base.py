"""모든 모델의 DeclarativeBase와 공통 열. Alembic(migrations/env.py)이 이 metadata로 테이블을 만듭니다.

공통 규칙(docs/prd.md 5장): 기본키 bigint identity, 시간은 timestamptz(UTC), 값 목록은 text + CHECK, JSON은 jsonb.
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 제약 이름 규칙: 마이그레이션 diff가 안정적이고, 오류 메시지에서 어떤 제약인지 바로 보인다
NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def pk() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(always=False), primary_key=True)


def created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

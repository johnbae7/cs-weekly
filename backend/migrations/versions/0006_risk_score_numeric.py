"""위험도 칸을 소수 한 자리로: reports.risk_score SMALLINT → NUMERIC(4,1)

위험도를 AI 정수 점수에서 코드 수식(docs/prd.md 7.3.1, 소수 첫째 자리)으로 바꾸면서 칸 형식을 바꾼다.
0~100 제약(ck_reports_risk_score)은 그대로 둔다. 예전 AI 점수는 정수 그대로 옮겨지고 다시 계산하지 않는다.
테이블 단위 권한(scripts/db_roles.sql)은 열 형식과 무관하다.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        'reports', 'risk_score',
        existing_type=sa.SmallInteger(), type_=sa.Numeric(4, 1), existing_nullable=True,
        postgresql_using='risk_score::numeric(4,1)',
    )


def downgrade() -> None:
    # 소수는 반올림해 정수로 되돌린다(PostgreSQL round(numeric)은 0.5를 0에서 먼 쪽으로 올린다)
    op.alter_column(
        'reports', 'risk_score',
        existing_type=sa.Numeric(4, 1), type_=sa.SmallInteger(), existing_nullable=True,
        postgresql_using='round(risk_score)::smallint',
    )

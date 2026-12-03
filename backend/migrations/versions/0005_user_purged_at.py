"""삭제된 계정을 목록에서 지우기: users.purged_at

삭제(DELETED)된 계정의 행은 기록(열람·조치·승인자·업로드)이 가리키므로 지우지 않는다.
대신 검토자가 '목록에서 지우기'를 하면 이 시각을 적고, 사용자 목록 어디에도 보여 주지 않는다.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01
"""
import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('purged_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'purged_at')

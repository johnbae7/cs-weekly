"""토큰 무효화: users.token_version

로그아웃·비밀번호 변경 때 값을 올린다. 토큰에 든 값과 다르면 그 토큰은 받지 않는다(위협 목록 T-04).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01
"""
import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('token_version', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    op.drop_column('users', 'token_version')

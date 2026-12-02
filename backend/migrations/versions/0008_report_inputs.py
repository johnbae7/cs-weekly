"""reports: 생성 입력과 수정 기록 칸 추가

- request_review: 작성자가 '팀장 검토 요청'을 체크했는지. 생성이 실패해 판정 사유가 없어도 다시 생성할 때 쓴다
- resubmit_of: 반려 뒤 다시 작성한 보고서면 원래 보고서 번호(서버가 검증한 값만 저장)
- edited_by, edited_at: 팀장이 문장을 고친 사람과 시각('팀장이 일부 수정함' 표시)
- retry_of: 생성 실패 보고서를 다시 생성한 보고서면 원래 실패 보고서 번호. UNIQUE라 한 실패 보고서는 한 번만 다시 생성된다

기존 보고서의 칸은 소급해 채우지 않는다. 앱 계정 권한은 표 단위라 scripts/db_roles.sql을 바꿀 필요가 없다.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02
"""
import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('reports', sa.Column('request_review', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('reports', sa.Column('resubmit_of', sa.BigInteger(), nullable=True))
    op.add_column('reports', sa.Column('edited_by', sa.BigInteger(), nullable=True))
    op.add_column('reports', sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('reports', sa.Column('retry_of', sa.BigInteger(), nullable=True))
    op.create_foreign_key(op.f('fk_reports_resubmit_of_reports'), 'reports', 'reports', ['resubmit_of'], ['id'])
    op.create_foreign_key(op.f('fk_reports_edited_by_users'), 'reports', 'users', ['edited_by'], ['id'])
    op.create_foreign_key(op.f('fk_reports_retry_of_reports'), 'reports', 'reports', ['retry_of'], ['id'])
    op.create_unique_constraint(op.f('uq_reports_retry_of'), 'reports', ['retry_of'])


def downgrade() -> None:
    op.drop_constraint(op.f('uq_reports_retry_of'), 'reports', type_='unique')
    op.drop_constraint(op.f('fk_reports_retry_of_reports'), 'reports', type_='foreignkey')
    op.drop_constraint(op.f('fk_reports_edited_by_users'), 'reports', type_='foreignkey')
    op.drop_constraint(op.f('fk_reports_resubmit_of_reports'), 'reports', type_='foreignkey')
    op.drop_column('reports', 'retry_of')
    op.drop_column('reports', 'edited_at')
    op.drop_column('reports', 'edited_by')
    op.drop_column('reports', 'resubmit_of')
    op.drop_column('reports', 'request_review')

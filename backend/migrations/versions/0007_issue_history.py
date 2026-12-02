"""이슈 조치 이력: issue_history 표 추가

조치 내용·결과·팀장 메모가 바뀔 때마다 한 줄씩 쌓는다(되돌림 뒤 재조치 흐름이 남게).
issues의 칸은 최신 값으로 그대로 둔다. 기존 이슈의 이력은 만들지 않는다.
앱 계정 권한은 scripts/db_roles.sql(SELECT·INSERT만)을 다시 실행해 준다.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02
"""
import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

ACTIONS = ("START", "NOTE_EDIT", "REWORK", "RESOLVE", "RESULT_EDIT", "REOPEN", "MEMO")


def upgrade() -> None:
    op.create_table(
        'issue_history',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('issue_id', sa.BigInteger(), nullable=False),
        sa.Column('action', sa.Text(), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('actor_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("action IN (" + ", ".join(f"'{a}'" for a in ACTIONS) + ")", name=op.f('ck_issue_history_action')),
        sa.ForeignKeyConstraint(['issue_id'], ['issues.id'], name=op.f('fk_issue_history_issue_id_issues')),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_issue_history_actor_id_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_issue_history')),
    )
    op.create_index(op.f('ix_issue_history_issue_id_id'), 'issue_history', ['issue_id', 'id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_issue_history_issue_id_id'), table_name='issue_history')
    op.drop_table('issue_history')

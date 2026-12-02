"""승인·로그인·반려 시각, 개인정보 검사 기록·정리 시각, 보안 기록 접속 IP

- users.approved_at: 열람 승인 시각. users.last_login_at: 마지막 로그인 성공 시각
- consults.pii_kinds: 업로드 때 그 행에서 발견한 민감정보 종류(R1). NULL이면 검사 전(0009 이전 업로드)
- consults.pii_purged_at: 보관 기간이 지나 개인정보 칸을 비운 시각(scripts/purge_pii.py)
- reports.approved_at, rejected_by, rejected_at: 승인 시각, 반려한 사람과 시각
- security_events.ip: 접속 IP(로그인·횟수 제한과 같은 규칙). 보관 기간이 지나면 정리 스크립트가 비운다

기존 행: users.approved_at, reports.approved_at·rejected_by·rejected_at만 보안 기록(security_events)에서 찾아 채운다.
찾지 못하면 비워 둔다. 그 밖의 칸은 채우지 않는다. 앱 계정 권한은 표 단위라 scripts/db_roles.sql은 그대로다.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

# target이 'user:12'·'report:34' 꼴인 것만 읽는다(숫자가 아닌 값은 건너뛴다)
_BACKFILL = [
    """
    UPDATE users u SET approved_at = e.at
    FROM (SELECT substring(target from 6)::bigint AS id, max(created_at) AS at FROM security_events
          WHERE action = 'user_approve' AND result = 'allowed' AND target ~ '^user:[0-9]+$' GROUP BY 1) e
    WHERE u.id = e.id AND u.approved_by IS NOT NULL
    """,
    """
    UPDATE reports r SET approved_at = e.at
    FROM (SELECT substring(target from 8)::bigint AS id, min(created_at) AS at FROM security_events
          WHERE action = 'report_approve' AND result = 'allowed' AND target ~ '^report:[0-9]+$' GROUP BY 1) e
    WHERE r.id = e.id AND r.approved_by IS NOT NULL
    """,
    """
    UPDATE reports r SET rejected_by = e.user_id, rejected_at = e.created_at
    FROM (SELECT DISTINCT ON (target) substring(target from 8)::bigint AS id, user_id, created_at FROM security_events
          WHERE action = 'report_reject' AND result = 'allowed' AND target ~ '^report:[0-9]+$' AND user_id IS NOT NULL
          ORDER BY target, created_at DESC) e
    WHERE r.id = e.id AND r.status = 'REJECTED'
    """,
]


def upgrade() -> None:
    op.add_column('users', sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('consults', sa.Column('pii_kinds', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('consults', sa.Column('pii_purged_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('reports', sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('reports', sa.Column('rejected_by', sa.BigInteger(), nullable=True))
    op.add_column('reports', sa.Column('rejected_at', sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f('fk_reports_rejected_by_users'), 'reports', 'users', ['rejected_by'], ['id'])
    op.add_column('security_events', sa.Column('ip', sa.Text(), nullable=True))
    for statement in _BACKFILL:
        op.execute(statement)


def downgrade() -> None:
    op.drop_column('security_events', 'ip')
    op.drop_constraint(op.f('fk_reports_rejected_by_users'), 'reports', type_='foreignkey')
    op.drop_column('reports', 'rejected_at')
    op.drop_column('reports', 'rejected_by')
    op.drop_column('reports', 'approved_at')
    op.drop_column('consults', 'pii_purged_at')
    op.drop_column('consults', 'pii_kinds')
    op.drop_column('users', 'last_login_at')
    op.drop_column('users', 'approved_at')

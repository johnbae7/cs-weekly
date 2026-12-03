"""앱 DB 계정 권한 (scripts/db_roles.sql): 업무 테이블 SELECT·INSERT·UPDATE, security_events는 INSERT만."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.models import Base
from tests.helpers import make_user

BUSINESS = sorted(set(Base.metadata.tables) - {"security_events", "issue_history"})


def _privileges(db, table):
    rows = db.execute(
        text(
            "SELECT privilege_type FROM information_schema.table_privileges "
            "WHERE grantee = 'cs_app' AND table_schema = 'public' AND table_name = :t"
        ),
        {"t": table},
    )
    return sorted(r[0] for r in rows)


@pytest.mark.parametrize("table", BUSINESS)
def test_business_tables_have_select_insert_update_only(db, table):
    assert _privileges(db, table) == ["INSERT", "SELECT", "UPDATE"]


def test_issue_history_is_select_insert_only(db):
    assert _privileges(db, "issue_history") == ["INSERT", "SELECT"]


def test_security_events_is_insert_only(db):
    assert _privileges(db, "security_events") == ["INSERT"]
    assert _privileges(db, "alembic_version") == []


def test_api_connection_uses_app_account(db, app_engine):
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar_one() == "cs_app"


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM users",
        "TRUNCATE report_reads",
        "DROP TABLE issues",
        "ALTER TABLE users ADD COLUMN x int",
        "CREATE TABLE x (i int)",
        "SELECT count(*) FROM security_events",
        "UPDATE security_events SET reason = 'x'",
        "DELETE FROM security_events",
    ],
)
def test_app_account_cannot(db, app_engine, sql):
    make_user(db, "a@example.com", "uploader")
    with app_engine.connect() as conn, pytest.raises(ProgrammingError, match="permission denied|must be owner"):
        conn.execute(text(sql))


def test_app_account_can_use_0008_report_columns(db, app_engine):
    """0008에서 reports에 더한 칸(request_review·resubmit_of·edited_by·edited_at·retry_of)은 표 단위 권한으로 앱 계정이
    읽고 쓸 수 있다. db_roles.sql을 바꿀 필요가 없다. retry_of는 같은 실패 보고서를 두 번 가리킬 수 없다(UNIQUE)."""
    from sqlalchemy.exc import IntegrityError

    user = make_user(db, "a@example.com", "uploader")
    db.execute(text("INSERT INTO uploads (uploader_id, file_name, file_type, file_size, row_count, period_start, period_end, week_key) "
                    "VALUES (:u, 'a.csv', 'csv', 10, 1, '2026-11-23', '2026-11-29', '2026-W48')"), {"u": user.id})
    db.commit()
    with app_engine.begin() as conn:
        upload_id = conn.execute(text("SELECT id FROM uploads")).scalar_one()
        failed = conn.execute(
            text("INSERT INTO reports (upload_id, requested_by, status, request_review) VALUES (:p, :u, 'GENERATION_FAILED', true) RETURNING id"),
            {"p": upload_id, "u": user.id},
        ).scalar_one()
        retry = conn.execute(
            text("INSERT INTO reports (upload_id, requested_by, retry_of, resubmit_of) VALUES (:p, :u, :f, NULL) RETURNING id"),
            {"p": upload_id, "u": user.id, "f": failed},
        ).scalar_one()
        conn.execute(text("UPDATE reports SET edited_by = :u, edited_at = now() WHERE id = :r"), {"u": user.id, "r": retry})
        row = conn.execute(text("SELECT request_review, retry_of, edited_by FROM reports WHERE id = :r"), {"r": retry}).one()
        assert (row[0], row[1], row[2]) == (False, failed, user.id)
    with app_engine.begin() as conn, pytest.raises(IntegrityError):
        conn.execute(
            text("INSERT INTO reports (upload_id, requested_by, retry_of) VALUES (:p, :u, :f)"),
            {"p": upload_id, "u": user.id, "f": failed},
        )


def test_app_account_and_0009_columns(db, app_engine):
    """0009 칸: 앱 계정은 users.last_login_at·approved_at을 쓰고 보안 기록에 ip를 넣을 수 있다.
    보안 기록의 ip를 읽거나 비울 수는 없다(INSERT만). 접속 IP 정리는 소유자 계정 스크립트가 한다."""
    user = make_user(db, "a@example.com", "uploader")
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE users SET last_login_at = now(), approved_at = now() WHERE id = :i"), {"i": user.id})
        conn.execute(text("INSERT INTO security_events (action, result, ip) VALUES ('login', 'allowed', '203.0.113.9')"))
    for sql in ("UPDATE security_events SET ip = NULL", "SELECT ip FROM security_events"):
        with app_engine.connect() as conn, pytest.raises(ProgrammingError, match="permission denied"):
            conn.execute(text(sql))
    assert db.execute(text("SELECT ip FROM security_events")).scalar_one() == "203.0.113.9"

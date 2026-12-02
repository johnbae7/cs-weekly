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

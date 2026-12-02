"""1단계: 테이블 9개와 제약 (docs/prd.md 5장)."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.models import Base

TABLES = {
    "users", "uploads", "consults", "reports", "recipients", "deliveries",
    "security_events", "report_reads", "issues", "issue_history",
}


def test_nine_tables_created(migrated_engine):
    names = set(inspect(migrated_engine).get_table_names()) - {"alembic_version"}
    assert names == TABLES


def test_models_match_migration(migrated_engine):
    with migrated_engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        assert compare_metadata(ctx, Base.metadata) == []


def _user(db, email="a@example.com", **cols):
    values = {"email": email, "password_hash": "x", "status": "PENDING", "role": None, "recipient_group": None}
    values.update(cols)
    db.execute(
        text(
            "INSERT INTO users (email, password_hash, status, role, recipient_group) "
            "VALUES (:email, :password_hash, :status, :role, :recipient_group)"
        ),
        values,
    )
    return db.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one()


def _upload(db, uploader_id):
    db.execute(
        text(
            "INSERT INTO uploads (uploader_id, period_start, period_end, week_key, file_name, file_type, "
            "file_size, row_count) VALUES (:u, '2026-11-23', '2026-11-29', '2026-W48', 'W48.csv', 'csv', 1, 1)"
        ),
        {"u": uploader_id},
    )
    return db.execute(text("SELECT max(id) FROM uploads")).scalar_one()


def _report(db, upload_id, user_id, **cols):
    values = {"status": "GENERATING", "extra_request": None}
    values.update(cols)
    db.execute(
        text(
            "INSERT INTO reports (upload_id, requested_by, status, extra_request) "
            "VALUES (:up, :u, :status, :extra_request)"
        ),
        {"up": upload_id, "u": user_id, **values},
    )
    return db.execute(text("SELECT max(id) FROM reports")).scalar_one()


def _rejects(db, sql, params=None):
    with pytest.raises(IntegrityError):
        db.execute(text(sql), params or {})
        db.flush()
    db.rollback()


def test_new_user_defaults_to_pending(db):
    uid = _user(db)
    assert db.execute(text("SELECT status FROM users WHERE id = :i"), {"i": uid}).scalar_one() == "PENDING"


@pytest.mark.parametrize(
    "cols",
    [
        {"status": "UNKNOWN"},
        {"status": "ACTIVE"},  # 역할 없는 ACTIVE
        {"role": "admin"},
        {"role": "recipient", "recipient_group": None},  # 수신자는 그룹 필수
        {"role": "recipient", "recipient_group": "marketing"},
    ],
)
def test_user_checks(db, cols):
    with pytest.raises(IntegrityError):
        _user(db, **cols)
    db.rollback()


def test_user_email_must_be_lowercase_and_unique(db):
    with pytest.raises(IntegrityError):
        _user(db, email="Upper@example.com")
    db.rollback()
    _user(db, email="same@example.com")
    with pytest.raises(IntegrityError):
        _user(db, email="same@example.com")
    db.rollback()


def test_report_checks(db):
    uid = _user(db)
    up = _upload(db, uid)
    rid = _report(db, up, uid, extra_request="가" * 200)
    assert db.execute(text("SELECT status FROM reports WHERE id = :i"), {"i": rid}).scalar_one() == "GENERATING"
    with pytest.raises(IntegrityError):
        _report(db, up, uid, extra_request="가" * 201)
    db.rollback()
    uid = _user(db)
    up = _upload(db, uid)
    with pytest.raises(IntegrityError):
        _report(db, up, uid, status="PUBLISHED")
    db.rollback()


def test_consult_checks_and_unique(db):
    uid = _user(db)
    up = _upload(db, uid)
    insert = (
        "INSERT INTO consults (consult_id, received_at, week_key, upload_id, channel, customer_name, phone, "
        "email, inquiry_type, content, status, agent, satisfaction) VALUES (:cid, now(), '2026-W48', :up, "
        ":ch, '가상', '010-0000-0000', 'c@example.com', '배송', '내용', '완료', '상담원01', :sat)"
    )
    db.execute(text(insert), {"cid": "C1", "up": up, "ch": "채팅", "sat": 5})
    db.flush()
    for params in (
        {"cid": "C1", "up": up, "ch": "채팅", "sat": None},  # 같은 업로드 안 상담ID 중복
        {"cid": "C2", "up": up, "ch": "팩스", "sat": None},
        {"cid": "C3", "up": up, "ch": "채팅", "sat": 6},
    ):
        with pytest.raises(IntegrityError), db.begin_nested():
            db.execute(text(insert), params)


def test_issue_status_needs_action_fields(db):
    uid = _user(db)
    rid = _report(db, _upload(db, uid), uid)
    insert = (
        "INSERT INTO issues (report_id, rule, title, product_or_type, department, status, action_note, "
        "action_result) VALUES (:r, 'R2', 't', 'p', 'ops', :s, :n, :res)"
    )
    db.execute(text(insert), {"r": rid, "s": "OPEN", "n": None, "res": None})
    for params in (
        {"r": rid, "s": "IN_PROGRESS", "n": None, "res": None},
        {"r": rid, "s": "RESOLVED", "n": "조치", "res": None},
        {"r": rid, "s": "OPEN", "n": None, "res": None, "dept": "marketing"},
    ):
        sql = insert if "dept" not in params else insert.replace("'ops'", ":dept")
        with pytest.raises(IntegrityError), db.begin_nested():
            db.execute(text(sql), params)


def test_report_read_is_unique_per_user(db):
    uid = _user(db)
    rid = _report(db, _upload(db, uid), uid)
    sql = "INSERT INTO report_reads (report_id, user_id) VALUES (:r, :u)"
    db.execute(text(sql), {"r": rid, "u": uid})
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(sql), {"r": rid, "u": uid})

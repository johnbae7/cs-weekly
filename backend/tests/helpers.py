"""시험 공통 도구: 계정 만들기, 로그인 헤더, 보안 이벤트 읽기(소유자 연결)."""

from sqlalchemy import text

from app.core.security import create_access_token
from app.models import Recipient, User
from tests.conftest import TEST_PASSWORD_HASH


def make_user(db, email, role=None, status="ACTIVE", group=None, name="시험계정"):
    user = User(
        email=email, password_hash=TEST_PASSWORD_HASH, name=name, role=role, recipient_group=group, status=status
    )
    db.add(user)
    db.commit()
    return user


def make_recipient(db, email, group="cs"):
    row = Recipient(email=email, recipient_group=group, name="수신자")
    db.add(row)
    db.commit()
    return row


def auth(user) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def events(db, action=None):
    sql = "SELECT user_id, action, target, result, reason FROM security_events"
    if action:
        sql += " WHERE action = :a"
    return db.execute(text(sql + " ORDER BY id"), {"a": action} if action else {}).mappings().all()


def status_of(db, user_id):
    return db.execute(text("SELECT status FROM users WHERE id = :i"), {"i": user_id}).scalar_one()


# 시험용 수신자 허용 목록 (이메일, 그룹)
RECIPIENTS = [("cs1@example.com", "cs"), ("cs2@example.com", "cs"), ("ops1@example.com", "ops"), ("exec1@example.com", "exec")]

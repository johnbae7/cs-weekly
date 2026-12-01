"""1단계: 시드 계정 6개·수신자 (T7-1-3)."""

import pytest
from sqlalchemy import select

from app.core.security import hash_password, verify_password
from app.models import Recipient, User
from scripts.seed import seed

PASSWORD = "seed-test-password"


def test_seed_creates_six_active_accounts(db):
    result = seed(db, PASSWORD)
    assert result == {"created": 6, "updated": 0, "recipients": 3}
    users = db.scalars(select(User)).all()
    assert len(users) == 6
    assert {u.status for u in users} == {"ACTIVE"}
    roles = sorted((u.role, u.recipient_group) for u in users)
    assert roles == [
        ("recipient", "cs"), ("recipient", "exec"), ("recipient", "ops"),
        ("reviewer", None), ("uploader", None), ("uploader", None),
    ]
    for u in users:
        assert u.password_hash != PASSWORD
        assert verify_password(PASSWORD, u.password_hash)
        assert not verify_password("wrong-password", u.password_hash)


def test_seed_is_idempotent(db):
    seed(db, PASSWORD)
    assert seed(db, PASSWORD) == {"created": 0, "updated": 6, "recipients": 3}
    assert len(db.scalars(select(User)).all()) == 6
    recipients = db.scalars(select(Recipient)).all()
    assert sorted(r.recipient_group for r in recipients) == ["cs", "exec", "ops"]
    assert all(r.email.endswith("@example.com") and r.active for r in recipients)


def test_seed_rejects_short_password(db):
    with pytest.raises(ValueError):
        seed(db, "short")


def test_password_hash_rejects_overlong_input():
    with pytest.raises(ValueError):
        hash_password("가" * 30)  # 90바이트

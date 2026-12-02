"""테스트 계정 6개와 수신자 허용 목록 시드 (T7-1-3, W2-03).

- 계정: 작성자 2, 검토자 1, 수신자 3(cs·ops·exec). 모두 열람 승인(ACTIVE) 상태로 만든다.
- 비밀번호는 환경 변수 SEED_PASSWORD에서 읽어 bcrypt 해시로 저장한다(코드에 쓰지 않음).
- 메일 주소는 example.com(실제로 배달되지 않는 예약 도메인)만 쓴다. 실제 발송 시험 때는
  recipients를 API-11로 테스트 주소로 바꾼다.
- 상담기록과 공격 정답표는 넣지 않는다.
- 여러 번 실행해도 중복되지 않는다(이메일 기준으로 갱신).
- 소유자 계정(MIGRATION_DATABASE_URL)으로 실행한다. 없으면 DATABASE_URL을 쓴다.

실행: cd backend && .venv/bin/python -m scripts.seed
"""

import argparse
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from app.core.password_policy import password_problems
from app.core.security import hash_password
from app.models import Recipient, User
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote

# (email, name, department, role, recipient_group)
SEED_USERS = [
    ("uploader1@example.com", "작성자1", "CS팀", "uploader", None),
    ("uploader2@example.com", "작성자2", "CS팀", "uploader", None),
    ("reviewer@example.com", "CS팀장", "CS팀", "reviewer", None),
    ("recipient.cs@example.com", "CS팀 수신자", "CS팀", "recipient", "cs"),
    ("recipient.ops@example.com", "상품물류 수신자", "상품·물류", "recipient", "ops"),
    ("recipient.exec@example.com", "경영진 수신자", "경영진", "recipient", "exec"),
]


def seed(db: Session, password: str) -> dict[str, int]:
    problems = password_problems(password)
    if problems:
        raise ValueError("SEED_PASSWORD가 비밀번호 규칙에 맞지 않습니다: " + " ".join(problems))

    reviewer_id: int | None = None
    created = updated = 0
    # 검토자를 먼저 만들어 다른 계정의 approved_by로 쓴다
    ordered = sorted(SEED_USERS, key=lambda u: u[3] != "reviewer")
    for email, name, department, role, group in ordered:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash="")
            db.add(user)
            created += 1
        else:
            updated += 1
        user.password_hash = hash_password(password)
        user.name = name
        user.department = department
        user.role = role
        user.recipient_group = group
        user.status = "ACTIVE"
        db.flush()
        if role == "reviewer":
            reviewer_id = user.id
        user.approved_by = reviewer_id if role != "reviewer" else None

    recipients = 0
    for email, name, _department, role, group in SEED_USERS:
        if role != "recipient":
            continue
        row = db.scalar(select(Recipient).where(Recipient.email == email))
        if row is None:
            row = Recipient(email=email)
            db.add(row)
        row.recipient_group = group
        row.name = name
        row.active = True
        recipients += 1

    db.commit()
    return {"created": created, "updated": updated, "recipients": recipients}


def main() -> int:
    parser = argparse.ArgumentParser(description="테스트 계정·수신자 시드")
    parser.add_argument("--allow-remote", action="store_true", help=ALLOW_REMOTE_HELP)
    args = parser.parse_args()
    settings = get_settings()
    if not settings.seed_password:
        print("SEED_PASSWORD 환경 변수가 비어 있습니다. .env에 값을 넣고 다시 실행하십시오.", file=sys.stderr)
        return 1
    url = normalize_db_url(settings.owner_database_url)
    if not url:
        print("MIGRATION_DATABASE_URL(또는 DATABASE_URL) 환경 변수가 비어 있습니다.", file=sys.stderr)
        return 1
    if refuse_remote([url], args.allow_remote):
        return 1
    engine = create_engine(url, connect_args=connect_args_for(url))
    with Session(engine) as db:
        result = seed(db, settings.seed_password)
    engine.dispose()
    print(f"시드 완료: 계정 새로 {result['created']}개, 갱신 {result['updated']}개, 수신자 {result['recipients']}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

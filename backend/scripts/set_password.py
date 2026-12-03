"""계정 비밀번호를 DB에서 직접 다시 정한다 (비상 복구용).

쓰는 때: 팀장(검토자) 전원이 비밀번호를 잊었거나 인증 코드 메일을 받을 수 없어 아무도 로그인하지 못할 때.
평소에는 로그인 화면의 '비밀번호를 잊으셨나요?'(메일로 재설정)를 쓴다.

- 소유자 계정(MIGRATION_DATABASE_URL)으로 실행한다. DB에 접속할 수 있는 관리자만 쓸 수 있다.
- 비밀번호는 화면에 보이지 않게 두 번 입력받는다(명령줄 인자나 파일로 받지 않는다).
- 비밀번호 규칙은 가입 때와 같다. 바꾸면 그 계정의 로그인 잠금을 풀고 발급된 토큰을 모두 무효로 만든다.
- --email로 주소도 바꿀 수 있다(인증 코드를 받을 수 있는 주소로 옮길 때).

실행: cd backend && .venv/bin/python -m scripts.set_password --account reviewer@example.com
      cd backend && .venv/bin/python -m scripts.set_password --account old@example.com --email new@example.com
"""

import argparse
import getpass
import sys

from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from app.core.password_policy import password_problems
from app.core.security import hash_password
from app.models import User


def main() -> int:
    parser = argparse.ArgumentParser(description="계정 비밀번호 비상 재설정")
    parser.add_argument("--account", required=True, help="대상 계정의 현재 이메일")
    parser.add_argument("--email", help="바꿀 새 이메일(선택)")
    args = parser.parse_args()

    url = normalize_db_url(get_settings().owner_database_url)
    if not url:
        print("MIGRATION_DATABASE_URL(또는 DATABASE_URL)이 비어 있습니다.", file=sys.stderr)
        return 1
    engine = create_engine(url, connect_args=connect_args_for(url))
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == args.account.strip().lower()))
        if user is None or user.status == "DELETED":
            print("계정을 찾을 수 없습니다.", file=sys.stderr)
            return 1
        new_email = (args.email or user.email).strip().lower()
        if new_email != user.email and db.scalar(select(User.id).where(User.email == new_email)) is not None:
            print("새 이메일을 이미 다른 계정이 쓰고 있습니다.", file=sys.stderr)
            return 1
        first = getpass.getpass("새 비밀번호: ")
        if first != getpass.getpass("새 비밀번호 확인: "):
            print("두 번 입력한 비밀번호가 다릅니다.", file=sys.stderr)
            return 1
        problems = password_problems(first, email=new_email, name=user.name)
        if problems:
            print(" ".join(problems), file=sys.stderr)
            return 1
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                email=new_email, password_hash=hash_password(first), token_version=User.token_version + 1,
                failed_login_count=0, locked_until=None,
            )
        )
        db.execute(
            # 앱 계정은 security_events에 INSERT만 할 수 있다. 소유자 계정으로도 기록은 남긴다
            User.__table__.metadata.tables["security_events"].insert().values(
                user_id=user.id, action="password_reset_admin", target=f"user:{user.id}", result="allowed",
                reason="scripts.set_password",
            )
        )
        db.commit()
        print(f"바꿨습니다: 계정 {user.id} ({user.role or '역할 없음'}, {user.status}). 이전 토큰은 모두 무효입니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""앱 DB 계정(cs_app) 권한 적용: psql 없이 scripts/db_roles.sql을 실행한다 (B-11 A안, docs/contract.md 8절).

- 소유자 계정(MIGRATION_DATABASE_URL)으로만 실행한다. DATABASE_URL(앱 계정)로 대신하지 않는다.
- 로컬 DB가 아니면 --allow-remote가 있어야 실행한다(scripts/_guard.py와 같은 안전장치).
- db_roles.sql은 '없으면 만들고, 권한을 모두 거둔 뒤 다시 준다'라서 여러 번 실행해도 결과가 같다.
- 실행 순서: alembic upgrade head → python -m scripts.apply_roles → 첫 팀장 계정 → 서버 시작.
  테이블을 새로 만드는 마이그레이션 뒤에도 다시 실행한다.
- cs_app 비밀번호는 SQL 파일에 없다. --password-env <변수 이름>을 주면 그 환경 변수의 값으로 정한다
  (값은 출력하지 않는다. Kubernetes Job에서는 Secret을 환경 변수로 넣는다). 주지 않으면 비밀번호는 바꾸지 않는다.

실행: cd backend && python -m scripts.apply_roles [--allow-remote] [--password-env CS_APP_PASSWORD]
"""

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote

ROLES_SQL = Path(__file__).with_name("db_roles.sql")
APP_ROLE = "cs_app"


def _set_password(conn: Connection, password: str) -> None:
    """ALTER ROLE은 바인드 변수를 받지 않으므로 드라이버의 문자열 인용으로 넣는다."""
    from psycopg import sql

    raw = conn.connection.driver_connection
    stmt = sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(APP_ROLE), sql.Literal(password))
    conn.exec_driver_sql(stmt.as_string(raw))


def apply_roles(url: str, password: str | None = None) -> dict[str, list[str]]:
    """db_roles.sql을 한 트랜잭션으로 실행하고, 적용된 표별 권한을 돌려준다."""
    engine = create_engine(url, connect_args=connect_args_for(url))
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(ROLES_SQL.read_text(encoding="utf-8"))
            if password is not None:
                _set_password(conn, password)
            rows = conn.execute(
                text(
                    "SELECT table_name, privilege_type FROM information_schema.table_privileges "
                    "WHERE grantee = :r AND table_schema = 'public' ORDER BY table_name, privilege_type"
                ),
                {"r": APP_ROLE},
            ).all()
    finally:
        engine.dispose()
    grants: dict[str, list[str]] = {}
    for table, privilege in rows:
        grants.setdefault(table, []).append(privilege)
    return grants


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="앱 DB 계정(cs_app) 권한 적용(db_roles.sql, psql 없이)")
    parser.add_argument("--allow-remote", action="store_true", help=ALLOW_REMOTE_HELP)
    parser.add_argument(
        "--password-env",
        metavar="NAME",
        help="cs_app 비밀번호를 이 환경 변수의 값으로 정한다(값은 출력하지 않음). 없으면 비밀번호를 바꾸지 않는다",
    )
    args = parser.parse_args(argv)

    url = normalize_db_url(get_settings().migration_database_url)
    if not url:
        print("MIGRATION_DATABASE_URL(소유자 계정)이 비어 있습니다. 이 스크립트는 소유자 계정으로만 실행합니다.", file=sys.stderr)
        return 1
    if refuse_remote([url], args.allow_remote):
        return 1

    password = None
    if args.password_env:
        password = os.environ.get(args.password_env, "")
        if not password:
            print(f"환경 변수 {args.password_env}가 비어 있습니다. 비밀번호를 정하지 않고 멈춥니다.", file=sys.stderr)
            return 1

    grants = apply_roles(url, password)
    print(f"{APP_ROLE} 권한 적용 완료: 표 {len(grants)}개")
    for table, privileges in grants.items():
        print(f"  {table}: {', '.join(privileges)}")
    if password is None:
        print(f"비밀번호는 바꾸지 않았습니다. 처음이면 --password-env로 정하십시오({APP_ROLE}은 비밀번호가 없으면 접속할 수 없습니다).")
    else:
        print("비밀번호를 정했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""앱 DB 계정(cs_app) 권한 적용: psql 없이 scripts/db_roles.sql을 실행한다 (B-11 A안, docs/contract.md 8절).

- 소유자 계정(MIGRATION_DATABASE_URL)으로만 실행한다. DATABASE_URL(앱 계정)로 대신하지 않는다.
- 로컬 DB가 아니면 --allow-remote가 있어야 실행한다(scripts/_guard.py와 같은 안전장치).
- db_roles.sql은 '없으면 만들고, 권한을 모두 거둔 뒤 다시 준다'라서 여러 번 실행해도 결과가 같다.
- 실행 순서: alembic upgrade head → python -m scripts.apply_roles → 첫 팀장 계정 → 서버 시작.
  테이블을 새로 만드는 마이그레이션 뒤에도 다시 실행한다.
- cs_app 비밀번호는 SQL 파일에 없다. --password-env <변수 이름>을 주면 그 환경 변수의 값으로 정한다
  (값은 출력하지 않는다. Kubernetes Job에서는 Secret을 환경 변수로 넣는다). 주지 않으면 비밀번호는 바꾸지 않는다.
- 비밀번호는 평문으로 보내지 않는다. 이 스크립트에서 SCRAM-SHA-256 값을 만들어 ALTER ROLE에 넣는다
  (DB 서버의 문장 로그(log_statement)에 평문이 남지 않게. psql의 비밀번호 변경 명령과 같은 방식).
- 실행 계정에는 cs_app을 만들고 비밀번호를 바꿀 권한이 있어야 한다(CREATEROLE, PostgreSQL 16 이상은 cs_app에 대한 ADMIN
  → cs_app을 만든 계정 또는 RDS 마스터 계정). 권한이 없으면 아무것도 바꾸지 않고 멈춘다(한 트랜잭션).

실행: cd backend && python -m scripts.apply_roles [--allow-remote] [--password-env CS_APP_PASSWORD]
"""

import argparse
import base64
import hashlib
import hmac
import os
import secrets
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote

ROLES_SQL = Path(__file__).with_name("db_roles.sql")
APP_ROLE = "cs_app"
SCRAM_ITERATIONS = 4096  # PostgreSQL 기본값(scram_iterations)


def scram_sha256_verifier(password: str, salt: bytes | None = None, iterations: int = SCRAM_ITERATIONS) -> str:
    """PostgreSQL이 저장하는 SCRAM-SHA-256 값(RFC 5802·7677)을 클라이언트에서 만든다.

    형식: SCRAM-SHA-256$<반복 횟수>:<salt b64>$<StoredKey b64>:<ServerKey b64>
    (PostgreSQL은 비밀번호 정규화(SASLprep)를 하지만, 이 함수는 하지 않는다 → ASCII 비밀번호를 쓴다.)
    """
    salt = secrets.token_bytes(16) if salt is None else salt
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()

    def b64(b: bytes) -> str:
        return base64.b64encode(b).decode("ascii")

    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def _set_password(conn: Connection, password: str) -> None:
    """평문 대신 SCRAM 값을 보낸다. ALTER ROLE은 바인드 변수를 받지 않으므로 드라이버의 문자열 인용으로 넣는다."""
    from psycopg import sql

    raw = conn.connection.driver_connection
    verifier = scram_sha256_verifier(password)
    stmt = sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(APP_ROLE), sql.Literal(verifier))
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

    try:
        grants = apply_roles(url, password)
    except DBAPIError as exc:
        # 예외 문자열에는 실행한 SQL(SCRAM 값)이 들어 있어 그대로 출력하지 않는다. 오류 코드와 첫 줄만 쓴다
        diag = getattr(exc.orig, "diag", None)
        code = getattr(exc.orig, "sqlstate", None) or "?"
        primary = getattr(diag, "message_primary", None) or type(exc.orig).__name__
        print(f"권한 적용 실패({code}): {primary}", file=sys.stderr)
        if code == "42501":
            print(
                f"실행 계정에 권한이 없습니다. 테이블 소유자이면서 {APP_ROLE}을 만들고 비밀번호를 바꿀 수 있는 계정"
                f"(CREATEROLE, PostgreSQL 16 이상은 {APP_ROLE}에 대한 ADMIN. 예: {APP_ROLE}을 만든 계정·RDS 마스터 계정)으로 실행하십시오."
                " 아무것도 바뀌지 않았습니다.",
                file=sys.stderr,
            )
        return 1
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

"""소유자 계정으로 DB를 직접 고쳤을 때 보안 기록에 한 줄을 남긴다 (0009 작업과 함께 추가, docs/prd.md 11장).

앱을 거치지 않은 수정(시연용 이름 변경, 시험 데이터 삭제 등)은 보안 기록이 남지 않는다. 고치기 전이나 직후에
이 스크립트로 '무엇을, 몇 건'만 남긴다. 원문·개인정보·SQL 문장은 기록하지 않는다(설명은 80자까지, 숫자·글자만 요약).

실행: cd backend && .venv/bin/python -m scripts.admin_sql_log --what "시험 이슈 삭제" --table issues --rows 2
"""

import argparse
import re
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from app.services import guardrails
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote

_TABLE = re.compile(r"^[a-z_]{1,40}$")
_MAX_WHAT = 80


def build_reason(what: str, rows: int) -> str:
    """기록할 문장을 만든다. 개인정보 형태(전화·이메일 등)는 가리고 줄바꿈을 없앤다."""
    cleaned = guardrails.mask_pii(" ".join(what.split()))[0][:_MAX_WHAT]
    return f"rows={rows} what={cleaned}"


def log(db: Session, table: str, what: str, rows: int) -> None:
    db.execute(
        text("INSERT INTO security_events (action, target, result, reason) VALUES ('admin_sql', :target, 'allowed', :reason)"),
        {"target": f"table:{table}", "reason": build_reason(what, rows)},
    )
    db.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="DB 직접 수정 기록(admin_sql) 남기기")
    parser.add_argument("--what", required=True, help="무엇을 했는지 짧게(80자까지). 원문·개인정보를 적지 않는다")
    parser.add_argument("--table", required=True, help="고친 표 이름(예: issues)")
    parser.add_argument("--rows", required=True, type=int, help="바뀐 행 수")
    parser.add_argument("--allow-remote", action="store_true", help=ALLOW_REMOTE_HELP)
    args = parser.parse_args()
    if not _TABLE.match(args.table) or args.rows < 0:
        print("표 이름은 영문 소문자와 밑줄만, 행 수는 0 이상이어야 합니다.", file=sys.stderr)
        return 1
    url = normalize_db_url(get_settings().migration_database_url)
    if not url:
        print("MIGRATION_DATABASE_URL(소유자 계정)이 비어 있습니다.", file=sys.stderr)
        return 1
    if refuse_remote([url], args.allow_remote):
        return 1
    engine = create_engine(url, connect_args=connect_args_for(url))
    with Session(engine) as db:
        log(db, args.table, args.what, args.rows)
    engine.dispose()
    print(f"보안 기록에 남겼습니다: admin_sql table:{args.table} rows={args.rows}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

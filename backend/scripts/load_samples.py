"""가상 데이터 파일을 한꺼번에 업로드로 넣는다 (로컬·개발 전용).

- 업로드 API와 같은 검증(upload_parser)과 같은 저장 함수(save_upload)를 쓴다. 검증을 건너뛰지 않는다.
- 앱 계정(DATABASE_URL)으로 넣는다. 서버가 넣는 것과 같은 권한이다.
- 같은 작성자가 같은 파일 이름·같은 기간으로 이미 올린 주는 건너뛴다(다시 실행해도 중복되지 않음).
- 아직 오지 않은 날짜가 든 주는 넣지 않는다(업로드 API와 같은 규칙). 그 주가 지난 뒤 다시 실행하면 들어간다.
- --include-future를 주면 그 규칙 하나만 풀어 52주를 모두 넣는다(시연·검증용). 나머지 검증은 그대로 한다.

실행: cd backend && .venv/bin/python -m scripts.load_samples                      # data/year2026 전체(CSV)
      cd backend && .venv/bin/python -m scripts.load_samples --include-future     # 아직 오지 않은 주까지 52주 전체
      cd backend && .venv/bin/python -m scripts.load_samples --weeks W45 W46 W47 W48
      cd backend && .venv/bin/python -m scripts.load_samples --email uploader2@example.com --dir ../data/samples
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal, get_engine
from app.models import Upload, User
from app.services import upload_parser
from app.services.upload_parser import UploadInvalid, parse_upload
from app.services.uploads import save_upload
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote


def main() -> int:
    parser = argparse.ArgumentParser(description="가상 상담 데이터 일괄 업로드")
    parser.add_argument("--dir", default=str(Path(__file__).resolve().parents[2] / "data" / "year2026"))
    parser.add_argument("--email", default="uploader1@example.com", help="업로드를 소유할 작성자 계정")
    parser.add_argument("--weeks", nargs="*", help="넣을 주(예: W47 W48). 없으면 폴더의 W*.csv 전체")
    parser.add_argument("--include-future", action="store_true", help="아직 오지 않은 주도 넣는다(52주 전체, 시연·검증용)")
    parser.add_argument("--allow-remote", action="store_true", help=ALLOW_REMOTE_HELP)
    args = parser.parse_args()

    if get_engine() is None:
        print("DATABASE_URL 환경 변수가 비어 있습니다.", file=sys.stderr)
        return 1
    if refuse_remote([get_settings().database_url, get_settings().migration_database_url], args.allow_remote):
        return 1
    if args.include_future:
        # 이 실행에서만 '지금'을 먼 뒤로 본다. 서버의 업로드 API 규칙은 바뀌지 않는다
        upload_parser._now = lambda: datetime(9999, 1, 1, tzinfo=UTC)
    folder = Path(args.dir)
    files = sorted(folder.glob("W??.csv"))
    if args.weeks:
        wanted = {w.upper() for w in args.weeks}
        files = [f for f in files if f.stem.upper() in wanted]
    if not files:
        print(f"넣을 파일이 없습니다: {folder}", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()))
        if user is None or user.role != "uploader" or user.status != "ACTIVE":
            print("활성 작성자 계정이 아닙니다. 먼저 시드를 실행하십시오.", file=sys.stderr)
            return 1
        added = skipped = rows = future = 0
        for path in files:
            try:
                parsed = parse_upload(path.name, path.read_bytes())
            except UploadInvalid as exc:
                if all("아직 오지 않은 날짜" in e["reason"] for e in exc.errors):
                    future += 1  # 미리 만들어 둔 파일이다. 그 주가 지난 뒤에 넣는다
                    continue
                print(f"{path.name}: 검증 실패 {exc.errors[:3]}", file=sys.stderr)
                return 1
            exists = db.scalar(
                select(Upload.id).where(
                    Upload.uploader_id == user.id,
                    Upload.file_name == parsed.file_name,
                    Upload.period_start == parsed.period_start,
                    Upload.period_end == parsed.period_end,
                )
            )
            if exists:
                skipped += 1
                continue
            upload = save_upload(db, user, parsed)
            added += 1
            rows += upload.row_count
    print(f"업로드 {added}개 추가({rows:,}행), {skipped}개는 이미 있어 건너뜀, {future}개는 아직 오지 않은 주라 넣지 않음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

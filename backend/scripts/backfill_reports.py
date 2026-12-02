"""지난 기간 보고서를 한꺼번에 만든다 (로컬·개발 전용). 게시판에서 지난 달 기록을 볼 수 있게 하기 위한 것이다.

- 보고서가 아직 없는 업로드마다, 직전 기간 업로드를 비교 기준으로 해서 서비스와 같은 생성 코드로 만든다
  (집계 → 가드레일 → LLM → 판정 → 이슈 등록). 오래된 주부터 차례로 만든다(8절·재발 연결이 시간 순서대로 되게).
- 메일은 보내지 않는다. 2트랙은 바로 게시하고, 1트랙은 --approve를 주면 활성 검토자 이름으로 승인해 게시한다.
  --approve 없이 돌리면 1트랙 보고서는 '승인 대기'로 남는다.
- 만든 시각과 게시 시각은 그 기간이 끝난 다음 날 오전 9시(한국 시간)로 맞춘다(오늘 날짜로 몰리지 않게).
- LLM: 설정된 업체 순서 뒤에 mock을 붙여, 업체가 모두 실패해도(사용량 한도 등) 보고서는 만들어지게 한다.
  어느 업체가 썼는지는 reports.llm_provider에 남는다. --mock-only를 주면 외부 호출 없이 mock만 쓴다.

실행: cd backend && .venv/bin/python -m scripts.backfill_reports --approve
"""

import argparse
import sys
import time
from datetime import datetime, timedelta
from datetime import time as clock
from zoneinfo import ZoneInfo

from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.database import SessionLocal, get_engine
from app.models import Report, Upload, User
from app.services import delivery, generation, review
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote

KST = ZoneInfo("Asia/Seoul")
DONE = ("PENDING_APPROVAL", "APPROVED", "AUTO_APPROVED", "DELIVERED", "DELIVERY_FAILED", "GENERATING")


def main() -> int:
    parser = argparse.ArgumentParser(description="지난 기간 보고서 일괄 생성")
    parser.add_argument("--email", default="uploader1@example.com", help="업로드와 보고서를 가진 작성자 계정")
    parser.add_argument("--approve", action="store_true", help="1트랙 보고서를 활성 검토자 이름으로 승인해 게시한다")
    parser.add_argument("--mock-only", action="store_true", help="외부 LLM을 부르지 않고 mock만 쓴다")
    parser.add_argument("--pause", type=float, default=2.0, help="보고서 사이 쉬는 시간(초). 업체 사용량 한도 대비")
    parser.add_argument("--allow-remote", action="store_true", help=ALLOW_REMOTE_HELP)
    args = parser.parse_args()

    if get_engine() is None:
        print("DATABASE_URL 환경 변수가 비어 있습니다.", file=sys.stderr)
        return 1
    if refuse_remote([get_settings().database_url, get_settings().migration_database_url], args.allow_remote):
        return 1
    settings = get_settings()
    order = "mock" if args.mock_only else ",".join([p for p in settings.llm_providers if p != "mock"] + ["mock"])
    settings.llm_provider_order = order  # 이 실행에서만 바꾼다

    with SessionLocal() as db:
        uploader = db.scalar(select(User).where(User.email == args.email.lower()))
        reviewer = db.scalar(select(User).where(User.role == "reviewer", User.status == "ACTIVE").order_by(User.id))
        if uploader is None or uploader.role != "uploader":
            print("작성자 계정을 찾을 수 없습니다.", file=sys.stderr)
            return 1
        uploads = list(db.scalars(select(Upload).where(Upload.uploader_id == uploader.id).order_by(Upload.period_start, Upload.id)))
        has_report = set(db.scalars(select(Report.upload_id).where(Report.status.in_(DONE))))
        made, by_provider, by_status = 0, {}, {}
        for index, upload in enumerate(uploads):
            if upload.id in has_report:
                continue
            previous = uploads[index - 1] if index > 0 else None
            report = generation.create_report(
                db, requested_by=uploader.id, upload=upload, compare_upload=previous, extra_request=None
            )
            try:
                generation._generate(db, report.id, request_review=False, notify=False)
            except Exception as exc:  # noqa: BLE001  한 주가 실패해도 나머지는 계속 만든다
                db.rollback()
                db.execute(update(Report).where(Report.id == report.id, Report.status == "GENERATING").values(status="GENERATION_FAILED"))
                db.commit()
                print(f"{upload.week_key}: 실패 ({type(exc).__name__})")
                continue
            db.refresh(report)
            if report.status == "PENDING_APPROVAL" and args.approve and reviewer is not None:
                review.approve(db, reviewer, report)
                delivery.publish(db, report.id, send_mail=False)
                db.refresh(report)
            # 만든 시각·게시 시각을 그 기간이 끝난 다음 날 오전 9시로 맞춘다
            stamp = datetime.combine(upload.period_end + timedelta(days=1), clock(9, 0), tzinfo=KST)
            values = {"created_at": stamp, "updated_at": stamp}
            if report.published_at is not None:
                values["published_at"] = stamp
            db.execute(update(Report).where(Report.id == report.id).values(**values))
            db.commit()
            made += 1
            by_provider[report.llm_provider] = by_provider.get(report.llm_provider, 0) + 1
            by_status[report.status] = by_status.get(report.status, 0) + 1
            rules = ",".join(dict.fromkeys(r["rule"] for r in report.review_reasons or [])) or "-"
            print(f"{upload.week_key}: {report.status} {report.track} 위험도 {report.risk_score} 사유 {rules} ({report.llm_provider})")
            time.sleep(args.pause)
    print(f"보고서 {made}건 생성. 업체별 {by_provider}, 상태별 {by_status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

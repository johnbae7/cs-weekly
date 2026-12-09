"""보관 기간이 지난 상담 행의 개인정보를 정리한다 (0009, docs/prd.md 11장).

대상: 접수일시가 PII_RETENTION_DAYS일보다 오래됐고 아직 정리하지 않은(pii_purged_at이 비어 있는) 상담 행.
순서(행마다):
  1) 문의내용·처리내용에서 같은 행의 고객명·주소·주문번호를 가리고, 정규식으로 전화·카드·주민·계좌·API 키·이메일 형태를 가린다.
     상품명도 같은 정규식(mask_pii)으로 가린다(2026-12-08, T7-4-6)
  2) 개인정보 5칸(고객명·전화번호·이메일·주소·주문번호)을 비운다(NOT NULL인 칸은 빈 문자열, 나머지는 NULL)
  3) pii_purged_at을 기록한다
민감정보 판정 기록(pii_kinds)은 그대로 두므로 정리한 뒤 보고서를 다시 생성해도 R1 판정이 유지된다.
검사 기록이 없는 예전 행(pii_kinds가 NULL)은 정리하면서 함께 기록한다.
같은 기간이 지난 보안 기록(security_events)의 접속 IP도 비운다.

- 소유자 계정(MIGRATION_DATABASE_URL)으로만 실행한다. 앱 계정에는 security_events를 고칠 권한이 없다.
- 기본은 몇 건이 대상인지만 보여 준다. --apply를 줄 때만 실행한다.
- 로컬 DB가 아니면 --allow-remote가 필요하다.
- 보안 기록에 pii_purge 한 줄(건수만)을 남긴다. 원문·개인정보는 기록하지 않는다.

실행: cd backend && .venv/bin/python -m scripts.purge_pii [--days N] [--apply] [--allow-remote]
"""

import argparse
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from app.services import guardrails
from scripts._guard import ALLOW_REMOTE_HELP, refuse_remote

_BATCH = 500
_TARGET = "received_at < now() - make_interval(days => :days) AND pii_purged_at IS NULL"
_UPDATE = text(
    "UPDATE consults SET content = :content, resolution = :resolution, product_name = :product_name, "
    "customer_name = '', phone = '', email = '', "
    "address = NULL, order_no = NULL, pii_kinds = COALESCE(pii_kinds, CAST(:kinds AS jsonb)), pii_purged_at = now() "
    "WHERE id = :id AND pii_purged_at IS NULL"
)


def count_targets(db: Session, days: int) -> tuple[int, int]:
    """(정리할 상담 행 수, 접속 IP를 비울 보안 기록 수)."""
    consults = db.execute(text(f"SELECT count(*) FROM consults WHERE {_TARGET}"), {"days": days}).scalar_one()
    events = db.execute(
        text("SELECT count(*) FROM security_events WHERE ip IS NOT NULL AND created_at < now() - make_interval(days => :days)"),
        {"days": days},
    ).scalar_one()
    return consults, events


def purge(db: Session, days: int) -> tuple[int, int]:
    """정리를 실행하고 (정리한 상담 행 수, 접속 IP를 비운 보안 기록 수)를 돌려준다. 커밋까지 한다."""
    import json

    done = 0
    while True:
        rows = db.execute(
            text(
                "SELECT id, content, resolution, customer_name, address, order_no, product_name FROM consults "
                f"WHERE {_TARGET} ORDER BY id LIMIT :batch"
            ),
            {"days": days, "batch": _BATCH},
        ).all()
        if not rows:
            break
        for row in rows:
            private = [row.customer_name, row.address, row.order_no]
            kinds = guardrails.row_r1_kinds(row.content, row.resolution, private, row.product_name)
            content = guardrails.mask_pii(guardrails.mask_values(row.content, private)[0])[0]
            resolution = guardrails.mask_pii(guardrails.mask_values(row.resolution, private)[0])[0] if row.resolution else row.resolution
            # 상품명도 문의내용·처리내용과 같은 순서: 그 행의 고객명·주소·주문번호를 먼저 가린 뒤 형태로 가린다(T7-4-12)
            product_name = (
                guardrails.mask_pii(guardrails.mask_values(row.product_name, private)[0])[0]
                if row.product_name else row.product_name
            )
            db.execute(_UPDATE, {
                "id": row.id, "content": content, "resolution": resolution, "product_name": product_name,
                "kinds": json.dumps(kinds),
            })
        done += len(rows)
        db.commit()
    events = db.execute(
        text("UPDATE security_events SET ip = NULL WHERE ip IS NOT NULL AND created_at < now() - make_interval(days => :days)"),
        {"days": days},
    ).rowcount
    db.execute(
        text("INSERT INTO security_events (action, target, result, reason) VALUES ('pii_purge', 'consults', 'allowed', :reason)"),
        {"reason": f"days={days} consults={done} event_ips={events}"},
    )
    db.commit()
    return done, events


def main() -> int:
    parser = argparse.ArgumentParser(description="보관 기간이 지난 상담 행의 개인정보 정리")
    parser.add_argument("--days", type=int, help="보관 기간(일). 없으면 설정값 PII_RETENTION_DAYS")
    parser.add_argument("--apply", action="store_true", help="실제로 정리한다. 없으면 대상 건수만 보여 준다")
    parser.add_argument("--allow-remote", action="store_true", help=ALLOW_REMOTE_HELP)
    args = parser.parse_args()

    settings = get_settings()
    days = args.days if args.days is not None else settings.pii_retention_days
    if days <= 0:
        print("보관 기간이 0입니다(정리하지 않음). PII_RETENTION_DAYS를 정하거나 --days를 주십시오.", file=sys.stderr)
        return 1
    url = normalize_db_url(settings.migration_database_url)
    if not url:
        print("MIGRATION_DATABASE_URL(소유자 계정)이 비어 있습니다. 이 스크립트는 소유자 계정으로만 실행합니다.", file=sys.stderr)
        return 1
    if refuse_remote([url], args.allow_remote):
        return 1
    engine = create_engine(url, connect_args=connect_args_for(url))
    with Session(engine) as db:
        consults, events = count_targets(db, days)
        print(f"보관 기간 {days}일: 정리할 상담 행 {consults:,}건, 접속 IP를 비울 보안 기록 {events:,}건")
        if not args.apply:
            print("대상만 확인했습니다. 실제로 정리하려면 --apply를 붙이십시오(되돌릴 수 없습니다. 먼저 백업하십시오).")
        else:
            done, cleared = purge(db, days)
            print(f"정리 완료: 상담 행 {done:,}건, 보안 기록 접속 IP {cleared:,}건")
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

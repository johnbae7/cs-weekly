"""최근 N주 문의 유형·상품 순위 추이 (API-27 / T6-4-1). 숫자는 SQL로 센다.

- 주는 업로드의 week_key 기준이다. 같은 주에 업로드가 여러 개면 가장 나중에 올린 것 하나만 쓴다(겹쳐 세지 않게).
- 개인정보는 쓰지 않는다(유형·상품 건수만). 그래서 열람 승인된 모든 역할이 볼 수 있다.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Upload
from app.services import aggregator

TOP_PRODUCTS = 5


def _ranked(items: list[dict], key: str) -> list[dict]:
    ordered = sorted(items, key=lambda item: (-item["count"], item[key]))
    return [{"rank": i, "name": item[key], "count": item["count"]} for i, item in enumerate(ordered, start=1)]


def recent_trends(db: Session, weeks: int) -> list[dict]:
    latest = (
        select(func.max(Upload.id).label("id")).group_by(Upload.week_key).subquery()
    )
    uploads = db.scalars(
        select(Upload).join(latest, latest.c.id == Upload.id).order_by(Upload.period_start.desc()).limit(weeks)
    ).all()
    result = []
    for upload in reversed(uploads):  # 오래된 주부터
        result.append(
            {
                "week_key": upload.week_key,
                "period_start": upload.period_start,
                "period_end": upload.period_end,
                "type_ranks": _ranked(aggregator.by_type(db, upload.id), "name"),
                "product_ranks": _ranked(aggregator.top_products(db, upload.id, TOP_PRODUCTS), "product"),
            }
        )
    return result

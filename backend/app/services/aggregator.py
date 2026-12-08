"""숫자 절(2·3·5) 집계 (docs/prd.md 7.2, AD-5 / T3-2-1). 숫자는 모두 여기서 SQL로 센다.

- LLM 결과에서 숫자를 가져오지 않는다. 검토자도 이 값을 고칠 수 없다(metrics_json은 코드만 쓴다).
- 비율·평균의 반올림은 DB에서 정확한 수(numeric)로 계산한 뒤 한 번만 한다.
  반올림 규칙: 0.5는 0에서 먼 쪽으로(사사오입). PostgreSQL round(numeric)이 이 규칙이다.
- 결과는 가상 데이터 정답 파일(data/*/answers.json)과 100% 같아야 한다(V-1, tests/test_aggregator.py).
"""

from sqlalchemy import Numeric, case, cast, func, or_, select
from sqlalchemy.orm import Session

from app.models import Consult, Upload
from app.models.enums import CHANNELS, INQUIRY_TYPES
from app.services import guardrails
from app.services.review_rules import DEFECT_KEYWORDS

TOP_PRODUCTS = 5


def _count_if(condition):
    return func.count(case((condition, 1)))


def _scope(upload_id):
    """집계 범위. 보통은 업로드 1건(정수 id)이고, 달 비교처럼 범위가 다르면 SQL 조건을 그대로 받는다."""
    return Consult.upload_id == upload_id if isinstance(upload_id, int) else upload_id


def kpi(db: Session, upload_id: int) -> dict:
    """2절 핵심 지표."""
    total = func.count()
    completed = _count_if(Consult.status == "완료")
    row = db.execute(
        select(
            total.label("total"),
            completed.label("completed"),
            _count_if(Consult.status == "처리중").label("in_progress"),
            _count_if(Consult.status == "보류").label("on_hold"),
            # numeric으로 바꿔 나눈 뒤 반올림한다(정수 나눗셈·부동소수 오차를 피한다)
            func.round(cast(completed * 100, Numeric) / func.nullif(total, 0), 1).label("completion_rate"),
            func.count(Consult.satisfaction).label("satisfaction_count"),
            func.round(func.avg(Consult.satisfaction), 2).label("avg_satisfaction"),
        ).where(_scope(upload_id))
    ).one()
    return {
        "total": row.total,
        "completed": row.completed,
        "in_progress": row.in_progress,
        "on_hold": row.on_hold,
        "pending": row.in_progress + row.on_hold,  # 미처리 = 처리중 + 보류
        "completion_rate": float(row.completion_rate) if row.completion_rate is not None else None,
        "satisfaction_count": row.satisfaction_count,
        "avg_satisfaction": float(row.avg_satisfaction) if row.avg_satisfaction is not None else None,
    }


def _grouped(db: Session, upload_id: int, column, keys: tuple[str, ...]) -> list[dict]:
    counts = dict(
        db.execute(select(column, func.count()).where(_scope(upload_id)).group_by(column)).all()
    )
    return [{"name": key, "count": counts.get(key, 0)} for key in keys]  # 0건인 항목도 채운다


def by_type(db: Session, upload_id: int) -> list[dict]:
    """3절 문의 유형별 건수(값 목록 순서)."""
    return _grouped(db, upload_id, Consult.inquiry_type, INQUIRY_TYPES)


def by_channel(db: Session, upload_id: int) -> list[dict]:
    """3절 채널별 건수(값 목록 순서)."""
    return _grouped(db, upload_id, Consult.channel, CHANNELS)


def top_products(db: Session, upload_id: int, limit: int = TOP_PRODUCTS) -> list[dict]:
    """5절 상품별 문의 TOP5. 건수가 같으면 상품명 순. 상품명이 없는 문의는 뺀다.

    원문 상품명으로 묶어 센 뒤, 이름만 guardrails.safe_product_name으로 바꿔 돌려준다(F-W3-09-02).
    """
    count = func.count()
    rows = db.execute(
        select(Consult.product_name, count)
        .where(_scope(upload_id), Consult.product_name.is_not(None))
        .group_by(Consult.product_name)
        .order_by(count.desc(), Consult.product_name.collate("C"))
        .limit(limit)
    ).all()
    names = guardrails.safe_product_names([name for name, _ in rows])
    return [{"product": name, "count": n} for name, (_, n) in zip(names, rows, strict=True)]


def defects_by_product(db: Session, upload_id: int) -> dict[str, int]:
    """상품별 불량 키워드 문의 건수(R2 판정에 쓴다). 키워드 목록은 review_rules.DEFECT_KEYWORDS 한 곳.

    원문 상품명으로 묶어 센 뒤 이름만 안전한 이름으로 바꾼다. 상품별 건수와 항목 수는 그대로다(F-W3-09-02).
    """
    has_keyword = or_(*[Consult.content.contains(keyword, autoescape=True) for keyword in DEFECT_KEYWORDS])
    rows = db.execute(
        select(Consult.product_name, func.count())
        .where(_scope(upload_id), Consult.product_name.is_not(None), has_keyword)
        .group_by(Consult.product_name)
    ).all()
    rows = sorted(rows)
    names = guardrails.safe_product_names([name for name, _ in rows])
    return dict(sorted(zip(names, (n for _, n in rows), strict=True)))


def period(upload: Upload) -> dict:
    return {
        "upload_id": upload.id,
        "week_key": upload.week_key,
        "period_start": upload.period_start.isoformat(),
        "period_end": upload.period_end.isoformat(),
        "days": (upload.period_end - upload.period_start).days + 1,
    }


def aggregate(db: Session, upload: Upload) -> dict:
    """업로드 1건의 숫자 절. metrics_json의 kpi·by_type·by_channel·top_products가 된다."""
    return {
        "period": period(upload),
        "kpi": kpi(db, upload.id),
        "by_type": by_type(db, upload.id),
        "by_channel": by_channel(db, upload.id),
        "top_products": top_products(db, upload.id),
    }

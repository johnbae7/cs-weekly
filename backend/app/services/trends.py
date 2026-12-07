"""최근 N주 문의 유형·상품 순위 추이 (API-27 / T6-4-1). 숫자는 SQL로 센다.

- 주는 업로드의 week_key 기준이다. 같은 주에 업로드가 여러 개면 가장 나중에 올린 것 하나만 쓴다(겹쳐 세지 않게).
- 개인정보는 쓰지 않는다(유형·상품 건수만). 열람 승인된 모든 역할이 부를 수 있지만,
  보이는 주는 그 사용자가 보고서를 볼 수 있는 범위로 제한한다(visible_latest_uploads).
- 예외(2026-12-07 팀장 결정): 경영진은 추이에서 게시된 모든 주(1·2트랙)의 집계 숫자를 본다
  (reports.can_view_overview). 보고서 본문 열람 범위와 주간·월간 비교(period_compare)의 범위는 그대로다.
"""

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import Report, Upload, User
from app.services import aggregator
from app.services.reports import GROUPS_BY_TRACK, can_view_overview

TOP_PRODUCTS = 5


def _ranked(items: list[dict], key: str) -> list[dict]:
    ordered = sorted(items, key=lambda item: (-item["count"], item[key]))
    return [{"rank": i, "name": item[key], "count": item["count"]} for i, item in enumerate(ordered, start=1)]


def visible_latest_uploads(db: Session, user: User, *, overview: bool = False) -> list[Upload]:
    """이 사용자가 볼 수 있는 업로드 가운데 주(week_key)마다 가장 나중 것 하나. 오래된 주부터.

    보고서 열람 범위와 같은 규칙이다(위협 목록 T-36: 추이·비교 화면으로 권한 밖의 숫자를 보지 못하게).
      검토자  전체
      작성자  본인이 올린 것
      수신자  자기 그룹에 게시된 보고서가 있는 업로드(경영진은 승인 후 게시된 주만)
    overview=True(추이, API-27)일 때만 경영진은 게시된 모든 주(1·2트랙)를 본다(can_view_overview).
    주간·월간 비교는 overview 없이 불러 예전 범위 그대로다.
    """
    query = select(Upload)
    if user.role == "uploader":
        query = query.where(Upload.uploader_id == user.id)
    elif user.role != "reviewer":
        if overview and can_view_overview(user):
            tracks = list(GROUPS_BY_TRACK)  # 게시된 모든 주. 게시 전(published_at 없음) 보고서의 주는 여전히 보이지 않는다
        else:
            tracks = [track for track, groups in GROUPS_BY_TRACK.items() if user.recipient_group in groups]
        query = query.where(
            exists().where(Report.upload_id == Upload.id, Report.published_at.is_not(None), Report.track.in_(tracks))
        )
    latest: dict[str, Upload] = {}
    for upload in db.scalars(query.order_by(Upload.id)):
        latest[upload.week_key] = upload  # id가 큰 것이 나중에 올린 것
    return sorted(latest.values(), key=lambda u: (u.period_start, u.id))


def recent_trends(
    db: Session, weeks: int, user: User, *, until_week: str | None = None, end_upload: Upload | None = None
) -> list[dict]:
    """보는 사람의 범위(T-36) 안에서 최근 N개 주. 오래된 주부터.

    - until_week: 이 주까지만 센다(YYYY-Www). 없으면 가장 최근 주까지.
    - end_upload: 보고서 상세에서 쓴다. 끝 주는 이 업로드(그 보고서가 쓴 업로드)로 계산해 본문 숫자와 맞춘다.
      같은 주에 업로드가 여러 개여도 '가장 나중 것' 대신 이것을 쓴다. 보고서를 볼 수 있는지는 호출한 쪽이 먼저 검사한다.
    """
    uploads = visible_latest_uploads(db, user, overview=True)
    if end_upload is not None:
        until_week = end_upload.week_key
    if until_week is not None:
        uploads = [u for u in uploads if u.week_key <= until_week]  # YYYY-Www는 글자 순서가 곧 시간 순서
    if end_upload is not None:
        uploads = [u for u in uploads if u.week_key != end_upload.week_key] + [end_upload]
        uploads.sort(key=lambda u: (u.period_start, u.id))
    uploads = uploads[-weeks:]
    result = []
    for upload in uploads:  # 오래된 주부터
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

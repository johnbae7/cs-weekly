"""업로드 저장·목록·원본 행 조회 (API-02, 14, 03 / S2-1, S2-2)."""

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Consult, Upload, User
from app.services import guardrails
from app.services.upload_parser import ParsedUpload

PII_COLUMNS = ("customer_name", "phone", "email", "address", "order_no")
TEXT_COLUMNS = ("content", "resolution", "product_name")  # 본문·상품명 속 개인정보 형태만 가린다
_INSERT_CHUNK = 1000


def save_upload(db: Session, uploader: User, parsed: ParsedUpload) -> Upload:
    """uploads 1행과 consults 여러 행을 한 번에 저장한다(중간에 실패하면 아무것도 남지 않는다)."""
    overlap = db.scalar(
        select(func.count())
        .select_from(Upload)
        .where(Upload.period_start <= parsed.period_end, Upload.period_end >= parsed.period_start)
    )
    upload = Upload(
        uploader_id=uploader.id,
        period_start=parsed.period_start,
        period_end=parsed.period_end,
        week_key=parsed.week_key,
        file_name=parsed.file_name,
        file_type=parsed.file_type,
        encoding=parsed.encoding,
        file_size=parsed.file_size,
        row_count=len(parsed.rows),
        overlap_warning=overlap > 0,  # 기간이 겹쳐도 저장하고 경고만 한다(E-7)
    )
    db.add(upload)
    db.flush()
    for start in range(0, len(parsed.rows), _INSERT_CHUNK):
        # 모든 행의 민감정보 종류를 저장할 때 검사해 둔다(0009). 생성 때는 이 기록으로 R1을 판정한다
        chunk = [
            {
                **row,
                "upload_id": upload.id,
                "pii_kinds": guardrails.row_r1_kinds(
                    row.get("content"), row.get("resolution"),
                    [row.get("customer_name"), row.get("address"), row.get("order_no")],
                    row.get("product_name"),
                ),
            }
            for row in parsed.rows[start : start + _INSERT_CHUNK]
        ]
        db.execute(insert(Consult), chunk)
    db.commit()
    return upload


def list_uploads(db: Session, user: User) -> list[Upload]:
    """작성자는 본인 것만, 검토자는 전체."""
    query = select(Upload).order_by(Upload.period_start.desc(), Upload.id.desc())
    if user.role != "reviewer":
        query = query.where(Upload.uploader_id == user.id)
    return list(db.scalars(query))


def _mask(value: str | None) -> str | None:
    if not value:
        return value
    return value[0] + "*" * min(len(value) - 1, 8)


def list_consults(db: Session, upload: Upload, page: int, size: int) -> tuple[list[dict], int]:
    total = db.scalar(select(func.count()).select_from(Consult).where(Consult.upload_id == upload.id))
    rows = db.scalars(
        select(Consult)
        .where(Consult.upload_id == upload.id)
        .order_by(Consult.received_at, Consult.id)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    show_pii = get_settings().show_pii_in_raw_rows  # 잠정(보안 담당 협의). 기본은 가림
    items = []
    for c in rows:
        item = {
            "consult_id": c.consult_id, "received_at": c.received_at, "channel": c.channel,
            "customer_name": c.customer_name, "phone": c.phone, "email": c.email, "address": c.address,
            "order_no": c.order_no, "product_name": c.product_name, "inquiry_type": c.inquiry_type,
            "content": c.content, "resolution": c.resolution, "status": c.status, "agent": c.agent,
            "satisfaction": c.satisfaction,
        }
        if not show_pii:
            for column in PII_COLUMNS:
                item[column] = _mask(item[column])
            # 본문 속 전화·카드·주민·계좌·API 키·이메일 형태는 AI에 보낼 때와 같은 규칙으로 가린다. 상담원 이름은 그대로
            for column in TEXT_COLUMNS:
                item[column] = guardrails.mask_pii(item[column])[0] if item[column] else item[column]
        items.append(item)
    return items, total

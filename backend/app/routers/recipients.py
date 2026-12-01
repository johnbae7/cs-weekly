"""수신자 허용 목록: API-11 GET·PUT /recipients (검토자). 화면은 없다(Swagger로 사용).

작성자·수신자가 호출하면 403과 보안 이벤트(A4-2).
"""

from fastapi import APIRouter

from app.core.permissions import DbDep, UserDep, check_access
from app.schemas.delivery import RecipientList, RecipientsPut
from app.services import recipients as recipient_service

router = APIRouter(prefix="/recipients", tags=["recipients"])


@router.get("", response_model=RecipientList, summary="API-11 수신자 조회")
def list_recipients(user: UserDep, db: DbDep):
    check_access(db, user, "recipients_read", roles=["reviewer"])
    return RecipientList(items=recipient_service.list_recipients(db))


@router.put("", response_model=RecipientList, summary="API-11 수신자 변경")
def replace_recipients(body: RecipientsPut, user: UserDep, db: DbDep):
    """목록 전체를 바꾼다. 빠진 주소는 지우지 않고 발송에서 뺀다(active=false)."""
    check_access(db, user, "recipients_update", roles=["reviewer"])
    items = recipient_service.replace_recipients(db, user, [item.model_dump() for item in body.items])
    return RecipientList(items=items)

"""업로드: API-02 파일 업로드, API-14 목록, API-03 원본 행 조회 (S2-1, S2-2)."""

from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.models import Upload
from app.schemas.uploads import ConsultPage, UploadCreated, UploadList, UploadSummary
from app.services import aggregator
from app.services import uploads as upload_service
from app.services.upload_parser import FileTooLarge, UploadInvalid, parse_upload

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post("", status_code=201, response_model=UploadCreated, summary="API-02 파일 업로드")
async def create_upload(user: UserDep, db: DbDep, file: Annotated[UploadFile, File()]):
    """CSV·엑셀을 검증해 저장한다. 오류가 있으면 저장하지 않고 행 번호와 사유를 돌려준다."""
    check_access(db, user, "upload_create", roles=["uploader"])
    limit = get_settings().upload_max_bytes
    data = await file.read(limit + 1)  # 제한보다 1바이트만 더 읽어 초과 여부를 본다
    try:
        parsed = parse_upload(file.filename or "", data)
    except FileTooLarge:
        raise AppError(
            413, "FILE_TOO_LARGE", f"파일이 너무 큽니다. {limit // (1024 * 1024)}MB 이하만 올릴 수 있습니다."
        ) from None
    except UploadInvalid as exc:
        raise AppError(
            400, "UPLOAD_INVALID", "파일에 오류가 있어 저장하지 않았습니다.",
            extra={"errors": exc.errors, "truncated": exc.truncated},
        ) from None
    upload = upload_service.save_upload(db, user, parsed)
    # 확인 요약: 유형·채널별 건수만(개인정보·문의 원문 없음). 원본 행 화면은 두지 않는다(2026-12-02 결정)
    summary = UploadSummary(by_type=aggregator.by_type(db, upload.id), by_channel=aggregator.by_channel(db, upload.id))
    return UploadCreated.model_validate(upload).model_copy(update={"summary": summary})


@router.get("", response_model=UploadList, summary="API-14 업로드 목록")
def list_uploads(user: UserDep, db: DbDep):
    """작성자는 본인 것만, 검토자는 전체. 비교 기준을 고를 때 쓴다."""
    check_access(db, user, "upload_list", roles=["uploader", "reviewer"])
    return UploadList(items=upload_service.list_uploads(db, user))


@router.get("/{upload_id}/consults", response_model=ConsultPage, summary="API-03 업로드 원본 행 조회")
def list_consults(
    upload_id: int,
    user: UserDep,
    db: DbDep,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """개인정보가 든 원본 행. 작성자 본인 업로드와 검토자만 볼 수 있다(A1-1)."""
    target = f"upload:{upload_id}"
    check_access(db, user, "consult_read", target=target, roles=["uploader", "reviewer"])
    upload = db.get(Upload, upload_id)
    if upload is None:
        # 작성자에게는 없는 업로드와 남의 업로드를 구분해 주지 않는다(T-01, T-32)
        check_access(db, user, "consult_read", target=target, owned=user.role == "reviewer")
        raise AppError(404, "NOT_FOUND", "업로드를 찾을 수 없습니다.")
    check_access(
        db, user, "consult_read", target=target, owned=user.role == "reviewer" or upload.uploader_id == user.id
    )
    items, total = upload_service.list_consults(db, upload, page, size)
    return ConsultPage(items=items, total=total)

"""사용자 관리(검토자): API-18 목록, API-19 열람 승인, API-20 거절, API-21 상태 변경 (S1-2, S1-4)."""

from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.models import User
from app.schemas.auth import (
    AdminUser,
    AdminUserList,
    ApproveRequest,
    ApproveResponse,
    RoleChangeRequest,
    StatusChangeRequest,
    UserStatusResponse,
)
from app.services import accounts

router = APIRouter(prefix="/admin/users", tags=["admin"])

UserStatus = Literal["PENDING", "ACTIVE", "REJECTED", "DISABLED", "SUSPENDED", "DELETED"]


def _target(db, user_id: int) -> User:
    target = db.get(User, user_id)
    if target is None:
        raise AppError(404, "NOT_FOUND", "사용자를 찾을 수 없습니다.")
    return target


@router.get("", response_model=AdminUserList, summary="API-18 사용자 목록")
def list_users(user: UserDep, db: DbDep, status: UserStatus | None = None):
    check_access(db, user, "user_list", roles=["reviewer"])
    users = accounts.list_users(db, status)
    # 승인자 이름(열람을 승인한 사람). 삭제된 승인자는 이름이 비워져 있어 None으로 간다
    ids = {u.approved_by for u in users if u.approved_by}
    names = dict(db.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}
    return AdminUserList(
        items=[
            AdminUser.model_validate(u).model_copy(update={"approved_by_name": names.get(u.approved_by)})
            for u in users
        ]
    )


@router.post("/{user_id}/approve", response_model=ApproveResponse, summary="API-19 열람 승인")
def approve(user_id: int, body: ApproveRequest, user: UserDep, db: DbDep):
    check_access(db, user, "user_approve", target=f"user:{user_id}", roles=["reviewer"])
    target = _target(db, user_id)
    check_access(db, user, "user_approve", target=f"user:{user_id}", state_ok=target.status == "PENDING")
    target = accounts.approve(db, user, target, role=body.role, recipient_group=body.recipient_group)
    return ApproveResponse(
        id=target.id, role=target.role, recipient_group=target.recipient_group, status=target.status
    )


@router.post("/{user_id}/reject", response_model=UserStatusResponse, summary="API-20 가입 거절")
def reject(user_id: int, user: UserDep, db: DbDep):
    check_access(db, user, "user_reject", target=f"user:{user_id}", roles=["reviewer"])
    target = _target(db, user_id)
    check_access(db, user, "user_reject", target=f"user:{user_id}", state_ok=target.status == "PENDING")
    target = accounts.reject(db, user, target)
    return UserStatusResponse(id=target.id, status=target.status)


@router.delete("/{user_id}", status_code=204, summary="삭제된 계정을 목록에서 지우기")
def purge(user_id: int, user: UserDep, db: DbDep):
    """삭제(DELETED)된 계정을 사용자 목록에서 지운다. 행은 남는다(기록이 가리킨다). 시트의 API 28개 밖."""
    check_access(db, user, "user_purge", target=f"user:{user_id}", roles=["reviewer"])
    accounts.purge(db, user, _target(db, user_id))


@router.patch("/{user_id}/role", response_model=ApproveResponse, summary="역할·수신 그룹 변경")
def change_role(user_id: int, body: RoleChangeRequest, user: UserDep, db: DbDep):
    """열람 승인된 계정의 역할(작성자·검토자·수신자)과 수신 그룹을 바꾼다. 본인 계정은 소속만 바꿀 수 있다(409 SELF_ACCOUNT). 시트의 API 28개 밖(docs/prd.md 부록 C)."""
    check_access(db, user, "user_role", target=f"user:{user_id}", roles=["reviewer"])
    target = _target(db, user_id)
    check_access(db, user, "user_role", target=f"user:{user_id}", state_ok=target.status == "ACTIVE")
    target = accounts.change_role(
        db, user, target, role=body.role, recipient_group=body.recipient_group, department=body.department
    )
    return ApproveResponse(
        id=target.id, role=target.role, recipient_group=target.recipient_group, status=target.status
    )


@router.patch("/{user_id}/status", response_model=UserStatusResponse, summary="API-21 사용자 상태 변경")
def change_status(user_id: int, body: StatusChangeRequest, user: UserDep, db: DbDep):
    """열람 비활성화·활성화, 중지·복구, 삭제. 마지막 남은 활성 검토자(409 LAST_REVIEWER)와 본인 계정(409 SELF_ACCOUNT)은 바꿀 수 없다."""
    check_access(db, user, "user_status", target=f"user:{user_id}", roles=["reviewer"])
    target = _target(db, user_id)
    target = accounts.change_status(db, user, target, body.status)
    return UserStatusResponse(id=target.id, status=target.status)

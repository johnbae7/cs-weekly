"""이슈: API-25 목록, API-26 조치 입력·상태 변경 (S6-1, S6-2, S6-3)."""

from typing import Literal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.models import Issue, User
from app.schemas.issues import IssueList, IssueOut, IssuePatch
from app.services import issues as issue_service

router = APIRouter(prefix="/issues", tags=["issues"])
ROLES = ["reviewer", "recipient"]


@router.get("", response_model=IssueList, summary="API-25 이슈 목록")
def list_issues(
    user: UserDep,
    db: DbDep,
    department: Literal["cs", "ops", "exec"] | None = None,
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED"] | None = None,
    recurrence_only: bool = False,
):
    """검토자는 전체, 수신자는 자기 그룹 이슈만. 경영진(exec)은 모든 부서를 읽기 전용으로 본다(2026-12-07). 작성자는 403."""
    check_access(db, user, "issue_list", roles=ROLES)
    settings = get_settings()
    overrides = {
        name.strip(): dept.strip()
        for name, _, dept in (pair.partition(":") for pair in settings.issue_department_overrides.split(","))
        if name.strip() and dept.strip()
    }
    accounts = None
    if user.role == "reviewer":
        # 담당 부서가 직접 입력하려면 그 그룹의 수신자 계정이 열람 승인(ACTIVE)되어 있어야 한다
        counts = dict(db.execute(
            select(User.recipient_group, func.count())
            .where(User.role == "recipient", User.status == "ACTIVE")
            .group_by(User.recipient_group)
        ).all())
        accounts = {group: counts.get(group, 0) for group in ("cs", "ops", "exec")}
    return IssueList(
        items=issue_service.list_issues(db, user, department=department, status=status, recurrence_only=recurrence_only),
        department_default=settings.issue_department_default,
        department_overrides=overrides,
        department_accounts=accounts,
    )


@router.patch("/{issue_id}", response_model=IssueOut, summary="API-26 이슈 조치 입력·상태 변경")
def update_issue(issue_id: int, body: IssuePatch, user: UserDep, db: DbDep):
    """조치 내용을 넣어 ‘조치 중’, 조치 결과를 넣어 ‘해결’. 팀장은 해결을 되돌리고 메모를 남길 수 있다.

    다른 부서 이슈를 바꾸려 하면 403과 보안 이벤트(A4-6). 경영진이 목록에서 다른 부서 이슈를 볼 수 있어도
    바꿀 수 있는 것은 경영진 담당 이슈뿐이다(issue_service.can_edit).
    """
    target = f"issue:{issue_id}"
    check_access(db, user, "issue_update", target=target, roles=ROLES)
    issue = db.get(Issue, issue_id)
    # 수신자에게는 없는 이슈와 다른 부서 이슈를 구분해 주지 않는다
    owned = issue is not None and issue_service.can_edit(user, issue.department)
    if issue is None and user.role == "reviewer":
        raise AppError(404, "NOT_FOUND", "이슈를 찾을 수 없습니다.")
    check_access(db, user, "issue_update", target=target, owned=owned)
    return issue_service.update_issue(db, user, issue, body.model_dump(exclude_unset=True))

"""이슈·추이 API 형식 (API-25, 26, 27)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class IssueHistoryOut(BaseModel):
    action: str  # START, NOTE_EDIT, REWORK, RESOLVE, RESULT_EDIT, REOPEN, MEMO (app/models/enums.py)
    note: str | None
    actor_name: str | None
    actor_role: str | None  # reviewer면 팀장, recipient면 담당 부서
    created_at: datetime


class IssueOut(BaseModel):
    id: int
    report_id: int
    rule: str
    title: str
    product_or_type: str
    department: str
    status: str
    action_note: str | None
    action_result: str | None
    recurrence_of: int | None
    note: str | None
    updated_by: int | None
    updated_at: datetime
    resolved_at: datetime | None
    # 화면 표시용 추가 필드
    updated_by_name: str | None = None
    updated_by_role: str | None = None  # reviewer면 팀장이 담당 부서 대신 입력·변경한 것
    previous_title: str | None = None
    previous_action_result: str | None = None
    result_reverted: bool = False  # 팀장이 되돌려 '조치 중'인데 결과 칸이 되돌리기 전 결과 그대로(표시용)
    history: list[IssueHistoryOut] = Field(default_factory=list)  # 조치 이력(시간순, 0007 이후 변경만)
    # 보는 사람 기준(2026-12-07): 조치 입력칸을 보여 줄지, 판정된 보고서를 열 수 있는지. 권한 검사는 API-26·API-06이 따로 한다
    editable: bool = True
    report_viewable: bool = True


class IssueList(BaseModel):
    items: list[IssueOut]
    # 화면 안내용: 이슈가 어느 부서에 배정되는지(설정값)
    department_default: str = "ops"
    department_overrides: dict[str, str] = Field(default_factory=dict)
    # 검토자에게만: 그룹별로 직접 입력할 수 있는 담당자(열람 승인된 수신자) 수. 0이면 팀장이 대신 입력해야 한다
    department_accounts: dict[str, int] | None = None


class IssuePatch(BaseModel):
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED"] | None = None
    action_note: str | None = Field(default=None, max_length=1000)
    action_result: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=1000)  # 검토자만


class Rank(BaseModel):
    rank: int
    name: str
    count: int


class TrendWeek(BaseModel):
    week_key: str
    period_start: date
    period_end: date
    type_ranks: list[Rank]
    product_ranks: list[Rank]


class Trends(BaseModel):
    weeks: list[TrendWeek]

"""보고서 API 요청·응답 형식 (API-04, 05, 06)."""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import EXTRA_REQUEST_MAX


class ReportCreate(BaseModel):
    upload_id: int | None = None  # 새로 만들 때는 필수. 다시 생성(retry_of)일 때는 보내지 않는다
    compare_upload_id: int | None = None
    extra_request: str | None = None
    request_review: bool = False
    # 반려된 내 보고서를 다시 작성할 때 그 보고서 번호. 다시 작성한 보고서는 늘 팀장 검토를 거친다(R4)
    resubmit_of: int | None = None
    # 생성 실패한 내 보고서를 같은 입력으로 다시 만들 때 그 보고서 번호. 입력은 서버가 실패 보고서에서 가져온다
    retry_of: int | None = None

    @model_validator(mode="after")
    def _one_way(self):
        if self.retry_of is not None:
            if self.model_fields_set - {"retry_of"}:
                raise ValueError("다시 생성은 retry_of만 보냅니다. 입력은 실패한 보고서의 것을 그대로 씁니다.")
        elif self.upload_id is None:
            raise ValueError("upload_id가 필요합니다.")
        return self

    @field_validator("extra_request")
    @classmethod
    def _extra(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) > EXTRA_REQUEST_MAX:
            raise ValueError(f"추가 요청은 {EXTRA_REQUEST_MAX}자까지 쓸 수 있습니다.")
        return value or None


class ReportAccepted(BaseModel):
    id: int
    status: str


class ReportRef(BaseModel):
    """게시판에서 연결된 보고서를 #번호 대신 '같은 주 2차' 또는 '기간 + 차수'로 보여 주기 위한 정보."""

    id: int
    version: int  # 같은 주 안에서 몇 번째로 만든 보고서인지(보는 사람이 볼 수 있는 것만 센다)
    week_versions: int
    week_key: str
    period_start: date
    period_end: date


class ReportListItem(BaseModel):
    id: int
    week_key: str  # 보고서 주(YYYY-Www)
    upload_id: int | None = None  # 대상 업로드. 작성자 본인·검토자에게만(새 보고서 화면의 '보고서가 있는 주' 표시)
    period_start: date
    period_end: date
    status: str
    track: str | None
    review_required: bool
    risk_score: float | None  # 코드 수식 위험도, 소수 첫째 자리
    published_at: datetime | None
    is_read: bool
    rejected_reason: str | None
    review_rules: list[str] = Field(default_factory=list)  # 판정 사유 규칙 이름(R1~R4, RISK, CHECK, POLICY). 화면 표시용
    resubmit_of: int | None = None  # 반려 뒤 다시 작성한 보고서면 원래 보고서 번호
    resubmitted_as: int | None = None  # 반려된 보고서를 다시 작성했으면 새 보고서 번호
    retried_as: int | None = None  # 생성 실패 보고서를 다시 생성했으면 새 보고서 번호(작성자 본인·검토자만)
    created_at: datetime | None = None  # 만든 시각(게시판의 'N차 · 12/2 14:08 만듦')
    mock_text: bool = False  # AI 대신 가짜 업체(mock)의 시험용 문장이 들어간 보고서(화면에 작게 표시)
    version: int = 1  # 같은 주 안에서 몇 번째 보고서인지(차수, 2026-12-02)
    week_versions: int = 1  # 같은 주의 보고서 수(보는 사람 범위)
    resubmit_of_ref: ReportRef | None = None
    resubmitted_as_ref: ReportRef | None = None
    retried_as_ref: ReportRef | None = None


class ReportList(BaseModel):
    items: list[ReportListItem]
    risk_max: int  # 위험도 만점
    risk_threshold: int  # 이 점수 이상이면 1트랙(설정값)
    # 판정 사유 안내에 쓰는 기준값(설정값). 화면에 숫자를 고정해 두지 않기 위해 내려 준다
    r2_min_count: int
    r3_increase_rate: float
    r3_min_count: int


class NewerReport(BaseModel):
    """지금 보는 보고서보다 기간이 더 늦은, 게시된 보고서(보는 사람이 볼 수 있는 것만). 화면의 '더 최신 보고서' 안내용."""

    id: int
    week_key: str
    period_start: date
    period_end: date


class ReportDetail(BaseModel):
    id: int
    status: str
    track: str | None
    review_required: bool
    week_key: str  # 제목의 주차(YYYY-Www)
    period_start: date
    period_end: date
    compare_week_key: str | None = None  # 비교 기준 주차(제목 옆 배지)
    compare_period_start: date | None
    compare_period_end: date | None
    r3_types: list[str] = Field(default_factory=list)  # 비교표에서 강조할 유형(R3와 같은 조건일 때만)
    metrics_json: dict[str, Any] | None
    sections_json: dict[str, Any] | None
    report_html: str | None
    review_reasons: list[Any] = Field(default_factory=list)
    risk_score: float | None  # 코드 수식 위험도, 소수 첫째 자리
    risk_reasons: list[Any] = Field(default_factory=list)
    rejected_reason: str | None
    published_at: datetime | None
    # 게시가 끊긴 것으로 보는 분(REDELIVER_STALE_MINUTES). 화면의 재전달 버튼 조건에 쓴다(T7-4-6)
    redeliver_stale_minutes: int = 10
    # 승인 시각(자동 게시는 생성이 끝난 시각). 게시가 시작되지 않은 채 끊긴 보고서의 재전달 버튼 조건에 쓴다(T7-4-6 보완)
    approved_at: datetime | None = None
    risk_max: int
    risk_threshold: int
    # 다시 작성할 때 이전 입력을 채우기 위한 값. 요청한 작성자와 검토자에게만 준다(수신자에게는 None)
    upload_id: int | None = None
    compare_upload_id: int | None = None
    extra_request: str | None = None
    resubmit_of: int | None = None
    retried_as: int | None = None  # 생성 실패 보고서를 다시 생성했으면 새 보고서 번호
    mock_text: bool = False  # 시험용 문장(mock) 보고서
    version: int = 1  # 같은 주 안에서 몇 번째 보고서인지(요청한 작성자·검토자에게만 계산)
    week_versions: int = 1
    resubmit_of_ref: ReportRef | None = None
    retried_as_ref: ReportRef | None = None
    # 더 최신 보고서 안내(2026-12-07). 없으면 None. 판정은 services/reports.newer_report
    newer_report: NewerReport | None = None


class ComplaintEdit(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=500)


class SectionsEdit(BaseModel):
    """고칠 문장 절만 보낸다. 숫자 절이나 다른 필드는 받지 않는다(무시)."""

    summary: str | None = Field(default=None, max_length=1500)
    complaints: list[ComplaintEdit] | None = None
    next_actions: list[str] | None = Field(default=None, max_length=5)
    comparison_text: str | None = Field(default=None, max_length=500)

    @field_validator("next_actions")
    @classmethod
    def _actions(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and any(len(v) > 500 for v in value):
            raise ValueError("확인 사항은 한 줄에 500자까지 쓸 수 있습니다.")
        return value


class ReportEditBody(BaseModel):
    sections: SectionsEdit


class ApproveBody(BaseModel):
    reasons_confirmed: bool = False


class RejectBody(BaseModel):
    reason: str = ""


class ReportStatusResponse(BaseModel):
    id: int
    status: str
    rejected_reason: str | None = None

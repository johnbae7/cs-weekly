"""업로드 API 응답 형식 (API-02, 14, 03)."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class CountItem(BaseModel):
    name: str
    count: int


class UploadSummary(BaseModel):
    """업로드 직후 확인용 요약. 개인정보와 문의 원문은 넣지 않는다(건수만)."""

    error_rows: int = 0  # 오류가 한 행이라도 있으면 저장하지 않으므로 저장된 파일은 늘 0
    by_type: list[CountItem]
    by_channel: list[CountItem]


class UploadCreated(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_name: str
    file_type: str
    encoding: str | None
    row_count: int
    period_start: date
    period_end: date
    week_key: str
    overlap_warning: bool
    summary: UploadSummary | None = None


class UploadItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_name: str
    file_type: str
    week_key: str
    period_start: date
    period_end: date
    row_count: int
    overlap_warning: bool
    created_at: datetime


class UploadList(BaseModel):
    items: list[UploadItem]


class ConsultRow(BaseModel):
    consult_id: str
    received_at: datetime
    channel: str
    customer_name: str | None
    phone: str | None
    email: str | None
    address: str | None
    order_no: str | None
    product_name: str | None
    inquiry_type: str
    content: str
    resolution: str | None
    status: str
    agent: str
    satisfaction: int | None


class ConsultPage(BaseModel):
    items: list[ConsultRow]
    total: int

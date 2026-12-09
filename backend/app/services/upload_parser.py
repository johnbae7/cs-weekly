"""업로드 파일 읽기·검증 (docs/prd.md 5.1, 8.2 / T2-1-1, T2-1-2, U-1, U-2, E-1). DB를 쓰지 않는다.

검증 순서: 확장자 → 크기 → 실제 형식 → (CSV) 인코딩 → 열 15개 → 행 수 → 행별 값
- 접수일시가 현재보다 미래인 행은 오류다(아직 일어나지 않은 상담으로 보고서를 만들 수 없다).
- 오류가 하나라도 있으면 UploadInvalid를 내고 아무것도 저장하지 않는다.
- 파일은 메모리에서만 처리한다(디스크에 쓰지 않음).
- 셀 값은 모두 글자 그대로 저장한다. '=', '+', '-', '@'로 시작하는 값도 계산하지 않고 문자열로 둔다.
- 접수일시에 시간대가 없으면 한국 시간으로 보고 UTC로 바꿔 저장한다. 기간·주차는 한국 날짜 기준.
제한값(크기·행 수)은 core/config.py에서 읽는다.
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from app.core.config import get_settings
from app.models.enums import CHANNELS, CONSULT_STATUSES, INQUIRY_TYPES

KST = ZoneInfo("Asia/Seoul")

# 파일 열 이름 → (DB 열 이름, 빈 값 허용)  (docs/prd.md 5.1)
COLUMNS: dict[str, tuple[str, bool]] = {
    "상담ID": ("consult_id", False),
    "접수일시": ("received_at", False),
    "채널": ("channel", False),
    "고객명": ("customer_name", False),
    "전화번호": ("phone", False),
    "이메일": ("email", False),
    "주소": ("address", True),
    "주문번호": ("order_no", True),
    "상품명": ("product_name", True),
    "문의유형": ("inquiry_type", False),
    "문의내용": ("content", False),
    "처리내용": ("resolution", True),
    "처리상태": ("status", False),
    "상담원": ("agent", False),
    "만족도": ("satisfaction", True),
}
_ENUMS = {"채널": CHANNELS, "문의유형": INQUIRY_TYPES, "처리상태": CONSULT_STATUSES}
_DATE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M")

MAX_ERRORS = 50  # 응답에 싣는 오류 수 상한
MAX_CELL_CHARS = 5000  # 한 셀 글자 수 상한
MAX_PRODUCT_NAME_CHARS = 200  # 상품명 글자 수 상한(F-W3-09-02, 2026-12-08 T7-4-6에서 100 → 200)
# 상품명의 줄바꿈·탭(연달아 있으면 한 덩어리)은 공백 하나로 바꿔 저장한다(T7-4-6). '<'·'>'는 그대로 저장한다
# ('<특가> 무선 이어폰' 같은 실제 상품명). 보고서·메일 HTML은 Jinja2 자동 이스케이프, 화면은 React, AI 입력은
# prompting.data_json이 이스케이프한다
_PRODUCT_NAME_BREAKS = re.compile(r"[\r\n\t\v\f]+")
MAX_XLSX_UNZIPPED = 50 * 1024 * 1024  # 엑셀 압축을 풀었을 때 크기 상한(압축 폭탄 방지)
_ZIP_MAGIC = b"PK\x03\x04"


class FileTooLarge(Exception):
    pass


class UploadInvalid(Exception):
    def __init__(self, errors: list[dict], truncated: bool = False):
        self.errors = errors
        self.truncated = truncated


@dataclass
class ParsedUpload:
    file_name: str
    file_type: str
    encoding: str | None
    file_size: int
    period_start: date
    period_end: date
    week_key: str
    rows: list[dict] = field(default_factory=list)


def _now() -> datetime:
    """현재 시각(UTC). 시험에서 바꿔 끼울 수 있게 함수로 둔다."""
    return datetime.now(UTC)


def week_key_of(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def _fail(reason: str, row: int | None = None) -> UploadInvalid:
    return UploadInvalid([{"row": row, "reason": reason}])


def _decode_csv(data: bytes) -> tuple[str, str]:
    """UTF-8 BOM → UTF-8 → CP949 순서로 판별한다."""
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            return data.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            raise _fail("파일 인코딩을 읽을 수 없습니다. UTF-8 또는 CP949로 저장하십시오.") from None
    for encoding in ("utf-8", "cp949"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise _fail("파일 인코딩을 읽을 수 없습니다. UTF-8 또는 CP949로 저장하십시오.")


def _read_csv(data: bytes) -> tuple[list[list], str]:
    if data.startswith(_ZIP_MAGIC) or b"\x00" in data[:4096]:
        raise _fail("CSV 파일이 아닙니다. 확장자와 실제 형식이 다릅니다.")
    text, encoding = _decode_csv(data)
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error:
        raise _fail("CSV 형식이 올바르지 않습니다.") from None
    return rows, encoding


def _read_xlsx(data: bytes, max_rows: int) -> list[list]:
    if not data.startswith(_ZIP_MAGIC):
        raise _fail("엑셀(.xlsx) 파일이 아닙니다. 확장자와 실제 형식이 다릅니다.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or not any(n.startswith("xl/") for n in names):
                raise _fail("엑셀(.xlsx) 파일이 아닙니다. 확장자와 실제 형식이 다릅니다.")
            if sum(info.file_size for info in archive.infolist()) > MAX_XLSX_UNZIPPED:
                raise _fail("엑셀 파일의 내용이 너무 큽니다.")
        # data_only=False: 수식을 계산한 값이 아니라 입력된 글자 그대로 읽는다. 첫 시트만 읽는다
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
        try:
            sheet = workbook.worksheets[0]
            rows = []
            for values in sheet.iter_rows(values_only=True):
                rows.append(list(values))
                if len(rows) > max_rows + 1000:  # 행 수 초과는 아래에서 알린다. 여기서는 읽기를 멈춘다
                    break
        finally:
            workbook.close()
    except UploadInvalid:
        raise
    except Exception:  # noqa: BLE001  손상된 파일은 openpyxl이 여러 종류의 예외를 낸다. 내용은 응답에 싣지 않는다
        raise _fail("엑셀 파일을 읽을 수 없습니다.") from None
    return rows


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    else:
        parsed = None
        text = _text(value)
        for fmt in _DATE_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(UTC)


def _parse_satisfaction(value) -> tuple[int | None, bool]:
    text = _text(value)
    if text == "":
        return None, True
    if text in {"1", "2", "3", "4", "5"}:
        return int(text), True
    return None, False


def parse_upload(file_name: str, data: bytes) -> ParsedUpload:
    settings = get_settings()
    name = (file_name or "").strip()
    lowered = name.lower()
    if lowered.endswith(".csv"):
        file_type = "csv"
    elif lowered.endswith(".xlsx"):
        file_type = "xlsx"
    else:
        raise _fail("CSV(.csv) 또는 엑셀(.xlsx) 파일만 올릴 수 있습니다.")
    if len(data) > settings.upload_max_bytes:
        raise FileTooLarge
    if not data:
        raise _fail("빈 파일입니다.")

    encoding = None
    if file_type == "csv":
        table, encoding = _read_csv(data)
    else:
        table = _read_xlsx(data, settings.upload_max_rows)

    # 완전히 빈 줄은 건너뛰되, 오류 안내용으로 원래 줄 번호를 기억한다
    numbered = [(i, row) for i, row in enumerate(table, start=1) if any(_text(c) for c in row)]
    if not numbered:
        raise _fail("빈 파일입니다.")
    header = [_text(c) for c in numbered[0][1]]
    while header and header[-1] == "":
        header.pop()
    missing = [c for c in COLUMNS if c not in header]
    unknown = [c for c in header if c not in COLUMNS]
    duplicated = sorted({c for c in header if header.count(c) > 1})
    header_errors = []
    if missing:
        header_errors.append({"row": 1, "reason": "없는 열: " + ", ".join(missing)})
    if unknown:
        header_errors.append({"row": 1, "reason": "알 수 없는 열: " + ", ".join(c or "(이름 없음)" for c in unknown)[:200]})
    if duplicated:
        header_errors.append({"row": 1, "reason": "중복된 열: " + ", ".join(duplicated)})
    if header_errors:
        raise UploadInvalid(header_errors)

    body = numbered[1:]
    if not body:
        raise _fail("상담 행이 없습니다.")
    if len(body) > settings.upload_max_rows:
        raise _fail(f"행 수가 {settings.upload_max_rows:,}행을 넘습니다.")

    now = _now()  # 아직 오지 않은 날짜의 상담은 받지 않는다
    index = {column: header.index(column) for column in COLUMNS}
    errors: list[dict] = []
    rows: list[dict] = []
    seen_ids: set[str] = set()

    def add_error(row_no: int, reason: str) -> None:
        errors.append({"row": row_no, "reason": reason})

    for row_no, raw in body:
        cells = {column: (raw[i] if i < len(raw) else None) for column, i in index.items()}
        before = len(errors)
        record: dict = {}
        for column, (db_column, nullable) in COLUMNS.items():
            if column in ("접수일시", "만족도"):
                continue
            text = _text(cells[column])
            if column == "상품명":
                text = _PRODUCT_NAME_BREAKS.sub(" ", text).strip()
            if text == "":
                if not nullable:
                    add_error(row_no, f"{column}: 빈 값")
                record[db_column] = None
                continue
            if len(text) > MAX_CELL_CHARS:
                add_error(row_no, f"{column}: {MAX_CELL_CHARS:,}자를 넘습니다")
            if column == "상품명" and len(text) > MAX_PRODUCT_NAME_CHARS:
                add_error(row_no, f"상품명: {MAX_PRODUCT_NAME_CHARS}자를 넘습니다")
            if column in _ENUMS and text not in _ENUMS[column]:
                add_error(row_no, f"{column}: 허용되지 않는 값 (허용: {', '.join(_ENUMS[column])})")
            record[db_column] = text

        if _text(cells["접수일시"]) == "":
            add_error(row_no, "접수일시: 빈 값")
        else:
            received = _parse_datetime(cells["접수일시"])
            if received is None:
                add_error(row_no, "접수일시: 날짜 형식이 아닙니다 (예: 2026-11-23 09:30:00)")
            elif received > now:
                add_error(row_no, "접수일시: 아직 오지 않은 날짜입니다")
            record["received_at"] = received

        record["satisfaction"], ok = _parse_satisfaction(cells["만족도"])
        if not ok:
            add_error(row_no, "만족도: 1~5 또는 빈 값이어야 합니다")

        consult_id = record.get("consult_id")
        if consult_id:
            if consult_id in seen_ids:
                add_error(row_no, "상담ID: 파일 안에서 중복됩니다")
            seen_ids.add(consult_id)

        if len(errors) == before:
            rows.append(record)
        if len(errors) >= MAX_ERRORS:
            raise UploadInvalid(errors[:MAX_ERRORS], truncated=True)

    if errors:
        raise UploadInvalid(errors)

    days = [r["received_at"].astimezone(KST).date() for r in rows]
    for record, day in zip(rows, days, strict=True):
        record["week_key"] = week_key_of(day)
    start, end = min(days), max(days)
    return ParsedUpload(
        file_name=name[:200],
        file_type=file_type,
        encoding=encoding,
        file_size=len(data),
        period_start=start,
        period_end=end,
        week_key=week_key_of(start),
        rows=rows,
    )

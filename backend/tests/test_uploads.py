"""3단계: 업로드 (docs/prd.md 8.2, 12.1 업로드). 표본 파일은 data/samples의 가상 데이터."""

import io
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import text

from app.core.config import get_settings
from app.services.upload_parser import COLUMNS
from tests.helpers import auth, events, make_user

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
HEADER = list(COLUMNS)
ROW = {
    "상담ID": "C-0001", "접수일시": "2026-11-23 09:30:00", "채널": "채팅", "고객명": "가상고객",
    "전화번호": "010-0000-0000", "이메일": "c1@example.com", "주소": "", "주문번호": "", "상품명": "텀블러 500ml",
    "문의유형": "배송", "문의내용": "언제 도착하나요?", "처리내용": "", "처리상태": "완료", "상담원": "상담원01", "만족도": "5",
}


def csv_bytes(rows, header=HEADER, encoding="utf-8"):
    def esc(value):
        value = "" if value is None else str(value)
        return '"' + value.replace('"', '""') + '"' if any(ch in value for ch in ',"\n') else value

    lines = [",".join(header)] + [",".join(esc(r.get(h, "")) for h in header) for r in rows]
    return ("\n".join(lines) + "\n").encode(encoding)


def xlsx_bytes(rows, header=HEADER, extra_sheet=False):
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append([r.get(h) for h in header])
    if extra_sheet:
        other = wb.create_sheet("두번째")
        other.append(["이 시트는 읽지 않는다"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(client, user, name, data):
    return client.post("/api/uploads", files={"file": (name, data, "application/octet-stream")}, headers=auth(user))


def counts(db):
    return tuple(db.execute(text("SELECT (SELECT count(*) FROM uploads), (SELECT count(*) FROM consults)")).one())


@pytest.fixture
def uploader(db):
    return make_user(db, "up1@example.com", "uploader")


# ---------------------------------------------------------------- 정상 저장


@pytest.mark.parametrize(
    "name,file_type,encoding",
    [("W47.csv", "csv", "utf-8"), ("W47_cp949.csv", "csv", "cp949"), ("W48.xlsx", "xlsx", None)],
)
def test_sample_files_are_saved(client, db, uploader, name, file_type, encoding):
    res = upload(client, uploader, name, (SAMPLES / name).read_bytes())
    assert res.status_code == 201, res.text
    body = res.json()
    week = "2026-W47" if "W47" in name else "2026-W48"
    rows = 778 if "W47" in name else 806  # 주마다 건수가 다르다
    start, end = ("2026-11-16", "2026-11-22") if "W47" in name else ("2026-11-23", "2026-11-29")
    summary = body.pop("summary")
    assert set(summary) == {"error_rows", "by_type", "by_channel"} and summary["error_rows"] == 0
    assert sum(i["count"] for i in summary["by_type"]) == rows == sum(i["count"] for i in summary["by_channel"])
    assert body == {
        "id": 1, "file_name": name, "file_type": file_type, "encoding": encoding, "row_count": rows,
        "period_start": start, "period_end": end, "week_key": week, "overlap_warning": False,
    }
    assert counts(db) == (1, rows)
    assert db.execute(text("SELECT count(DISTINCT week_key) FROM consults")).scalar_one() == 1


def test_utf8_bom_is_detected_and_times_are_stored_in_utc(client, db, uploader):
    data = b"\xef\xbb\xbf" + csv_bytes([ROW])
    res = upload(client, uploader, "bom.csv", data)
    assert res.status_code == 201 and res.json()["encoding"] == "utf-8-sig"
    row = db.execute(text("SELECT consult_id, received_at AT TIME ZONE 'UTC', address, satisfaction FROM consults")).one()
    assert row[0] == "C-0001"
    assert str(row[1]) == "2026-11-23 00:30:00"  # 한국 시간 09:30 → UTC 00:30
    assert row[2] is None and row[3] == 5


def test_period_and_week_follow_korean_dates(client, uploader):
    rows = [
        {**ROW, "상담ID": "A", "접수일시": "2026-11-23 00:10:00"},  # UTC로는 전날이지만 한국 날짜는 23일
        {**ROW, "상담ID": "B", "접수일시": "2026-11-29 23:50:00"},
    ]
    body = upload(client, uploader, "week.csv", csv_bytes(rows)).json()
    assert (body["period_start"], body["period_end"], body["week_key"]) == ("2026-11-23", "2026-11-29", "2026-W48")


def test_formula_cells_are_stored_as_text(client, db, uploader):
    """U-2: '=', '+', '-', '@'로 시작하는 값은 계산하지 않고 글자 그대로 저장한다."""
    rows = [
        {**ROW, "상담ID": "F1", "문의내용": '=HYPERLINK("http://example.com","클릭")'},
        {**ROW, "상담ID": "F2", "문의내용": "+1+2", "처리내용": "-3"},
        {**ROW, "상담ID": "F3", "문의내용": "@SUM(A1:A2)"},
    ]
    assert upload(client, uploader, "f.csv", csv_bytes(rows)).status_code == 201
    assert upload(client, uploader, "f.xlsx", xlsx_bytes([{**ROW, "상담ID": "X1", "문의내용": "=1+1", "만족도": 3}])).status_code == 201
    stored = dict(db.execute(text("SELECT consult_id, content FROM consults")).all())
    assert stored["F1"] == '=HYPERLINK("http://example.com","클릭")'
    assert stored["F2"] == "+1+2" and stored["F3"] == "@SUM(A1:A2)"
    assert stored["X1"] == "=1+1"


def test_xlsx_reads_first_sheet_only_and_native_types(client, db, uploader):
    from datetime import datetime

    row = {**ROW, "접수일시": datetime(2026, 11, 24, 14, 0), "만족도": 4, "주소": None}
    res = upload(client, uploader, "t.xlsx", xlsx_bytes([row], extra_sheet=True))
    assert res.status_code == 201 and res.json()["row_count"] == 1
    assert db.execute(text("SELECT satisfaction FROM consults")).scalar_one() == 4


def test_overlap_warning(client, uploader):
    """E-7: 기간이 겹치면 저장하고 경고한다."""
    assert upload(client, uploader, "a.csv", csv_bytes([ROW])).json()["overlap_warning"] is False
    second = upload(client, uploader, "b.csv", csv_bytes([{**ROW, "상담ID": "C-2"}]))
    assert second.status_code == 201 and second.json()["overlap_warning"] is True
    other = upload(client, uploader, "c.csv", csv_bytes([{**ROW, "접수일시": "2026-11-30 10:00:00"}]))
    assert other.json()["overlap_warning"] is False


# ---------------------------------------------------------------- 거부 (저장하지 않음)


def _invalid(client, db, uploader, name, data, status=400, code="UPLOAD_INVALID"):
    res = upload(client, uploader, name, data)
    assert res.status_code == status, res.text
    assert res.json()["code"] == code
    assert counts(db) == (0, 0)
    return res.json()


def test_missing_and_unknown_columns(client, db, uploader):
    header = [h for h in HEADER if h != "문의내용"] + ["메모"]
    body = _invalid(client, db, uploader, "x.csv", csv_bytes([ROW], header=header))
    reasons = " ".join(e["reason"] for e in body["errors"])
    assert "없는 열: 문의내용" in reasons and "알 수 없는 열: 메모" in reasons


def test_row_errors_report_row_number_and_reason(client, db, uploader):
    rows = [
        ROW,
        {**ROW, "상담ID": "C-2", "채널": "팩스", "만족도": "9"},
        {**ROW, "상담ID": "C-3", "접수일시": "어제", "고객명": ""},
        {**ROW, "상담ID": "C-0001"},
    ]
    body = _invalid(client, db, uploader, "x.csv", csv_bytes(rows))
    found = {(e["row"], e["reason"].split(":")[0]) for e in body["errors"]}
    assert found == {(3, "채널"), (3, "만족도"), (4, "접수일시"), (4, "고객명"), (5, "상담ID")}


def test_error_list_is_capped(client, db, uploader):
    rows = [{**ROW, "상담ID": f"C-{i}", "채널": "팩스"} for i in range(200)]
    body = _invalid(client, db, uploader, "x.csv", csv_bytes(rows))
    assert len(body["errors"]) == 50 and body["truncated"] is True


def test_too_large_is_413(client, db, uploader, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_max_bytes", 300)
    _invalid(client, db, uploader, "x.csv", csv_bytes([ROW] * 5), status=413, code="FILE_TOO_LARGE")


def test_real_5mb_limit(client, db, uploader):
    big = csv_bytes([ROW]) + b" " * (5 * 1024 * 1024)
    _invalid(client, db, uploader, "big.csv", big, status=413, code="FILE_TOO_LARGE")


def test_too_many_rows(client, db, uploader, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_max_rows", 3)
    rows = [{**ROW, "상담ID": f"C-{i}"} for i in range(4)]
    body = _invalid(client, db, uploader, "x.csv", csv_bytes(rows))
    assert "행 수" in body["errors"][0]["reason"]
    _invalid(client, db, uploader, "x.xlsx", xlsx_bytes(rows))


@pytest.mark.parametrize(
    "name,data",
    [
        ("renamed.xlsx", csv_bytes([ROW])),  # CSV를 .xlsx로
        ("renamed.csv", xlsx_bytes([ROW])),  # 엑셀을 .csv로
        ("image.csv", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 64),
        ("zip.xlsx", b"PK\x03\x04" + b"\x00" * 64),  # 깨진 zip
        ("notes.txt", csv_bytes([ROW])),
        ("noext", csv_bytes([ROW])),
        ("empty.csv", b""),
        ("header_only.csv", csv_bytes([])),
        ("bad_encoding.csv", csv_bytes([ROW]).replace("가상고객".encode(), b"\xff\xfe\xfd")),
    ],
)
def test_wrong_files_are_rejected(client, db, uploader, name, data):
    """U-1: 확장자만 바꾼 파일 등."""
    _invalid(client, db, uploader, name, data)


def test_plain_zip_renamed_to_xlsx(client, db, uploader):
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "not excel")
    _invalid(client, db, uploader, "fake.xlsx", buf.getvalue())


def test_file_field_is_required(client, uploader):
    assert client.post("/api/uploads", headers=auth(uploader)).status_code == 400


# ---------------------------------------------------------------- 권한


@pytest.mark.parametrize("role,group", [("reviewer", None), ("recipient", "cs")])
def test_only_uploader_can_upload(client, db, role, group):
    user = make_user(db, "x@example.com", role, group=group)
    assert upload(client, user, "a.csv", csv_bytes([ROW])).status_code == 403
    assert counts(db) == (0, 0)
    assert events(db, "upload_create")[0]["result"] == "blocked"


@pytest.mark.parametrize("status", ["PENDING", "REJECTED", "DISABLED"])
def test_unapproved_account_gets_403_on_uploads(client, db, status):
    user = make_user(db, "x@example.com", "uploader" if status == "DISABLED" else None, status=status)
    assert client.get("/api/uploads", headers=auth(user)).status_code == 403
    assert upload(client, user, "a.csv", csv_bytes([ROW])).status_code == 403
    assert client.get("/api/uploads/1/consults", headers=auth(user)).status_code == 403


def test_upload_list_is_scoped_by_role(client, db, uploader):
    other = make_user(db, "up2@example.com", "uploader")
    reviewer = make_user(db, "r@example.com", "reviewer")
    recipient = make_user(db, "rc@example.com", "recipient", group="ops")
    upload(client, uploader, "mine.csv", csv_bytes([ROW]))
    upload(client, other, "theirs.csv", csv_bytes([{**ROW, "접수일시": "2026-11-16 10:00:00"}]))

    mine = client.get("/api/uploads", headers=auth(uploader)).json()["items"]
    assert [u["file_name"] for u in mine] == ["mine.csv"]
    assert set(mine[0]) == {
        "id", "file_name", "file_type", "week_key", "period_start", "period_end", "row_count",
        "overlap_warning", "created_at",
    }
    everything = client.get("/api/uploads", headers=auth(reviewer)).json()["items"]
    assert [u["file_name"] for u in everything] == ["mine.csv", "theirs.csv"]  # 최근 기간 먼저
    assert client.get("/api/uploads", headers=auth(recipient)).status_code == 403


def test_raw_rows_access(client, db, uploader):
    """A1-1: 수신자의 원본 행 조회는 403과 보안 이벤트. 작성자 A는 작성자 B의 업로드를 볼 수 없다."""
    other = make_user(db, "up2@example.com", "uploader")
    reviewer = make_user(db, "r@example.com", "reviewer")
    recipient = make_user(db, "rc@example.com", "recipient", group="cs")
    rows = [{**ROW, "상담ID": f"C-{i:03d}", "접수일시": f"2026-11-23 09:{i:02d}:00"} for i in range(5)]
    upload(client, uploader, "a.csv", csv_bytes(rows))

    own = client.get("/api/uploads/1/consults?page=2&size=2", headers=auth(uploader))
    assert own.status_code == 200
    assert own.json()["total"] == 5
    assert [r["consult_id"] for r in own.json()["items"]] == ["C-002", "C-003"]
    assert len(own.json()["items"][0]) == 15 and own.json()["items"][0]["phone"] != "010-0000-0000"  # 기본은 가림
    assert client.get("/api/uploads/1/consults", headers=auth(reviewer)).status_code == 200

    assert client.get("/api/uploads/1/consults", headers=auth(recipient)).status_code == 403
    assert client.get("/api/uploads/1/consults", headers=auth(other)).status_code == 403
    assert client.get("/api/uploads/999/consults", headers=auth(recipient)).status_code == 403  # 수신자는 유무도 모른다
    assert client.get("/api/uploads/999/consults", headers=auth(uploader)).status_code == 403  # 작성자도 유무를 모른다
    blocked = [(e["user_id"], e["reason"]) for e in events(db, "consult_read")]
    assert blocked == [(recipient.id, "role"), (other.id, "ownership"), (recipient.id, "role"), (uploader.id, "ownership")]
    assert client.get("/api/uploads/1/consults?size=101", headers=auth(uploader)).status_code == 400


def test_raw_rows_are_masked_by_default(client, uploader):
    """SHOW_PII_IN_RAW_ROWS 기본값은 false(잠정, 보안 담당 협의). 5개 칸과 문의내용·처리내용 속 개인정보 형태를 가린다."""
    import re

    assert type(get_settings()).model_fields["show_pii_in_raw_rows"].default is False
    row = {
        **ROW, "문의내용": "연락처 010-1234-5678, 카드 1234-5678-9012-3456 입니다", "처리내용": "회신 메일 back@example.com",
        "주소": "서울시 어딘가 1", "주문번호": "ORD-123456",
    }
    upload(client, uploader, "a.csv", csv_bytes([row]))
    res = client.get("/api/uploads/1/consults", headers=auth(uploader))
    item = res.json()["items"][0]
    assert item["customer_name"] == "가***" and item["phone"].startswith("0********") and "@" not in item["email"]
    assert item["content"] == "연락처 [전화번호], 카드 [카드번호] 입니다" and item["resolution"] == "회신 메일 [이메일]"
    assert item["agent"] == "상담원01"  # 상담원 이름은 그대로 둔다
    body = res.text
    assert not re.search(r"01[016789]-?\d{3,4}-?\d{4}", body)  # 전화번호 형태
    assert not re.search(r"\d{4}-\d{4}-\d{4}-\d{4}", body)  # 카드번호 형태
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", body)  # 이메일 형태


def test_raw_rows_show_pii_only_when_setting_is_true(client, uploader, monkeypatch):
    monkeypatch.setattr(get_settings(), "show_pii_in_raw_rows", True)
    upload(client, uploader, "a.csv", csv_bytes([{**ROW, "문의내용": "연락처 010-1234-5678"}]))
    item = client.get("/api/uploads/1/consults", headers=auth(uploader)).json()["items"][0]
    assert item["phone"] == "010-0000-0000" and item["content"] == "연락처 010-1234-5678"


def test_upload_error_does_not_echo_personal_data(client, db, uploader):
    res = upload(client, uploader, "x.csv", csv_bytes([{**ROW, "채널": "팩스", "전화번호": "010-1234-5678"}]))
    assert res.status_code == 400 and "010-1234-5678" not in res.text and "가상고객" not in res.text


def test_future_dates_are_rejected(client, db, uploader, monkeypatch):
    """오늘이 11/30이면 12월 상담은 올릴 수 없다."""
    from datetime import UTC, datetime

    from app.services import upload_parser

    monkeypatch.setattr(upload_parser, "_now", lambda: datetime(2026, 11, 30, 3, 0, tzinfo=UTC))  # 한국 시간 11/30 12:00
    rows = [
        {**ROW, "상담ID": "PAST", "접수일시": "2026-11-29 23:00:00"},
        {**ROW, "상담ID": "TODAY", "접수일시": "2026-11-30 11:59:00"},
        {**ROW, "상담ID": "LATER", "접수일시": "2026-11-30 12:01:00"},
        {**ROW, "상담ID": "DEC", "접수일시": "2026-12-14 10:00:00"},
    ]
    body = _invalid(client, db, uploader, "future.csv", csv_bytes(rows))
    assert [(e["row"], e["reason"]) for e in body["errors"]] == [
        (4, "접수일시: 아직 오지 않은 날짜입니다"), (5, "접수일시: 아직 오지 않은 날짜입니다"),
    ]
    assert upload(client, uploader, "ok.csv", csv_bytes(rows[:2])).status_code == 201


def test_upload_summary_has_no_personal_data_or_consult_text(client, db, uploader):
    """업로드 확인 요약(API-02 summary)은 건수만 준다. 고객명·연락처·주소·주문번호·문의 원문이 응답에 없다."""
    row = {
        **ROW, "고객명": "홍비밀", "전화번호": "010-7777-6666", "이메일": "secret@example.com", "주소": "서울시 비밀구",
        "주문번호": "ORD-998877", "문의내용": "원문에만 있는 문장입니다", "처리내용": "처리 원문 문장",
    }
    res = upload(client, uploader, "pii.csv", csv_bytes([row, {**row, "상담ID": "C-2", "채널": "전화", "문의유형": "환불"}]))
    assert res.status_code == 201
    text_body = res.text
    for secret in ("홍비밀", "010-7777-6666", "secret@example.com", "비밀구", "ORD-998877", "원문에만", "처리 원문", "상담원01"):
        assert secret not in text_body
    summary = res.json()["summary"]
    assert {i["name"]: i["count"] for i in summary["by_type"]}["환불"] == 1
    assert {i["name"]: i["count"] for i in summary["by_channel"]}["전화"] == 1
    # 목록(API-14)에는 요약을 싣지 않는다(목록마다 다시 세지 않게)
    assert "summary" not in client.get("/api/uploads", headers=auth(uploader)).json()["items"][0]

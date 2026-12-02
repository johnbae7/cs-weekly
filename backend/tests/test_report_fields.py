"""보고서 목록·상세의 표시용 칸 (2026-12-02 팀장 지시).

- 목록(API-05): week_key(모두), upload_id(작성자 본인·검토자만) — 새 보고서 화면의 '보고서가 있는 주' 표시
- 상세(API-06): week_key — 제목의 주차
"""

from tests.helpers import auth
from tests.test_review import _make


def test_list_has_week_key_and_upload_id_only_for_owner_and_reviewer(client, db, world):
    report_id = _make(client, world, review=False)  # 2트랙: 자동 게시(CS팀·상품·물류가 봄)
    for user in (world["uploader"], world["reviewer"]):
        item = next(i for i in client.get("/api/reports", headers=auth(user)).json()["items"] if i["id"] == report_id)
        assert item["week_key"] == "2026-W48" and item["upload_id"] is not None
    item = client.get("/api/reports", headers=auth(world["cs1"])).json()["items"][0]
    assert item["week_key"] == "2026-W48" and item["upload_id"] is None  # 수신자에게는 업로드 번호를 주지 않는다


def test_detail_has_week_keys_for_title(client, db, world):
    from tests.test_uploads import ROW, csv_bytes, upload

    up = world["uploader"]
    prev = upload(client, up, "w47.csv", csv_bytes([{**ROW, "상담ID": "P-1", "접수일시": "2026-11-17 10:00"}])).json()["id"]
    curr = upload(client, up, "w48.csv", csv_bytes([{**ROW, "상담ID": "C-1"}])).json()["id"]
    report_id = client.post(
        "/api/reports", json={"upload_id": curr, "compare_upload_id": prev, "request_review": True}, headers=auth(up)
    ).json()["id"]
    detail = client.get(f"/api/reports/{report_id}", headers=auth(world["reviewer"])).json()
    assert (detail["week_key"], detail["compare_week_key"]) == ("2026-W48", "2026-W47")


def test_r3_highlight_matches_r3_judgment(client, db, world, monkeypatch):
    """비교표 강조(r3_types)는 R3 판정과 같은 조건이다: 설정값 기준, 바로 앞 기간 비교일 때만."""
    from app.core.config import get_settings
    from tests.test_uploads import ROW, csv_bytes, upload

    monkeypatch.setattr(get_settings(), "r3_min_count", 2)
    up = world["uploader"]
    w46 = upload(client, up, "w46.csv", csv_bytes([{**ROW, "상담ID": "A-1", "접수일시": "2026-11-10 10:00"}])).json()["id"]
    w47 = upload(client, up, "w47.csv", csv_bytes([{**ROW, "상담ID": "P-1", "접수일시": "2026-11-17 10:00"}])).json()["id"]
    rows = [{**ROW, "상담ID": f"C-{i}"} for i in range(4)]  # 배송 1 → 4건: +300%, +3건 → R3
    w48 = upload(client, up, "w48.csv", csv_bytes(rows)).json()["id"]

    def make(compare):
        rid = client.post("/api/reports", json={"upload_id": w48, "compare_upload_id": compare}, headers=auth(up)).json()["id"]
        return client.get(f"/api/reports/{rid}", headers=auth(world["reviewer"])).json()

    direct = make(w47)  # 바로 앞 기간: R3 판정, 강조
    assert any(r["rule"] == "R3" and r["detail"].startswith("배송") for r in direct["review_reasons"])
    assert direct["r3_types"] == ["배송"]
    reference = make(w46)  # 사이에 W47이 있어 참고용: R3 판정 없음, 강조 없음
    assert not any(r["rule"] == "R3" for r in reference["review_reasons"]) and reference["r3_types"] == []
    monkeypatch.setattr(get_settings(), "r3_min_count", 10)  # 설정값을 올리면 판정과 강조가 함께 빠진다
    again = make(w47)
    assert not any(r["rule"] == "R3" for r in again["review_reasons"]) and again["r3_types"] == []

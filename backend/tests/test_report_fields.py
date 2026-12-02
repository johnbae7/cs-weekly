"""보고서 목록·상세의 표시용 칸 (2026-12-02 팀장 지시).

- 목록(API-05): week_key(모두), upload_id(작성자 본인·검토자만) — 새 보고서 화면의 '보고서가 있는 주' 표시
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


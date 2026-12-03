"""생성 입력 저장(0008)과 생성 실패 보고서의 다시 생성 (2026-12-02 팀장 지시).

- request_review·resubmit_of를 보고서에 저장한다. resubmit_of는 서버가 검증한 값만 저장한다.
- 예전 보고서(칸이 빈 것)는 지금처럼 판정 사유 R4 문장에서 원래 번호를 읽는다.
- 팀장이 문장을 고치면 edited_by·edited_at을 남긴다.
- 다시 생성(API-04 retry_of): 작성자 본인의 GENERATION_FAILED 보고서만, 한 번만. 입력은 서버가 실패 보고서에서 가져온다.
"""

import json

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from tests.helpers import auth, events, make_user
from tests.test_review import _make, _status


def _row(db, report_id):
    return db.execute(
        text("SELECT request_review, resubmit_of, retry_of, edited_by, edited_at, track, status FROM reports WHERE id = :i"),
        {"i": report_id},
    ).mappings().one()


def _upload_id(db, report_id):
    return db.execute(text("SELECT upload_id FROM reports WHERE id = :i"), {"i": report_id}).scalar_one()


@pytest.fixture
def llm_down(monkeypatch):
    """LLM 업체가 모두 실패하게 만든다(키 없는 업체만 남김). 끄면 다시 가짜 LLM(mock)."""
    settings = get_settings()

    def set_down(down: bool):
        monkeypatch.setattr(settings, "llm_provider_order", "claude" if down else "mock")
        monkeypatch.setattr(settings, "anthropic_api_key", "")

    return set_down


def _reject(client, world, report_id, reason="다시 써 주세요"):
    assert client.post(f"/api/reports/{report_id}/reject", json={"reason": reason}, headers=auth(world["reviewer"])).status_code == 200


def _retry(client, user, failed_id, **extra):
    return client.post("/api/reports", json={"retry_of": failed_id, **extra}, headers=auth(user))


# ---------------------------------------------------------------- 입력 저장 (0008)


def test_inputs_are_saved_and_resubmit_number_is_server_checked(client, db, world):
    first = _make(client, world)  # 팀장 검토 요청(R4)
    assert _row(db, first)["request_review"] is True and _row(db, first)["resubmit_of"] is None
    _reject(client, world, first)
    res = client.post(
        "/api/reports", json={"upload_id": _upload_id(db, first), "resubmit_of": first}, headers=auth(world["uploader"])
    )
    again = res.json()["id"]
    assert _row(db, again)["resubmit_of"] == first and _row(db, again)["track"] == "REVIEW"
    # 검증을 통과하지 못한 번호(남의 것·없는 것)는 저장되지 않는다: 요청 자체가 거부된다
    assert client.post(
        "/api/reports", json={"upload_id": _upload_id(db, first), "resubmit_of": 999}, headers=auth(world["uploader"])
    ).status_code == 403
    assert db.execute(text("SELECT count(*) FROM reports WHERE resubmit_of = 999")).scalar_one() == 0


def test_old_reports_without_column_still_show_resubmit_link(client, db, world):
    """0008 이전 보고서는 칸이 비어 있다. 이때는 판정 사유 R4 문장에서 원래 번호를 읽는다(소급하지 않음)."""
    first = _make(client, world)
    _reject(client, world, first)
    again = client.post(
        "/api/reports", json={"upload_id": _upload_id(db, first), "resubmit_of": first}, headers=auth(world["uploader"])
    ).json()["id"]
    # 예전 보고서처럼: 칸은 비어 있고 R4 문장에 번호가 적혀 있다(2026-12-03부터 새 문장에는 번호를 쓰지 않는다)
    old_reason = json.dumps([{"rule": "R4", "detail": f"반려된 보고서 #{first}을 다시 작성함. 이전 반려 사유: 요약이 틀렸습니다"}], ensure_ascii=False)
    db.execute(
        text("UPDATE reports SET resubmit_of = NULL, review_reasons = CAST(:r AS jsonb) WHERE id = :i"), {"i": again, "r": old_reason}
    )
    db.commit()
    detail = client.get(f"/api/reports/{again}", headers=auth(world["uploader"])).json()
    assert detail["resubmit_of"] == first
    items = {i["id"]: i for i in client.get("/api/reports", headers=auth(world["uploader"])).json()["items"]}
    assert items[first]["resubmitted_as"] == again


def test_section_edit_records_editor_and_time(client, db, world):
    report_id = _make(client, world)
    assert _row(db, report_id)["edited_by"] is None
    res = client.patch(
        f"/api/reports/{report_id}", json={"sections": {"summary": "팀장이 고친 요약"}}, headers=auth(world["reviewer"])
    )
    assert res.status_code == 200
    row = _row(db, report_id)
    assert row["edited_by"] == world["reviewer"].id and row["edited_at"] is not None


# ---------------------------------------------------------------- 다시 생성 (retry_of)


def test_retry_of_review_requested_report_stays_on_team_lead_track(client, db, world, llm_down):
    llm_down(True)
    failed = _make(client, world)  # 팀장 검토 요청 + 생성 실패
    assert _status(db, failed) == "GENERATION_FAILED"
    llm_down(False)
    res = _retry(client, world["uploader"], failed)
    assert res.status_code == 202
    new = res.json()["id"]
    row = _row(db, new)
    assert (row["status"], row["track"], row["request_review"], row["retry_of"]) == ("PENDING_APPROVAL", "REVIEW", True, failed)
    assert any(e["action"] == "report_retry" and e["result"] == "allowed" for e in events(db))


def test_retry_of_failed_resubmission_keeps_link_and_review(client, db, world, llm_down):
    original = _make(client, world)  # 반려하려면 팀장 검토 대기여야 한다
    _reject(client, world, original, "요약이 틀렸습니다")
    llm_down(True)
    failed = client.post(
        "/api/reports", json={"upload_id": _upload_id(db, original), "resubmit_of": original}, headers=auth(world["uploader"])
    ).json()["id"]
    assert _status(db, failed) == "GENERATION_FAILED" and _row(db, failed)["resubmit_of"] == original
    llm_down(False)
    new = _retry(client, world["uploader"], failed).json()["id"]
    row = _row(db, new)
    assert (row["track"], row["resubmit_of"], row["retry_of"]) == ("REVIEW", original, failed)
    detail = client.get(f"/api/reports/{new}", headers=auth(world["reviewer"])).json()
    r4 = [r["detail"] for r in detail["review_reasons"] if r["rule"] == "R4"]
    assert len(r4) == 1 and r4[0].startswith("같은 주 ") and r4[0].endswith("를 다시 작성함. 이전 반려 사유: 요약이 틀렸습니다")


def test_retry_rules_owner_state_once(client, db, world, llm_down):
    llm_down(True)
    failed = _make(client, world)
    llm_down(False)
    other = make_user(db, "up2@example.com", "uploader", name="다른작성자")
    assert _retry(client, other, failed).status_code == 403  # 남의 보고서
    assert _retry(client, other, 999).status_code == 403  # 없는 보고서도 같은 403
    assert _retry(client, world["reviewer"], failed).status_code == 403  # 작성자만
    assert _retry(client, world["uploader"], failed, upload_id=1).status_code == 400  # 입력은 서버가 가져온다
    assert _retry(client, world["uploader"], failed).status_code == 202
    second = _retry(client, world["uploader"], failed)
    assert second.status_code == 409 and second.json()["code"] == "ALREADY_RETRIED"
    done = _make(client, world)  # 실패하지 않은 보고서
    res = _retry(client, world["uploader"], done)
    assert res.status_code == 409


def test_retry_counts_toward_generation_limit(client, db, world, llm_down, monkeypatch):
    """다시 생성도 시간당 생성 횟수 제한(T-20, T-35)을 받는다."""
    llm_down(True)
    failed = _make(client, world)  # 이 요청으로 시간당 1회를 썼다
    llm_down(False)
    monkeypatch.setattr(get_settings(), "generation_max_per_hour", 1)
    assert _retry(client, world["uploader"], failed).status_code == 429


def test_failed_report_shows_where_it_was_retried(client, db, world, llm_down):
    llm_down(True)
    failed = _make(client, world)
    llm_down(False)
    assert client.get(f"/api/reports/{failed}", headers=auth(world["uploader"])).json()["retried_as"] is None
    new = _retry(client, world["uploader"], failed).json()["id"]
    items = {i["id"]: i for i in client.get("/api/reports", headers=auth(world["uploader"])).json()["items"]}
    assert items[failed]["retried_as"] == new
    assert client.get(f"/api/reports/{failed}", headers=auth(world["reviewer"])).json()["retried_as"] == new


@pytest.mark.parametrize(
    "extra",
    [{"upload_id": 1}, {"compare_upload_id": 1}, {"extra_request": "다르게"}, {"request_review": False},
     {"request_review": True}, {"resubmit_of": 1}],
)
def test_retry_with_other_inputs_is_400_not_ignored(client, db, world, llm_down, extra):
    """retry_of와 다른 입력값을 같이 보내면 무시하지 않고 400. 어떤 값이 쓰였는지 헷갈리지 않게."""
    llm_down(True)
    failed = _make(client, world)
    llm_down(False)
    res = _retry(client, world["uploader"], failed, **extra)
    assert res.status_code == 400 and res.json()["code"] == "VALIDATION_ERROR"
    assert db.execute(text("SELECT count(*) FROM reports WHERE retry_of = :f"), {"f": failed}).scalar_one() == 0

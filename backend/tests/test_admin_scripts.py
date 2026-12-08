"""소유자 계정 스크립트(2026-12-03): 개인정보 정리(purge_pii), DB 직접 수정 기록(admin_sql_log)."""

from sqlalchemy import text

from scripts import admin_sql_log, purge_pii
from tests.helpers import auth
from tests.test_uploads import ROW, csv_bytes, upload


def _rows():
    return [
        {**ROW, "상담ID": "A-1", "고객명": "홍비밀", "문의내용": "홍비밀입니다. 연락처는 010-1234-5678, 배송이 늦어요", "처리내용": "kim@example.com 으로 안내"},
        {**ROW, "상담ID": "A-2", "문의내용": "배송이 늦어요"},
    ]


def test_purge_masks_text_then_clears_five_columns_and_keeps_r1_record(client, db, world):
    upload_id = upload(client, world["uploader"], "a.csv", csv_bytes(_rows())).json()["id"]
    db.execute(text("UPDATE consults SET received_at = now() - interval '100 days' WHERE consult_id = 'A-1'"))
    db.execute(text("UPDATE security_events SET ip = '203.0.113.9', created_at = now() - interval '100 days'"))
    db.commit()
    assert purge_pii.count_targets(db, 90)[0] == 1
    assert db.execute(text("SELECT count(*) FROM consults WHERE pii_purged_at IS NOT NULL")).scalar_one() == 0  # 세기만 한다

    assert purge_pii.purge(db, 90)[0] == 1
    old = db.execute(text("SELECT * FROM consults WHERE consult_id = 'A-1'")).mappings().one()
    assert (old["customer_name"], old["phone"], old["email"], old["address"], old["order_no"]) == ("", "", "", None, None)
    assert "홍비밀" not in old["content"] and "010-1234-5678" not in old["content"] and "배송이 늦어요" in old["content"]
    assert "kim@example.com" not in old["resolution"]
    assert old["pii_purged_at"] is not None and old["pii_kinds"] == ["customer", "phone"]
    kept = db.execute(text("SELECT customer_name, pii_purged_at FROM consults WHERE consult_id = 'A-2'")).one()
    assert kept.customer_name == ROW["고객명"] and kept.pii_purged_at is None  # 기간 안의 행은 그대로

    assert db.execute(text("SELECT count(*) FROM security_events WHERE ip IS NOT NULL AND action <> 'pii_purge'")).scalar_one() == 0
    event = db.execute(text("SELECT target, reason, user_id FROM security_events WHERE action = 'pii_purge'")).one()
    assert event.target == "consults" and event.reason.startswith("days=90 consults=1 event_ips=")
    assert purge_pii.purge(db, 90)[0] == 0  # 다시 돌려도 같은 행을 또 고치지 않는다

    # 정리한 뒤 보고서를 만들어도 R1 판정이 유지된다(기록으로 판정)
    res = client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(world["uploader"]))
    detail = client.get(f"/api/reports/{res.json()['id']}", headers=auth(world["reviewer"])).json()
    assert [r["rule"] for r in detail["review_reasons"]] == ["R1"]

    # 정리된 행은 원본 행 조회에서도 비어 보인다
    page = client.get(f"/api/uploads/{upload_id}/consults", headers=auth(world["reviewer"])).json()["items"]
    assert next(r for r in page if r["consult_id"] == "A-1")["phone"] in ("", None)


def test_purge_records_kinds_for_old_rows_without_record(client, db, world):
    upload(client, world["uploader"], "a.csv", csv_bytes(_rows()))
    db.execute(text("UPDATE consults SET pii_kinds = NULL, received_at = now() - interval '100 days'"))
    db.commit()
    purge_pii.purge(db, 90)
    kinds = dict(db.execute(text("SELECT consult_id, pii_kinds FROM consults")).all())
    assert kinds == {"A-1": ["customer", "phone"], "A-2": []}


def test_purge_masks_product_name_and_keeps_kinds_recalculation(client, db, world):
    """정리할 때 상품명도 mask_pii로 가려 저장한다(T7-4-6). 기록이 없는 예전 행의 pii_kinds 재계산은 상품명도 본다."""
    rows = [
        {**ROW, "상담ID": "P-1", "상품명": "텀블러 문의 010-1234-5678", "문의내용": "배송이 늦어요"},
        {**ROW, "상담ID": "P-2", "상품명": "<특가> 무선 이어폰", "문의내용": "배송이 늦어요"},
        {**ROW, "상담ID": "P-3", "상품명": "", "문의내용": "배송이 늦어요"},
    ]
    upload(client, world["uploader"], "a.csv", csv_bytes(rows))
    db.execute(text("UPDATE consults SET pii_kinds = NULL, received_at = now() - interval '100 days'"))
    db.commit()
    assert purge_pii.purge(db, 90)[0] == 3
    after = {r.consult_id: (r.product_name, r.pii_kinds) for r in db.execute(text("SELECT consult_id, product_name, pii_kinds FROM consults"))}
    assert after["P-1"][0] == "텀블러 문의 [전화번호]" and "phone" in after["P-1"][1]
    assert after["P-2"] == ("<특가> 무선 이어폰", [])  # 개인정보 형태가 없으면 그대로
    assert after["P-3"] == (None, [])


def test_purge_masks_customer_values_in_product_name(client, db, world):
    """상품명에 그 행의 고객명·주문번호가 적혀 있어도 정리한 뒤에는 남지 않는다(PR #7 리뷰 ④, T7-4-12)."""
    rows = [{
        **ROW, "상담ID": "P-9", "고객명": "홍비밀", "주문번호": "ORD-20261123-0099",
        "상품명": "홍비밀님 텀블러 ORD-20261123-0099", "문의내용": "배송이 늦어요",
    }]
    upload(client, world["uploader"], "a.csv", csv_bytes(rows))
    db.execute(text("UPDATE consults SET received_at = now() - interval '100 days'"))
    db.commit()
    assert purge_pii.purge(db, 90)[0] == 1
    after = db.execute(text("SELECT product_name, customer_name, order_no, pii_kinds FROM consults WHERE consult_id = 'P-9'")).one()
    assert "홍비밀" not in after.product_name and "ORD-20261123-0099" not in after.product_name
    assert "텀블러" in after.product_name and (after.customer_name, after.order_no) == ("", None)
    assert "customer" in after.pii_kinds


def test_admin_sql_log_keeps_no_personal_data(db):
    admin_sql_log.log(db, "issues", "시험 이슈 삭제\n010-1234-5678 kim@example.com " + "가" * 200, 2)
    event = db.execute(text("SELECT action, target, result, reason FROM security_events")).one()
    assert (event.action, event.target, event.result) == ("admin_sql", "table:issues", "allowed")
    assert event.reason.startswith("rows=2 what=시험 이슈 삭제")
    assert "010-1234-5678" not in event.reason and "kim@example.com" not in event.reason and "\n" not in event.reason
    assert len(event.reason) <= len("rows=2 what=") + 80

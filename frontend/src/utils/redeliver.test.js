// 재전달 버튼 조건(F-W3-01, T7-4-6). 서버 조건은 backend/tests/test_security_recheck.py가 본다.
// 실행: cd frontend && npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { MOCK_RESEND_HINT, canRedeliver, canRemind, deliveryBadge, failedCount, isStalled, redeliverHint, sendingNotice, stalledAt } from "./redeliver.js";

const NOW = Date.parse("2026-12-08T10:00:00Z");
const minutesAgo = (m) => new Date(NOW - m * 60_000).toISOString();

test("게시가 끝난 보고서는 재전달할 수 있다", () => {
  assert.equal(canRedeliver({ status: "DELIVERED" }, NOW), true);
  assert.equal(canRedeliver({ status: "DELIVERY_FAILED" }, NOW), true);
  for (const status of ["APPROVED", "AUTO_APPROVED", "PENDING_APPROVAL", "REJECTED", "GENERATING", undefined]) {
    assert.equal(canRedeliver({ status }, NOW), false, String(status));
  }
  assert.equal(canRedeliver(undefined, NOW), false);
});

test("게시 중에는 기다리라는 안내를 보여 준다", () => {
  assert.match(redeliverHint({ status: "APPROVED", publishedAt: minutesAgo(1), staleMinutes: 10 }, NOW), /게시 중.*10분/);
  assert.match(redeliverHint({ status: "AUTO_APPROVED" }, NOW), /게시 중/);
  assert.equal(redeliverHint({ status: "DELIVERED" }, NOW), "");
});

test("게시 시각에서 설정 분이 지나도 게시 중이면 끊긴 게시로 보고 재전달을 허용한다", () => {
  for (const status of ["APPROVED", "AUTO_APPROVED"]) {
    assert.equal(canRedeliver({ status, publishedAt: minutesAgo(9), staleMinutes: 10 }, NOW), false);
    assert.equal(canRedeliver({ status, publishedAt: minutesAgo(11), staleMinutes: 10 }, NOW), true);
    assert.equal(canRedeliver({ status, publishedAt: minutesAgo(4), staleMinutes: 3 }, NOW), true);
    assert.match(redeliverHint({ status, publishedAt: minutesAgo(11), staleMinutes: 10 }, NOW), /이어서 보내고/);
  }
  // 게시 시각도 승인 시각도 없으면 버튼을 켜지 않는다
  assert.equal(isStalled({ status: "APPROVED", publishedAt: null, approvedAt: null, staleMinutes: 10 }, NOW), false);
  // 설정값이 이상하면 기본 10분
  assert.equal(canRedeliver({ status: "APPROVED", publishedAt: minutesAgo(9), staleMinutes: 0 }, NOW), false);
  assert.equal(stalledAt({ status: "APPROVED", publishedAt: minutesAgo(0) }), NOW + 10 * 60_000);
  // 게시가 끝난 보고서와 반려 보고서는 시각과 상관없다
  assert.equal(stalledAt({ status: "REJECTED", publishedAt: minutesAgo(30) }), null);
});

test("보내는 중(SENDING) 기록은 실패로 보이거나 세지 않는다", () => {
  assert.deepEqual(deliveryBadge("SENDING"), { className: "warn", label: "결과 확인 전" });
  assert.equal(deliveryBadge("SENT").label, "성공");
  assert.equal(deliveryBadge("FAILED").label, "실패");
  assert.equal(failedCount([{ status: "SENT" }, { status: "SENDING" }, { status: "FAILED" }]), 1);
  assert.equal(failedCount(null), 0);
});

test("게시가 시작되지 않은 승인 보고서는 승인 시각에서 설정 분이 지나면 재전달(게시 다시 실행)을 허용한다", () => {
  for (const status of ["APPROVED", "AUTO_APPROVED"]) {
    const base = { status, publishedAt: null, staleMinutes: 10 };
    assert.equal(canRedeliver({ ...base, approvedAt: minutesAgo(9) }, NOW), false);
    assert.equal(canRedeliver({ ...base, approvedAt: minutesAgo(11) }, NOW), true);
    assert.match(redeliverHint({ ...base, approvedAt: minutesAgo(11) }, NOW), /게시를 다시 실행/);
  }
  // 게시 시각이 있으면 게시 시각이 기준이다
  assert.equal(canRedeliver({ status: "APPROVED", publishedAt: minutesAgo(5), approvedAt: minutesAgo(30), staleMinutes: 10 }, NOW), false);
});

test("시험용 문장(mock) 보고서는 재전달·재알림을 막고 이유를 보여 준다", () => {
  for (const status of ["DELIVERED", "DELIVERY_FAILED"]) {
    assert.equal(canRedeliver({ status, mockText: true }, NOW), false, status);
    assert.equal(canRedeliver({ status, mockText: false }, NOW), true, status);
  }
  const stalled = { status: "APPROVED", publishedAt: minutesAgo(30), staleMinutes: 10 };
  assert.equal(canRedeliver({ ...stalled, mockText: true }, NOW), false);
  assert.equal(redeliverHint({ status: "DELIVERED", mockText: true }, NOW), MOCK_RESEND_HINT);
  assert.equal(redeliverHint({ status: "DELIVERED" }, NOW), "");
  assert.equal(canRemind({ mockText: true }), false);
  assert.equal(canRemind({ mockText: false }), true);
  assert.equal(canRemind({}), true);
  // 복구 재전달 안내(T7-4-12)도 mock 보고서에서는 다시 누르라고 하지 않는다
  const rows = [{ status: "SENDING", sent_at: minutesAgo(30) }];
  for (const status of ["APPROVED", "DELIVERY_FAILED"]) {
    const notice = sendingNotice({ status, staleMinutes: 10, mockText: true }, rows, NOW);
    assert.match(notice, /1건/, status);
    assert.doesNotMatch(notice, /누르/, status);
  }
});

test("복구 재전달 흐름의 '결과 확인 전' 안내가 서버 동작과 맞다(PR #7 리뷰 ⑤)", () => {
  const sending = [{ status: "SENDING", sent_at: minutesAgo(30) }, { status: "SENT", sent_at: minutesAgo(30) }];
  assert.equal(sendingNotice({ status: "DELIVERED" }, [{ status: "SENT", sent_at: minutesAgo(1) }], NOW), "");
  // 1) 게시가 끊긴 채(게시 중) 기록이 이미 10분을 넘었어도: 이번 재전달에서는 건너뛰고, 정리 뒤 한 번 더 눌러야 한다
  const stalled = sendingNotice({ status: "APPROVED", staleMinutes: 10 }, sending, NOW);
  assert.match(stalled, /1건/);
  assert.match(stalled, /한 번 더 누르십시오/);
  assert.doesNotMatch(stalled, /분이 지나야/);
  assert.match(redeliverHint({ status: "APPROVED", publishedAt: minutesAgo(30), staleMinutes: 10 }, NOW), /한 번 더 눌러야/);
  // 2) 복구 1회차로 정리된 뒤(DELIVERY_FAILED): 10분이 지난 기록은 다시 보낸다
  const settled = sendingNotice({ status: "DELIVERY_FAILED", staleMinutes: 10 }, sending, NOW);
  assert.match(settled, /10분이 지난 1건은 재전달을 누르면 다시 보냅니다/);
  assert.doesNotMatch(settled, /분이 지나야/);
  // 3) 게시가 끝났지만 기록이 아직 10분 안이면 기다리라고 안내한다
  const fresh = sendingNotice({ status: "DELIVERY_FAILED", staleMinutes: 10 }, [{ status: "SENDING", sent_at: minutesAgo(3) }], NOW);
  assert.match(fresh, /10분이 지나야 재전달 대상/);
  assert.match(sendingNotice({ status: "DELIVERY_FAILED" }, [{ status: "SENDING", sent_at: minutesAgo(3) }], NOW), /10분/);
});

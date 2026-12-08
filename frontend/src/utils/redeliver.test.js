// 재전달 버튼 조건(F-W3-01). 서버 조건은 backend/tests/test_security_recheck.py가 본다.
// 실행: cd frontend && npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { canRedeliver, redeliverHint } from "./redeliver.js";

test("게시가 끝난 보고서만 재전달할 수 있다", () => {
  assert.equal(canRedeliver("DELIVERED"), true);
  assert.equal(canRedeliver("DELIVERY_FAILED"), true);
  for (const status of ["APPROVED", "AUTO_APPROVED", "PENDING_APPROVAL", "REJECTED", "GENERATING", undefined]) {
    assert.equal(canRedeliver(status), false, String(status));
  }
});

test("게시 중에는 기다리라는 안내를 보여 준다", () => {
  assert.match(redeliverHint("APPROVED"), /게시 중/);
  assert.match(redeliverHint("AUTO_APPROVED"), /게시 중/);
  assert.equal(redeliverHint("DELIVERED"), "");
});

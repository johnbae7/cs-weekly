// 사용 방법 화면에서 누구에게 어떤 도움말이 보이는지(2026-12-07: 경영진에게 이슈 읽기 전용 도움말 추가).
// 실행: cd frontend && npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { audienceOf, tabOf, visible } from "./helpAudience.js";

const active = (role, group = null) => audienceOf({ role, group, status: "ACTIVE" });

test("경영진은 이슈 도움말을 읽기 전용(overview)으로 본다", () => {
  assert.deepEqual(active("recipient", "exec"), ["recipient", "overview"]);
  assert.equal(visible(["overview"], active("recipient", "exec")), true);
  assert.equal(visible(["issue", "overview"], active("recipient", "exec")), true);
  assert.equal(visible(["issue"], active("recipient", "exec")), false); // 조치 입력 안내는 담당 부서용
});

test("CS팀·상품·물류 수신자는 조치 입력 도움말을 그대로 본다", () => {
  for (const group of ["cs", "ops"]) {
    assert.deepEqual(active("recipient", group), ["recipient", "issue"]);
    assert.equal(visible(["issue"], active("recipient", group)), true);
    assert.equal(visible(["overview"], active("recipient", group)), false);
  }
});

test("작성자·승인 전 계정에는 이슈 도움말이 보이지 않고, 팀장은 전부 본다", () => {
  assert.deepEqual(active("uploader"), ["uploader"]);
  assert.equal(visible(["issue", "overview"], active("uploader")), false);
  assert.deepEqual(audienceOf({ role: "recipient", group: "exec", status: "PENDING" }), ["pending"]);
  assert.equal(active("reviewer"), null);
  assert.equal(visible(["overview"], null), true);
  assert.equal(visible([], null), true);
});

test("이슈 질문은 수신자 탭, 여러 역할 질문은 '자주 묻는 질문' 탭", () => {
  assert.equal(tabOf(["issue"]), "recipient");
  assert.equal(tabOf(["overview"]), "recipient");
  assert.equal(tabOf(["issue", "overview"]), "recipient");
  assert.equal(tabOf(["uploader"]), "uploader");
  assert.equal(tabOf(["pending"]), "pending");
  assert.equal(tabOf(["uploader", "recipient"]), "common");
  assert.equal(tabOf(["pending", "uploader", "recipient"]), "common");
  assert.equal(tabOf([]), "reviewer");
});

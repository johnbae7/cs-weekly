// 경영진 이슈·추이 현황 열람(읽기 전용, 2026-12-07)의 화면 표시 규칙.
// 권한 자체는 서버 시험(backend/tests/test_exec_overview.py)이 확인한다. 여기서는 서버가 준 값으로 무엇을 보여 주는지만 본다.
// 실행: cd frontend && npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { actionableCount, canOpenReport, isOverviewReader, isReadOnly, openCount, viewIssueButton } from "./issueAccess.js";

const EXEC = { role: "recipient", group: "exec" };
const CS = { role: "recipient", group: "cs" };
const OPS = { role: "recipient", group: "ops" };
const issue = (over = {}) => ({ status: "OPEN", department: "ops", editable: true, report_viewable: true, ...over });

test("전 부서 현황을 읽는 사람은 경영진 수신자뿐", () => {
  assert.equal(isOverviewReader(EXEC), true);
  for (const who of [CS, OPS, { role: "reviewer", group: null }, { role: "uploader", group: null }, { role: "uploader", group: "exec" }]) {
    assert.equal(isOverviewReader(who), false);
  }
});

test("수정할 수 없는 이슈는 읽기 전용으로 표시한다(입력칸·버튼 숨김)", () => {
  assert.equal(isReadOnly(issue({ editable: false }), "recipient"), true);
  assert.equal(isReadOnly(issue({ editable: true }), "recipient"), false);
});

test("팀장은 읽기 전용 표시 대상이 아니다(대신 입력을 따로 쓴다)", () => {
  assert.equal(isReadOnly(issue({ editable: false }), "reviewer"), false);
});

test("editable이 없는 응답은 기존 동작(입력 가능)으로 본다", () => {
  const legacy = { status: "OPEN", department: "ops" };
  assert.equal(isReadOnly(legacy, "recipient"), false);
  assert.equal(canOpenReport(legacy), true);
});

test("열 수 없는 보고서에는 링크를 걸지 않는다", () => {
  assert.equal(canOpenReport(issue({ report_viewable: false })), false);
  assert.equal(canOpenReport(issue({ report_viewable: true })), true);
});

test("미해결 건수는 전체, 조치할 건수는 수정할 수 있는 것만 센다", () => {
  const items = [
    issue({ editable: false }),
    issue({ editable: false, status: "IN_PROGRESS" }),
    issue({ editable: true, department: "exec" }),
    issue({ editable: false, status: "RESOLVED" }),
    issue({ editable: true, status: "RESOLVED", department: "exec" }),
  ];
  assert.equal(openCount(items), 3);
  assert.equal(actionableCount(items), 1);
});

test("/view: 경영진에게는 '이슈·추이 현황' 버튼을 항상 보여 준다(전 부서 미해결 건수)", () => {
  assert.deepEqual(viewIssueButton(EXEC, null), { label: "이슈·추이 현황", readOnly: true });
  assert.deepEqual(viewIssueButton(EXEC, []), { label: "이슈·추이 현황 (미해결 0건)", readOnly: true });
  const items = [issue({ editable: false, department: "cs" }), issue({ editable: false }), issue({ editable: false, status: "RESOLVED" })];
  assert.deepEqual(viewIssueButton(EXEC, items), { label: "이슈·추이 현황 (미해결 2건)", readOnly: true });
});

test("/view: 다른 수신자는 조치할 이슈가 있을 때만 '이슈 조치하기'", () => {
  assert.equal(viewIssueButton(OPS, null), null);
  assert.equal(viewIssueButton(OPS, []), null);
  assert.equal(viewIssueButton(OPS, [issue({ status: "RESOLVED" })]), null);
  assert.deepEqual(viewIssueButton(OPS, [issue(), issue({ status: "IN_PROGRESS" })]), { label: "이슈 조치하기 (2건)", readOnly: false });
});

test("/view: 작성자·팀장에게는 이슈 버튼이 없다", () => {
  assert.equal(viewIssueButton({ role: "uploader", group: null }, [issue()]), null);
  assert.equal(viewIssueButton({ role: "reviewer", group: null }, [issue()]), null);
});

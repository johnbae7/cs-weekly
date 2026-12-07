// 더 최신 보고서 안내 문구와 이동 버튼(2026-12-07). 무엇이 '더 최신'인지는 서버 시험(backend/tests/test_newer_report.py)이 본다.
// 실행: cd frontend && npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { newerReportNotice } from "./newerReport.js";

const NEWER = { id: 52, week_key: "2026-W49", period_start: "2026-12-01", period_end: "2026-12-07" };
const report = (newer_report) => ({ id: 48, week_key: "2026-W48", newer_report });

test("더 최신 보고서가 있으면 주차·기간과 이동 버튼을 안내한다", () => {
  assert.deepEqual(newerReportNotice(report(NEWER), "/reports"), {
    text: "더 최신 보고서(W49, 12/1~12/7)가 있습니다",
    to: "/reports/52",
    button: "최신 보고서 보기",
  });
});

test("휴대폰 열람 화면에서는 열람 화면 주소로 이동한다", () => {
  assert.equal(newerReportNotice(report(NEWER), "/view").to, "/view/52");
});

test("더 최신 보고서가 없으면(null·없는 칸) 안내하지 않는다", () => {
  assert.equal(newerReportNotice(report(null), "/reports"), null);
  assert.equal(newerReportNotice({ id: 48 }, "/reports"), null);
  assert.equal(newerReportNotice(null, "/reports"), null);
});

test("번호가 없거나 지금 보고서와 같으면 안내하지 않는다", () => {
  assert.equal(newerReportNotice(report({ ...NEWER, id: undefined }), "/reports"), null);
  assert.equal(newerReportNotice(report({ ...NEWER, id: "52/../x" }), "/reports"), null);
  assert.equal(newerReportNotice(report({ ...NEWER, id: 48 }), "/reports"), null);
});

test("기간이 빠져 있어도 주차만으로 안내한다", () => {
  const notice = newerReportNotice(report({ id: 52, week_key: "2026-W49" }), "/view");
  assert.equal(notice.text, "더 최신 보고서(W49)가 있습니다");
});

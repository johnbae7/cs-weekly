// 로그인 뒤 돌아갈 주소 검사(T-10, 2026-12-02 보완). 서버 safe_next(backend/tests/test_return_path.py)와 같은 규칙.
// 실행: cd frontend && npm test (Node 내장 시험 도구, 추가 패키지 없음)
import assert from "node:assert/strict";
import { test } from "node:test";
import { landingPath, loginPath, safeNext, startPath } from "./client.js";

const UNSAFE = [
  null,
  undefined,
  "",
  "view/48",
  "https://evil.example.com",
  "javascript:alert(1)",
  "//evil.example.com",
  "/\\evil.example.com",
  "/\t/evil.example.com",
  "/\n/evil.example.com",
  "/\r/evil.example.com",
  "/\u0000/evil.example.com",
  "/\u001f/evil.example.com",
  "/\u007f/evil.example.com",
  "/view/48\t",
  "/" + "a".repeat(300),
  "/login?next=/view/1",
  "/signup",
  "/oauth/callback",
];
const SAFE = ["/", "/view", "/view/48", "/reports/48", "/issues", "/compare/weeks?from=2026-W47"];

test("안전하지 않은 돌아갈 주소는 첫 화면(/)으로", () => {
  for (const value of UNSAFE) assert.equal(safeNext(value), "/", JSON.stringify(value));
});

test("링크의 /%09/evil.example.com(탭)은 무시한다", () => {
  const value = new URLSearchParams("next=/%09/evil.example.com").get("next");
  assert.equal(value, "/\t/evil.example.com");
  assert.equal(safeNext(value), "/");
  assert.equal(loginPath(value), "/login"); // 401로 로그인 화면에 보낼 때도 넘기지 않는다
});

test("앱 안의 경로는 그대로 둔다", () => {
  for (const value of SAFE) assert.equal(safeNext(value), value);
  assert.equal(loginPath("/view/48"), "/login?next=%2Fview%2F48");
});

test("첫 화면: 휴대폰 폭이 아니면(시험 환경) 수신자도 게시판", () => {
  assert.equal(landingPath("/", "recipient"), "/");
  assert.equal(landingPath("/view/48", "recipient"), "/view/48");
});

test("앱을 열 때의 첫 화면: 휴대폰 수신자만 /view, 새로고침·다른 주소는 그대로", () => {
  const phone = (matches) => ({ matchMedia: () => ({ matches }) });
  globalThis.window = phone(true); // 휴대폰 폭
  try {
    assert.equal(startPath("/", "recipient"), "/view");
    assert.equal(startPath("/", "recipient", true), "/"); // 게시판에서 새로고침하면 게시판 그대로
    assert.equal(startPath("/", "reviewer"), "/");
    assert.equal(startPath("/", "uploader"), "/");
    assert.equal(startPath("/issues", "recipient"), "/issues");
    assert.equal(startPath("/view/48", "recipient"), "/view/48");
    globalThis.window = phone(false); // PC 폭
    assert.equal(startPath("/", "recipient"), "/");
  } finally {
    delete globalThis.window;
  }
});

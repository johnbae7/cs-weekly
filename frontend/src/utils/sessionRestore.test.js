// 새로고침 뒤 로그인 되살리기가 실패했을 때의 판정(2026-12-07): 서버에 닿지 못한 것과 로그인이 풀린 것을 가른다.
// 쿠키·토큰 검사는 서버 시험(backend/tests)이 본다.
// 실행: cd frontend && npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { restoreFailure, retryDelayMs } from "./sessionRestore.js";

const failed = (status) => Object.assign(new Error("실패"), { status });

test("서버에 닿지 못하면(네트워크 끊김·서버 중지) 로그인 화면으로 보내지 않는다", () => {
  assert.equal(restoreFailure(failed(0)), "unreachable");
});

test("서버·중계 오류(백엔드가 꺼졌을 때 개발 프록시 500, 배포 502·503·504)도 로그인이 풀린 것이 아니다", () => {
  for (const status of [500, 502, 503, 504]) assert.equal(restoreFailure(failed(status)), "unreachable");
});

test("요청이 너무 많다는 응답(429)은 잠시 뒤 다시 시도한다", () => {
  assert.equal(restoreFailure(failed(429)), "unreachable");
});

test("쿠키가 없거나 만료·로그아웃(401), 출처 불일치(403)는 이전처럼 로그인 화면으로 간다", () => {
  for (const status of [401, 403]) assert.equal(restoreFailure(failed(status)), "login");
});

test("그 밖의 4xx와 알 수 없는 오류는 이전 동작(로그인 화면)을 따른다", () => {
  for (const status of [400, 404, 405]) assert.equal(restoreFailure(failed(status)), "login");
  assert.equal(restoreFailure(new Error("상태 없음")), "login");
  assert.equal(restoreFailure(undefined), "login");
});

test("자동 재시도 간격은 5초에서 시작해 두 배씩 늘고 60초를 넘지 않는다", () => {
  assert.deepEqual([1, 2, 3, 4, 5, 6, 20].map(retryDelayMs), [5000, 10000, 20000, 40000, 60000, 60000, 60000]);
});

test("실패 횟수가 이상하면(0·음수·숫자 아님) 첫 간격을 쓴다", () => {
  for (const value of [0, -1, 1.5, undefined, "3"]) assert.equal(retryDelayMs(value), 5000);
});

// 새로고침 뒤 로그인 되살리기(POST /auth/session)가 실패했을 때 어디로 갈지 정한다(2026-12-07).
// 서버가 꺼져 있을 때 새로고침하면 로그인 화면으로 나가던 것을 막는다: 서버에 닿지 못한 것은 로그인이 풀린 것이 아니다.
// - "unreachable": 서버에 닿지 못함(status 0), 서버·중계 오류(5xx: 백엔드가 꺼지면 개발 프록시는 500, 배포는 502·503·504),
//   요청이 너무 많음(429). 로그인 화면으로 보내지 않고, 보던 주소를 그대로 둔 채 다시 시도한다
// - "login": 서버가 '로그인 안 됨'이라고 답함(401 쿠키 없음·만료·로그아웃, 403 출처 불일치 등). 이전처럼 로그인 화면으로.
//   알 수 없는 오류(status 없음)도 이전 동작을 따른다
export function restoreFailure(err) {
  const status = err?.status;
  return status === 0 || status === 429 || status >= 500 ? "unreachable" : "login";
}

// 자동으로 다시 시도하기까지 기다리는 시간. 실패할수록 늘려(5초 → 10초 → 20초 → 40초) 60초를 넘기지 않는다.
// 서버가 오래 꺼져 있을 때(운영 시간 밖) 열어 둔 화면이 계속 두드리지 않게 한다
const FIRST_RETRY_MS = 5000;
const MAX_RETRY_MS = 60000;

export function retryDelayMs(failures) {
  const count = Number.isInteger(failures) && failures > 0 ? failures : 1;
  return Math.min(FIRST_RETRY_MS * 2 ** (count - 1), MAX_RETRY_MS);
}

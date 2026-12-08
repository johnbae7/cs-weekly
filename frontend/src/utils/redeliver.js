// 재전달 버튼을 누를 수 있는 상태(서버 API-10과 같은 조건, F-W3-01).
// 게시가 끝난 보고서만 재전달한다. 승인 직후 게시 중(APPROVED·AUTO_APPROVED)에는 서버가 409로 답한다.
const REDELIVERABLE = ["DELIVERED", "DELIVERY_FAILED"];
const PUBLISHING = ["APPROVED", "AUTO_APPROVED"];

export const canRedeliver = (status) => REDELIVERABLE.includes(status);

export const redeliverHint = (status) =>
  PUBLISHING.includes(status) ? "게시 중입니다. 게시가 끝나면 재전달할 수 있습니다." : "";

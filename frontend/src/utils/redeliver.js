// 재전달 버튼을 누를 수 있는 상태(서버 API-10과 같은 조건, F-W3-01·T7-4-6·T7-4-10).
// 게시가 끝난 보고서(DELIVERED·DELIVERY_FAILED)는 재전달할 수 있다. 승인 직후 게시 중(APPROVED·AUTO_APPROVED)에는
// 서버가 409로 답한다. 다만 게시 시각(published_at)에서 staleMinutes(서버 REDELIVER_STALE_MINUTES)가 지났는데도
// 게시 중이면 게시가 끊긴 것으로 보고 재전달(이어서 보내기)을 허용한다. 최종 판정은 서버가 DB 시각으로 한다.
const REDELIVERABLE = ["DELIVERED", "DELIVERY_FAILED"];
const PUBLISHING = ["APPROVED", "AUTO_APPROVED"];
const DEFAULT_STALE_MINUTES = 10;

const staleMinutesOf = (value) => (Number.isFinite(value) && value > 0 ? value : DEFAULT_STALE_MINUTES);

// 게시가 끊긴 것으로 보는 시각(ms). 기준은 게시 시각, 게시가 시작되지 않았으면(게시 시각 없음) 승인 시각.
// 게시 중이 아니거나 기준 시각이 없으면 null
export const stalledAt = ({ status, publishedAt, approvedAt, staleMinutes } = {}) => {
  const base = publishedAt || approvedAt;
  if (!PUBLISHING.includes(status) || !base) return null;
  const at = Date.parse(base);
  return Number.isNaN(at) ? null : at + staleMinutesOf(staleMinutes) * 60_000;
};

export const isStalled = (report = {}, now = Date.now()) => {
  const at = stalledAt(report);
  return at !== null && now > at;
};

// 시험용 문장(mock) 보고서는 재전달·재알림을 막는다(서버 409 MOCK_REPORT와 같은 조건, T7-4-10)
export const MOCK_RESEND_HINT = "시험용 문장으로 만든 보고서라 수신자에게 다시 보낼 수 없습니다(재전달·재알림 불가).";

export const canRedeliver = (report = {}, now = Date.now()) =>
  !report.mockText && (REDELIVERABLE.includes(report.status) || isStalled(report, now));

export const canRemind = (report = {}) => !report.mockText;

export const redeliverHint = (report = {}, now = Date.now()) => {
  if (report.mockText) return MOCK_RESEND_HINT;
  if (!PUBLISHING.includes(report.status)) return "";
  if (isStalled(report, now) && !report.publishedAt) {
    return "게시가 시작되지 않았습니다(승인 직후 작업이 끊겼을 수 있습니다). 재전달을 누르면 게시를 다시 실행해 수신자에게 보냅니다.";
  }
  if (isStalled(report, now)) {
    return "게시가 끝나지 않았습니다(작업이 중간에 끊겼을 수 있습니다). 재전달을 누르면 아직 발송 기록이 없는 수신자에게만 이어서 보냅니다.";
  }
  return `게시 중입니다. 게시가 끝나면 재전달할 수 있습니다. 게시 시각(게시가 시작되지 않았으면 승인 시각)에서 ${staleMinutesOf(report.staleMinutes)}분이 지나도 끝나지 않으면 이어서 보낼 수 있습니다.`;
};

// 전달 이력 한 줄의 결과 표시(T7-4-6). SENDING은 게시 작업이 보내는 중이거나 그 도중 끊겨 결과를 모르는 기록이다.
// 실패로 세지 않는다(재전달 안내·실패 건수에 넣지 않음)
const DELIVERY_BADGES = {
  SENT: { className: "ok", label: "성공" },
  FAILED: { className: "bad", label: "실패" },
  SENDING: { className: "warn", label: "결과 확인 전" },
};

export const deliveryBadge = (status) => DELIVERY_BADGES[status] ?? DELIVERY_BADGES.FAILED;

export const failedCount = (rows) => (rows ?? []).filter((r) => r.status === "FAILED").length;

// 재전달 버튼을 누를 수 있는 상태(서버 API-10과 같은 조건, F-W3-01·T7-4-6·T7-4-10).
// 게시가 끝난 보고서(DELIVERED·DELIVERY_FAILED)는 재전달할 수 있다. 승인 직후 게시 중(APPROVED·AUTO_APPROVED)에는
// 서버가 409로 답한다. 다만 게시 시각(published_at)에서 staleMinutes(서버 REDELIVER_STALE_MINUTES)가 지났는데도
// 게시 중이면 게시가 끊긴 것으로 보고 재전달(이어서 보내기)을 허용한다. 최종 판정은 서버가 DB 시각으로 한다.
const REDELIVERABLE = ["DELIVERED", "DELIVERY_FAILED"];
const PUBLISHING = ["APPROVED", "AUTO_APPROVED"];
const DEFAULT_STALE_MINUTES = 10;

// 서버 REDELIVER_STALE_MINUTES 값(API-06). 비어 있으면 기본값. 화면의 분 숫자는 모두 이 함수로 얻는다
export const staleMinutesOf = (value) => (Number.isFinite(value) && value > 0 ? value : DEFAULT_STALE_MINUTES);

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
    return "게시가 끝나지 않았습니다(작업이 중간에 끊겼을 수 있습니다). 재전달을 누르면 아직 발송 기록이 없는 수신자에게만 이어서 보내고 보고서를 정리합니다. 보내는 도중 끊긴 수신자는 이번에는 건너뛰며, 정리된 뒤 재전달을 한 번 더 눌러야 다시 보냅니다.";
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

// '결과 확인 전'(SENDING) 기록 안내(T7-4-12, PR #7 리뷰 ⑤ 방식 가). 서버 pending_recipients와 같은 규칙:
// - 게시 중(복구 전): 보내는 중 기록이 있는 수신자는 나이와 상관없이 건너뛴다. 복구 재전달 1회차는 나머지에게만
//   보내고 보고서를 정리(DELIVERY_FAILED)할 뿐이고, 이 수신자에게 다시 보내려면 한 번 더 눌러야 한다
// - 게시가 끝난 뒤: 기록 시각에서 설정 분이 지난 것만 다시 보낸다(이미 받았을 수 있어 두 번 받을 수 있음)
export const sendingNotice = (report = {}, rows = [], now = Date.now()) => {
  const sending = (rows ?? []).filter((r) => r.status === "SENDING");
  if (sending.length === 0) return "";
  const minutes = staleMinutesOf(report.staleMinutes);
  const head = `결과를 확인하기 전인 기록이 ${sending.length}건 있습니다(게시 작업이 보내는 중이거나 그 도중 끊김). 실패로 세지 않습니다.`;
  if (report.mockText) return head; // 시험용 문장 보고서는 재전달하지 않는다(이유는 redeliverHint가 보여 준다)
  if (PUBLISHING.includes(report.status)) {
    return `${head} 게시가 끝나지 않은 동안에는 이 수신자를 재전달 대상에서 뺍니다. 복구 재전달을 누르면 나머지에게만 보내고 보고서를 정리하며, 이 수신자에게 다시 보내려면 정리된 뒤 재전달을 한 번 더 누르십시오(이미 받았을 수 있어 두 번 받을 수 있습니다).`;
  }
  const old = sending.filter((r) => now - Date.parse(r.sent_at) > minutes * 60_000).length;
  const fresh = sending.length - old;
  const parts = [head];
  if (old > 0) parts.push(`기록 시각에서 ${minutes}분이 지난 ${old}건은 재전달을 누르면 다시 보냅니다(이미 받았을 수 있어 두 번 받을 수 있습니다).`);
  if (fresh > 0) parts.push(`${fresh}건은 아직 보내는 중일 수 있어 기록 시각에서 ${minutes}분이 지나야 재전달 대상이 됩니다.`);
  return parts.join(" ");
};

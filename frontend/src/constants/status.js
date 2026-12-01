// 값 목록과 화면 표시 이름 (docs/prd.md 4.1, 6장). 백엔드 app/models/enums.py와 같은 값.
export const REPORT_STATUS = {
  GENERATING: "생성 중",
  GENERATION_FAILED: "생성 실패",
  PENDING_APPROVAL: "팀장 검토 대기",
  APPROVED: "게시 처리 중",
  AUTO_APPROVED: "게시 처리 중",
  REJECTED: "반려",
  DELIVERED: "게시됨",
  DELIVERY_FAILED: "게시됨(메일 일부 실패)",
};

// 게시가 끝난 보고서는 어떤 경로로 게시됐는지를 이름에 드러낸다(2026-11-30 팀장 결정).
//   1트랙(팀장 승인) → "승인 후 게시", 2트랙(승인 없이) → "자동 게시"
export function reportStatusLabel(status, track) {
  const how = track === "AUTO" ? "자동 게시" : "승인 후 게시";
  if (status === "DELIVERED") return how;
  if (status === "DELIVERY_FAILED") return `${how}(메일 일부 실패)`;
  return REPORT_STATUS[status] ?? status;
}

export const ISSUE_STATUS = {
  OPEN: "조치 필요",
  IN_PROGRESS: "조치 중",
  RESOLVED: "해결",
};

export const USER_STATUS = {
  PENDING: "열람 승인 대기",
  ACTIVE: "활성",
  REJECTED: "거절",
  DISABLED: "열람 비활성",
  SUSPENDED: "중지",
  DELETED: "삭제",
};

export const ROLES = {
  uploader: "작성자",
  reviewer: "검토자",
  recipient: "수신자",
};

export const RECIPIENT_GROUPS = {
  cs: "CS팀",
  ops: "상품·물류",
  exec: "경영진",
};

// 생성 중 상태 다시 조회 간격 (3초)
export const POLL_INTERVAL_MS = 3000;

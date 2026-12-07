// 이슈·추이 화면의 표시 규칙(2026-12-07 팀장 결정: 경영진은 전 부서 현황을 읽기만 한다).
// 권한은 서버가 판단한다: API-25가 이슈마다 editable·report_viewable을 주고, API-26이 다른 부서 변경을 403으로 막는다.
// 여기서는 서버가 준 값으로 무엇을 보여 줄지만 정한다. 화면에서 숨기는 것은 편의이고 보안 장치가 아니다.

// 전 부서 현황을 읽는 수신자(경영진). 서버 규칙은 backend/app/services/reports.py의 can_view_overview
export const isOverviewReader = ({ role, group }) => role === "recipient" && group === "exec";

// 조치 입력칸을 숨기고 '현황 보기(읽기 전용)'로 보여 줄 이슈인가.
// 팀장은 '담당 부서 대신 입력'을 따로 쓰므로 해당하지 않는다. editable이 없는 응답은 기존 동작(입력 가능)으로 본다
export const isReadOnly = (issue, role) => role !== "reviewer" && issue.editable === false;

// 판정된 보고서 링크를 걸 수 있는가(열 수 없으면 '열람 권한 없음'으로 표시해 403 화면으로 보내지 않는다)
export const canOpenReport = (issue) => issue.report_viewable !== false;

const unresolved = (issue) => issue.status !== "RESOLVED";
// 끝나지 않은 이슈 수(보는 사람이 받은 목록 전체)
export const openCount = (items) => items.filter(unresolved).length;
// 그 가운데 보는 사람이 직접 조치할 수 있는 이슈 수
export const actionableCount = (items) => items.filter((i) => unresolved(i) && i.editable !== false).length;

// 휴대폰 /view 목록 위의 이슈 버튼. 없으면 null.
// - 경영진: '이슈·추이 현황' 버튼을 항상 보여 주고, 목록을 받았으면 전 부서 미해결 건수를 붙인다
// - 그 밖의 수신자: 우리 부서가 조치할 이슈가 있을 때만 '이슈 조치하기'
export function viewIssueButton({ role, group }, items) {
  if (role !== "recipient") return null;
  if (isOverviewReader({ role, group })) {
    return { label: items ? `이슈·추이 현황 (미해결 ${openCount(items)}건)` : "이슈·추이 현황", readOnly: true };
  }
  const count = items ? actionableCount(items) : 0;
  return count > 0 ? { label: `이슈 조치하기 (${count}건)`, readOnly: false } : null;
}

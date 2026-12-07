// 사용 방법(Help.jsx)에서 보는 사람에게 해당하는 내용을 고르는 규칙. 화면을 정리하는 것이지 보안 장치가 아니다.
// 대상 표시: pending(승인 전), uploader, recipient, issue(이슈를 조치하는 부서의 수신자),
// overview(전 부서 이슈·추이 현황을 읽기만 하는 경영진, 2026-12-07). 팀장은 표시와 상관없이 다 본다.
import { isOverviewReader } from "./issueAccess.js";

// 보는 사람이 해당하는 대상 표시. null이면 전부(팀장)
export function audienceOf({ role, status, group }) {
  if (status !== "ACTIVE") return ["pending"];
  if (role === "reviewer") return null;
  if (role === "uploader") return ["uploader"];
  if (role === "recipient") return isOverviewReader({ role, group }) ? ["recipient", "overview"] : ["recipient", "issue"];
  return ["pending"];
}

export const visible = (who, audience) => audience === null || who.some((key) => audience.includes(key));

// 질문이 들어갈 탭: 대상이 한 역할뿐이면 그 역할 탭, 여럿이면 '자주 묻는 질문'.
// 이슈 질문(issue·overview)은 수신자 탭에 둔다. 대상이 빈 배열이면 팀장 전용이다
export function tabOf(who) {
  if (who.length === 0) return "reviewer";
  if (who.every((key) => key === "issue" || key === "overview")) return "recipient";
  if (who.length === 1) return { uploader: "uploader", pending: "pending" }[who[0]] ?? "common";
  return "common";
}

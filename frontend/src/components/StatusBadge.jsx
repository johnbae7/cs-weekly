import { reportStatusLabel } from "../constants/status.js";

const TONE = {
  GENERATING: "info",
  GENERATION_FAILED: "bad",
  PENDING_APPROVAL: "warn",
  APPROVED: "info",
  AUTO_APPROVED: "info",
  REJECTED: "bad",
  DELIVERED: "ok",
  DELIVERY_FAILED: "warn",
};

export default function StatusBadge({ status, track }) {
  return <span className={`badge ${TONE[status] ?? ""}`}>{reportStatusLabel(status, track)}</span>;
}

// 위험도 표시: 정수면 정수(80), 소수가 있으면 한 자리(44.7)
export const formatScore = (score) => (Number.isInteger(score) ? String(score) : Number(score).toFixed(1));

// 위험도 배지: "60/100". 코드가 수식으로 계산한 점수다(docs/prd.md 7.3.1). 만점과 기준값은 서버가 준다.
// 색: 기준값 이상이면 빨강(팀장 검토 대상), 그 아래에서 기준값의 3/4 이상은 노랑, 나머지는 초록.
export function RiskBadge({ score, max = 100, threshold = 80 }) {
  if (score == null) return <span className="muted">–</span>;
  const tone = score >= threshold ? "bad" : score >= threshold * 0.75 ? "warn" : "ok";
  return (
    <span className={`badge plain ${tone}`} title={`위험도 ${formatScore(score)}점 (만점 ${max}점, ${threshold}점 이상이면 팀장 검토)`}>
      {formatScore(score)}<span className="badge-max">/{max}</span>
    </span>
  );
}

export function TrackTag({ track }) {
  if (!track) return <span className="muted">–</span>;
  return <span className="muted small">{track === "REVIEW" ? "검토 필요" : "자동 게시"}</span>;
}

// 판정 사유 규칙 표시 (R1~R4는 번호 그대로, 그 밖은 서버가 붙인 분류)
export const RULE_LABEL = { RISK: "위험도", CHECK: "확인", POLICY: "정책" };
export const RULE_HINT = {
  R1: "민감정보 형태 발견",
  R2: "같은 상품 불량 집중",
  R3: "문의 유형 급증",
  R4: "작성자 검토 요청",
  RISK: "위험도가 기준 이상",
  CHECK: "확인 필요(AI 출력·위험도 계산)",
  POLICY: "자동 게시를 쓰지 않음",
};

export function RuleChips({ rules }) {
  if (!rules?.length) return <span className="muted">–</span>;
  return (
    <span className="chips">
      {rules.map((rule) => (
        <span key={rule} className="chip" title={RULE_HINT[rule] ?? rule}>{RULE_LABEL[rule] ?? rule}</span>
      ))}
    </span>
  );
}

// 게시 조건(docs/prd.md 7.3 트랙 표): ① 판정 사유(R1~R4 등)가 없고 ② 위험도가 기준값 미만이며
// ③ 자동 게시가 켜져 있으면 자동 게시. 하나라도 충족하지 못하면 바로 게시하지 않고 팀장이 확인한 뒤 게시하거나 반려한다.
// 점수만으로 정해지지 않으므로, 보고서마다 조건별 결과를 따로 보여 준다. reason은 코드가 낸 위험도 근거다.
export function PublishConditions({ rules = [], score, reason, max = 100, threshold = 80, track, status }) {
  const pct = (value) => `${(value / max) * 100}%`;
  const ruleOk = rules.length === 0 || (rules.length === 1 && rules[0] === "POLICY");
  const policyOff = rules.includes("POLICY");
  const riskOk = score != null && score < threshold;
  const labels = rules.map((rule) => RULE_LABEL[rule] ?? rule).join(", ");
  return (
    <div className="conditions">
      <h2>게시 조건</h2>
      <p className="muted small">아래 조건을 모두 통과하고 자동 게시가 켜져 있으면 자동 게시됩니다. 하나라도 충족하지 못하면 바로 게시하지 않고, 팀장이 확인한 뒤 게시하거나 반려합니다.</p>
      <ul className="condition-list">
        <li>
          <span className={`verdict ${ruleOk ? "pass" : "hold"}`}>{ruleOk ? "통과" : "팀장 검토"}</span>
          <div>
            <strong>① 판정 사유</strong>
            <span>{ruleOk ? "해당하는 사유가 없습니다." : `${labels} 사유가 있습니다. 위험도 점수와 상관없이 팀장이 확인합니다.`}</span>
          </div>
        </li>
        <li>
          <span className={`verdict ${riskOk ? "pass" : "hold"}`}>{riskOk ? "통과" : "팀장 검토"}</span>
          <div>
            <strong>② 위험도</strong>
            <span>
              {score == null
                ? "위험도를 계산하지 못했습니다."
                : `${formatScore(score)}점 / ${max}점. 기준은 ${threshold}점입니다(${threshold}점 미만 통과, ${threshold}점 이상 팀장 검토).`}
            </span>
            {reason && <span className="muted small">근거: {reason}</span>}
            <div className="risk-bar" role="img" aria-label={`위험도 ${score == null ? "없음" : formatScore(score)}점, 만점 ${max}점, 기준 ${threshold}점`}>
              <span className="risk-zone auto" style={{ width: pct(threshold) }} />
              <span className="risk-zone review" style={{ width: pct(max - threshold) }} />
              {score != null && <span className="risk-pin" style={{ left: pct(score) }}><b>{formatScore(score)}점</b></span>}
            </div>
            <div className="risk-scale" aria-hidden="true">
              <span>0</span>
              <span style={{ left: pct(threshold) }}>{threshold}</span>
              <span style={{ left: "100%" }}>{max}</span>
            </div>
          </div>
        </li>
      </ul>
      {track && (
        <p className="condition-result">
          결과: <strong>{track === "AUTO" ? "자동 게시" : "팀장 검토 후 게시"}</strong>
          {track === "REVIEW" && riskOk && !ruleOk && " — 위험도는 기준 미만이지만 판정 사유가 있어 팀장이 확인합니다."}
          {track === "REVIEW" && policyOff && " — 자동 게시를 쓰지 않도록 설정되어 있어 모든 보고서를 팀장이 확인합니다."}
        </p>
      )}
      {track === "REVIEW" && status === "PENDING_APPROVAL" && (
        <p className="alert alert-warn hold-note">
          {score != null && score >= threshold
            ? `이슈가 확인된 주입니다(위험도 ${formatScore(score)}점). 아직 게시하지 않았고 아무에게도 보내지 않았습니다. 팀장이 승인하면 CS팀·상품물류·경영진에게 게시되고, 반려하면 게시하지 않습니다.`
            : "아직 게시하지 않았고 아무에게도 보내지 않았습니다. 팀장이 승인하면 CS팀·상품물류·경영진에게 게시되고, 반려하면 게시하지 않습니다."}
        </p>
      )}
    </div>
  );
}

// 게시 기준 요약(게시판). 점수만으로 정해지지 않는다는 점을 먼저 적는다
export function TrackCriteria({ max = 100, threshold = 80 }) {
  return (
    <div className="criteria">
      <div><span className="badge plain ok">자동 게시</span> ① 판정 사유(R1~R4)가 없고 ② 위험도가 {threshold}점 미만이며 ③ 자동 게시가 켜져 있을 때 (모두)</div>
      <div><span className="badge plain warn">팀장 검토</span> 판정 사유가 있거나 위험도가 {threshold}점 이상일 때: 바로 게시하지 않고, 팀장이 확인한 뒤 게시(경영진 포함)하거나 반려</div>
      <div className="muted small">위험도는 R2·R3 기준에 얼마나 가까운지를 코드가 계산한 점수입니다. R2·R3에 해당하면 100점입니다.</div>
    </div>
  );
}

// 판정 사유 안내(게시판). 기준 숫자는 서버 설정값을 받아 쓴다.
export function RuleLegend({ criteria }) {
  const { r2 = 5, r3Rate = 30, r3Count = 10, threshold = 80, max = 100 } = criteria ?? {};
  const rows = [
    ["R1", "민감정보", "문의내용이나 AI가 쓴 문장에 전화번호·주민번호·카드번호·계좌번호·API 키 형태가 있음"],
    ["R2", "상품 불량 집중", `같은 상품의 불량 문의(불량·고장·파손 등)가 ${r2}건 이상`],
    ["R3", "문의 유형 급증", `한 문의 유형이 비교 기준보다 ${r3Rate}% 이상이면서 ${r3Count}건 이상 증가(기간 길이가 다르면 일평균으로 환산). 비교 기준이 없으면 보지 않음`],
    ["R4", "작성자 검토 요청", "작성자가 보고서를 만들 때 ‘팀장 검토 요청’을 체크함"],
    ["위험도", "위험도 기준 이상", `코드가 계산한 위험도가 ${threshold}점 이상(만점 ${max}점). 불량 최다 상품 건수 ÷ ${r2}건, 유형별 증가율 ÷ ${r3Rate}%와 증가 건수 ÷ ${r3Count}건 중 작은 값, 이 둘 중 큰 값 × 100`],
    ["확인", "확인 필요", "AI가 낸 근거 상담ID가 실제에 없거나, AI 문장 속 숫자(위험도 포함)가 집계·코드 값과 다르거나, 위험도를 계산하지 못했거나, 지시문 형태의 내용이 발견됨"],
  ];
  return (
    <details className="rule-legend">
      <summary>판정 사유(R1~R4)가 무엇인가요?</summary>
      <table className="table compact">
        <tbody>
          {rows.map(([code, name, text]) => (
            <tr key={code}>
              <td><span className="chip">{code}</span></td>
              <td><strong>{name}</strong></td>
              <td>{text}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">하나라도 해당하면 ‘검토 필요’가 되어 바로 게시하지 않고 팀장이 확인한 뒤 게시하거나 반려합니다. R2·R3는 이슈로도 등록됩니다.</p>
    </details>
  );
}

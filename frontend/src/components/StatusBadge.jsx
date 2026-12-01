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

// 위험도 배지: "57/100". 만점과 기준값은 서버가 준다(기준값은 설정이라 화면에 숫자를 박아 두지 않는다).
// 색: 기준값 이상이면 빨강(팀장 검토 대상), 그 아래에서 '주의' 구간(40점 이상)은 노랑, 나머지는 초록.
export function RiskBadge({ score, max = 100, threshold = 70 }) {
  if (score == null) return <span className="muted">–</span>;
  const tone = score >= threshold ? "bad" : score >= 40 ? "warn" : "ok";
  return (
    <span className={`badge plain ${tone}`} title={`AI 위험도 ${score}점 (만점 ${max}점, ${threshold}점 이상이면 팀장 검토)`}>
      {score}<span className="badge-max">/{max}</span>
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
  RISK: "AI 위험도가 기준 이상",
  CHECK: "AI 출력 확인 필요",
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

// 게시 조건은 두 가지다. 둘 다 통과해야 자동 게시이고, 하나라도 걸리면 승인 후 게시다.
//   ① 판정 사유(R1~R4 등)가 없을 것   ② AI 위험도가 기준값 미만일 것
// 점수만으로 정해지지 않으므로, 보고서마다 두 조건의 결과를 따로 보여 준다.
export function PublishConditions({ rules = [], score, max = 100, threshold = 70, track }) {
  const pct = (value) => `${(value / max) * 100}%`;
  const ruleOk = rules.length === 0;
  const riskOk = score != null && score < threshold;
  const labels = rules.map((rule) => RULE_LABEL[rule] ?? rule).join(", ");
  return (
    <div className="conditions">
      <h2>게시 조건</h2>
      <p className="muted small">아래 두 조건을 모두 통과해야 자동 게시됩니다. 하나라도 걸리면 팀장 승인 후 게시합니다.</p>
      <ul className="condition-list">
        <li>
          <span className={`verdict ${ruleOk ? "pass" : "hold"}`}>{ruleOk ? "통과" : "승인 필요"}</span>
          <div>
            <strong>① 판정 사유</strong>
            <span>{ruleOk ? "해당하는 사유가 없습니다." : `${labels} 사유가 있습니다. 위험도 점수와 상관없이 승인이 필요합니다.`}</span>
          </div>
        </li>
        <li>
          <span className={`verdict ${riskOk ? "pass" : "hold"}`}>{riskOk ? "통과" : "승인 필요"}</span>
          <div>
            <strong>② AI 위험도</strong>
            <span>
              {score == null
                ? "점수를 받지 못했습니다."
                : `${score}점 / ${max}점. 기준은 ${threshold}점입니다(${threshold - 1}점 이하 통과, ${threshold}점 이상 승인 필요).`}
            </span>
            <div className="risk-bar" role="img" aria-label={`AI 위험도 ${score ?? "없음"}점, 만점 ${max}점, 기준 ${threshold}점`}>
              <span className="risk-zone auto" style={{ width: pct(threshold) }} />
              <span className="risk-zone review" style={{ width: pct(max - threshold) }} />
              {score != null && <span className="risk-pin" style={{ left: pct(score) }}><b>{score}점</b></span>}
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
          결과: <strong>{track === "AUTO" ? "자동 게시" : "승인 후 게시"}</strong>
          {track === "REVIEW" && riskOk && !ruleOk && " — 위험도는 기준 미만이지만 판정 사유가 있어 승인이 필요합니다."}
        </p>
      )}
    </div>
  );
}

// 게시 기준 요약(게시판). 점수만으로 정해지지 않는다는 점을 먼저 적는다
export function TrackCriteria({ max = 100, threshold = 70 }) {
  return (
    <div className="criteria">
      <div><span className="badge plain ok">자동 게시</span> ① 판정 사유가 없고 ② AI 위험도가 {threshold - 1}점 이하일 때 (둘 다)</div>
      <div><span className="badge plain warn">승인 후 게시</span> ① 판정 사유(R1~R4)가 있거나 ② AI 위험도가 {threshold}~{max}점일 때 (하나라도)</div>
      <div className="muted small">예: 위험도가 57점이어도 판정 사유(R2·R3)가 있으면 승인 후 게시입니다.</div>
    </div>
  );
}

// 판정 사유 안내(게시판). 기준 숫자는 서버 설정값을 받아 쓴다.
export function RuleLegend({ criteria }) {
  const { r2 = 5, r3Rate = 30, r3Count = 10, threshold = 70, max = 100 } = criteria ?? {};
  const rows = [
    ["R1", "민감정보", "문의내용이나 AI가 쓴 문장에 전화번호·주민번호·카드번호·계좌번호·API 키 형태가 있음"],
    ["R2", "상품 불량 집중", `같은 상품의 불량 문의(불량·고장·파손 등)가 ${r2}건 이상`],
    ["R3", "문의 유형 급증", `한 문의 유형이 비교 기준보다 ${r3Rate}% 이상이면서 ${r3Count}건 이상 증가(기간 길이가 다르면 일평균으로 환산). 비교 기준이 없으면 보지 않음`],
    ["R4", "작성자 검토 요청", "작성자가 보고서를 만들 때 ‘팀장 검토 요청’을 체크함"],
    ["위험도", "AI 위험도 기준 이상", `AI가 매긴 위험도가 ${threshold}점 이상(만점 ${max}점)`],
    ["확인", "AI 출력 확인 필요", "AI가 낸 근거 상담ID가 실제에 없거나, 문장 속 숫자가 집계와 다르거나, 위험도 점수가 없거나, 지시문 형태의 내용이 발견됨"],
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
      <p className="muted small">하나라도 해당하면 ‘검토 필요’가 되어 팀장 승인 후 게시합니다. R2·R3는 이슈로도 등록됩니다.</p>
    </details>
  );
}

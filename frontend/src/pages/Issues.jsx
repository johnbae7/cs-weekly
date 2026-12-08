// 화면 6. 이슈·추이 — API-25 목록, API-26 조치 입력·상태 변경, API-27 순위 추이
// 수신자는 자기 부서 이슈만 보고 조치를 입력한다. 검토자는 전체를 보고 해결을 되돌리거나 메모를 남긴다.
// 경영진은 전 부서 이슈와 게시된 모든 주의 추이를 읽기만 한다(2026-12-07). 무엇을 수정·열람할 수 있는지는
// 서버가 이슈마다 editable·report_viewable로 알려 주고, 다른 부서 이슈 변경은 서버가 403으로 막는다.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client.js";
import { TrendChart } from "../components/ChartPanel.jsx";
import Empty from "../components/Empty.jsx";
import { ISSUE_STATUS, RECIPIENT_GROUPS } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";
import { canOpenReport, isOverviewReader, isReadOnly } from "../utils/issueAccess.js";

const TONE = { OPEN: "bad", IN_PROGRESS: "warn", RESOLVED: "ok" };
// 조치 이력(issue_history.action) 표시 이름
const HISTORY_LABEL = {
  START: "조치 시작",
  NOTE_EDIT: "조치 내용 수정",
  REWORK: "재조치",
  RESOLVE: "해결",
  RESULT_EDIT: "조치 결과 수정",
  REOPEN: "팀장 되돌림",
  MEMO: "팀장 메모",
};
const STATUS_FILTERS = [["", "전체"], ["OPEN", "조치 필요"], ["IN_PROGRESS", "조치 중"], ["RESOLVED", "해결"]];
const time = (iso) => new Date(iso).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });

export default function Issues() {
  const role = useAuthStore((s) => s.role);
  const group = useAuthStore((s) => s.group);
  const overview = isOverviewReader({ role, group }); // 경영진: 전 부서 현황(읽기 전용)
  const [accounts, setAccounts] = useState(null); // 팀장에게만: 그룹별 직접 입력할 수 있는 담당자 수
  const [issues, setIssues] = useState(null);
  const [routing, setRouting] = useState(null); // 이슈가 어느 부서에 배정되는지(서버 설정)
  // 부서 고르기는 이슈를 맡는 부서가 둘 이상일 때만 보인다(기본 설정은 R2·R3 모두 상품·물류라 고를 것이 없다)
  const multiDept = routing ? new Set([routing.fallback, ...Object.values(routing.overrides)]).size > 1 : false;
  const [weeks, setWeeks] = useState(null);
  const [status, setStatus] = useState("");
  const [department, setDepartment] = useState("");
  const [recurrenceOnly, setRecurrenceOnly] = useState(false);
  // 재발 필터 옆 건수: 지금 받은 목록(상태·부서 조건) 가운데 재발 이슈 수. 필터를 켜면 목록 전체가 재발이라 같은 값이다
  const recurCount = issues ? issues.filter((i) => i.recurrence_of).length : 0;
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (department) params.set("department", department);
    if (recurrenceOnly) params.set("recurrence_only", "true");
    try {
      const data = await api(`/issues?${params}`);
      setIssues(data.items);
      setRouting({ fallback: data.department_default, overrides: data.department_overrides ?? {} });
      setAccounts(data.department_accounts ?? null);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, [status, department, recurrenceOnly]);
  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    api("/trends?weeks=4").then((d) => setWeeks(d.weeks)).catch(() => setWeeks([]));
  }, []);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>이슈·추이</h1>
          {role === "reviewer" ? (
            <p>
              판정된 이슈의 조치 현황입니다.
              <br />
              조치 내용과 결과는 담당 부서가 입력하고, 팀장은 결과를 확인해 미흡하면 메모와 함께 되돌립니다.
              <br />
              담당자가 입력할 수 없을 때는 팀장이 대신 입력할 수 있습니다.
            </p>
          ) : overview ? (
            <p>
              모든 부서 이슈의 조치 현황과 게시된 모든 주의 추이입니다(읽기 전용).
              <br />
              조치 내용과 결과는 담당 부서가 입력합니다. 경영진이 담당인 이슈만 여기서 조치 내용을 입력할 수 있습니다.
            </p>
          ) : (
            <p>
              {RECIPIENT_GROUPS[group] ?? "우리 부서"}가 조치할 이슈입니다.
              <br />
              조치 내용을 적어 ‘조치 중’으로, 조치를 마치면 결과를 적어 ‘해결’로 바꿔 주십시오.
            </p>
          )}
        </div>
      </div>

      <div className="section-head">
        <div className="tabs" role="group" aria-label="상태 필터">
          {STATUS_FILTERS.map(([key, label]) => (
            <button key={key} type="button" className="tab" aria-pressed={status === key} onClick={() => setStatus(key)}>{label}</button>
          ))}
        </div>
        <div className="filters">
          {(role === "reviewer" || overview) && multiDept && (
            <label className="inline">
              <span>부서</span>
              <select className="select-sm" value={department} onChange={(e) => setDepartment(e.target.value)}>
                <option value="">전체</option>
                {Object.entries(RECIPIENT_GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
          )}
          {/* 지금 상태·부서 조건에서 재발 이슈가 몇 건인지 보여 준다. 0건이면 숨긴다(켜 둔 상태면 끌 수 있게 남긴다) */}
          {issues && (recurCount > 0 || recurrenceOnly) && (
            <label className="check compact">
              <input type="checkbox" checked={recurrenceOnly} onChange={(e) => setRecurrenceOnly(e.target.checked)} />
              <span title="예전에 해결한 이슈와 같은 상품·문의 유형이 다시 판정된 이슈만 봅니다. 지난 조치가 충분했는지 확인할 때 씁니다">
                재발 이슈만 보기 ({recurCount})
              </span>
            </label>
          )}
        </div>
      </div>

      {routing && (
        <p className="muted small routing">
          이슈 담당 부서: 상품 불량 집중(R2)과 문의 유형 급증(R3) 이슈는 기본으로 <strong>{RECIPIENT_GROUPS[routing.fallback]}</strong>에 배정됩니다.
          {Object.keys(routing.overrides).length > 0 && (
            <> 예외: {Object.entries(routing.overrides).map(([name, dept]) => `${name} → ${RECIPIENT_GROUPS[dept] ?? dept}`).join(", ")}.</>
          )}
        </p>
      )}

      <h2 className="zone-title">이슈 목록</h2>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {!issues ? (
        !error && <p className="muted">불러오는 중…</p>
      ) : issues.length === 0 ? (
        <Empty title="해당하는 이슈가 없습니다">보고서에서 상품 불량 집중(R2)이나 문의 유형 급증(R3)이 판정되면 여기에 등록됩니다.</Empty>
      ) : (
        <div className="issue-list">
          {issues.map((issue) => (
            <IssueCard key={issue.id} issue={issue} role={role} accounts={accounts?.[issue.department]} onChanged={load} />
          ))}
        </div>
      )}

      {/* 추이는 이슈 목록과 구역을 나눈다(이슈가 늘어도 어디부터 추이인지 보이게) */}
      <h2 className="zone-title">최근 4주 추이</h2>
      <div className="card card-pad">
        {weeks ? <TrendChart weeks={weeks} /> : <p className="muted">추이를 불러오는 중…</p>}
      </div>
    </section>
  );
}

function IssueCard({ issue, role, accounts, onChanged }) {
  const reviewer = role === "reviewer";
  const [note, setNote] = useState(issue.action_note ?? "");
  const [result, setResult] = useState(issue.action_result ?? "");
  const [memo, setMemo] = useState(issue.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // 조치 내용·결과는 담당 부서가 적는다. 팀장에게는 입력칸을 접어 두고, 꼭 필요할 때만 대신 입력한다
  const [proxy, setProxy] = useState(false);
  // 다른 부서 이슈(경영진의 현황 열람)는 입력칸·버튼을 숨기고 읽기 전용으로 보여 준다
  const readOnly = isReadOnly(issue, role);
  const canAct = reviewer ? proxy : !readOnly;
  // 해결된 이슈는 한 줄로 접어 둔다(눌러서 펼친다). 팀장 메모칸은 눌렀을 때만 연다
  const resolved = issue.status === "RESOLVED";
  const [expanded, setExpanded] = useState(false);
  const [memoOpen, setMemoOpen] = useState(false);
  const folded = resolved && !expanded;

  const send = async (body) => {
    setBusy(true);
    setError("");
    try {
      await api(`/issues/${issue.id}`, { method: "PATCH", body, done: body.status ? "이슈 상태를 바꿨습니다." : "저장했습니다." });
      await onChanged();
    } catch (e) {
      setError(e.message);
      if (e.status === 409) await onChanged();
    }
    setBusy(false);
  };

  return (
    <article className={`card card-pad issue${folded ? " folded" : ""}`}>
      <header className="issue-head">
        <div>
          <span className={`badge ${TONE[issue.status]}`}>{ISSUE_STATUS[issue.status]}</span>
          <span className="chip">{issue.rule}</span>
          {issue.recurrence_of && (
            <span className="chip recur" title="예전에 해결한 이슈와 같은 상품·문의 유형이 더 뒤 기간에 다시 판정되었습니다. 아래에 이전 이슈와 조치 결과가 있습니다">
              재발
            </span>
          )}
          {readOnly && <span className="chip readonly" title="다른 부서가 조치하는 이슈라 현황만 볼 수 있습니다">현황 보기(읽기 전용)</span>}
          <div className="issue-title">
          <h2>{issue.title}</h2>
          {resolved && (
            <button type="button" className="link small issue-toggle" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded}>
              {expanded ? "접기 ▴" : `해결 ${issue.resolved_at ? time(issue.resolved_at) : ""} · 자세히 ▾`}
            </button>
          )}
          </div>
          <p className="muted small">
            조치 담당 {RECIPIENT_GROUPS[issue.department]} ·{" "}
            {canOpenReport(issue) ? (
              <Link to={`/reports/${issue.report_id}`}>판정된 보고서</Link>
            ) : (
              <span title="이 보고서는 우리 그룹에 게시된 보고서가 아니라 열 수 없습니다">판정된 보고서(열람 권한 없음)</span>
            )}
            {issue.updated_by_name && (
              <> · 마지막 변경 {issue.updated_by_name}({issue.updated_by_role === "reviewer" ? "팀장" : `${RECIPIENT_GROUPS[issue.department]} 담당`}) {time(issue.updated_at)}</>
            )}
          </p>
        </div>
      </header>

      {folded ? null : (
      <>
      {issue.recurrence_of && (
        <p className="alert alert-warn">
          이전에 해결한 이슈가 다시 판정되었습니다. 이전 이슈: {issue.previous_title ?? `#${issue.recurrence_of}`}
          {issue.previous_action_result && <> · 이전 조치 결과: {issue.previous_action_result}</>}
        </p>
      )}
      {issue.note && !reviewer && !readOnly && <p className="alert alert-warn">팀장 메모: {issue.note}</p>}
      {issue.result_reverted && (
        <p className="muted small">이전 결과(팀장이 되돌림): {issue.action_result}</p>
      )}

      {reviewer && issue.status !== "RESOLVED" && !proxy && (
        <div className="waiting">
          <p>
            <strong>{RECIPIENT_GROUPS[issue.department]}</strong> 담당자가 조치 {issue.status === "OPEN" ? "내용" : "결과"}을 입력할 차례입니다.
            {accounts > 0 && <> 담당자 {accounts}명이 로그인해 직접 입력할 수 있습니다.</>}
          </p>
          {accounts === 0 && (
            <p className="alert alert-warn small">
              {RECIPIENT_GROUPS[issue.department]} 담당자 계정이 없어 담당 부서가 직접 입력할 수 없습니다. 담당자가 가입하면{" "}
              <Link to="/admin/users">열람 승인</Link>에서 역할 ‘수신자’, 수신 그룹 ‘{RECIPIENT_GROUPS[issue.department]}’로 승인해 주십시오.
              그 전까지는 아래 [담당 부서 대신 입력]으로 팀장이 기록할 수 있습니다.
            </p>
          )}
          {issue.action_note && (
            <dl className="kv">
              <div>
                <dt>조치 내용({issue.updated_by_role === "reviewer" ? "팀장 대신 입력" : `${RECIPIENT_GROUPS[issue.department]} 입력`})</dt>
                <dd>{issue.action_note}</dd>
              </div>
            </dl>
          )}
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setProxy(true)}>담당 부서 대신 입력</button>
        </div>
      )}
      {readOnly && issue.status !== "RESOLVED" && (
        <div className="waiting">
          <p>
            <strong>{RECIPIENT_GROUPS[issue.department]}</strong> 담당자가 조치 {issue.status === "OPEN" ? "내용" : "결과"}을 입력할 차례입니다.
          </p>
          {issue.action_note && (
            <dl className="kv">
              <div>
                <dt>조치 내용({issue.updated_by_role === "reviewer" ? "팀장 대신 입력" : `${RECIPIENT_GROUPS[issue.department]} 입력`})</dt>
                <dd>{issue.action_note}</dd>
              </div>
            </dl>
          )}
          {issue.note && <p className="muted small">팀장 메모: {issue.note}</p>}
        </div>
      )}
      {reviewer && proxy && issue.status !== "RESOLVED" && (
        <p className="alert alert-warn small">
          팀장이 {RECIPIENT_GROUPS[issue.department]} 대신 입력합니다. 저장하면 ‘마지막 변경’에 팀장 이름이 남습니다.{" "}
          <button type="button" className="link" onClick={() => setProxy(false)}>취소</button>
        </p>
      )}

      {canAct && issue.status !== "RESOLVED" && (
        <p className="muted small">전화번호·계좌번호·주민번호는 저장할 때 자동으로 가려집니다.</p>
      )}

      {canAct && issue.status === "OPEN" && (
        <>
          <label className="field">
            <span>조치 내용</span>
            <textarea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="무엇을 하고 있는지 적어 주십시오" />
          </label>
          <div className="actions">
            <button type="button" className="btn btn-primary" disabled={busy || !note.trim()} onClick={() => send({ status: "IN_PROGRESS", action_note: note })}>
              조치 중으로 변경
            </button>
          </div>
        </>
      )}

      {canAct && issue.status === "IN_PROGRESS" && (
        <>
          <label className="field">
            <span>조치 내용</span>
            <textarea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <label className="field">
            <span>조치 결과</span>
            <textarea rows={2} maxLength={1000} value={result} onChange={(e) => setResult(e.target.value)} placeholder="조치를 마친 결과를 적어 주십시오" />
          </label>
          <div className="actions">
            <button type="button" className="btn" disabled={busy || !note.trim() || note === (issue.action_note ?? "")} onClick={() => send({ action_note: note })}>
              조치 내용 저장
            </button>
            <button type="button" className="btn btn-primary" disabled={busy || !result.trim()} onClick={() => send({ status: "RESOLVED", action_note: note, action_result: result })}>
              해결로 변경
            </button>
          </div>
        </>
      )}

      {issue.status === "RESOLVED" && (
        <dl className="kv">
          <div><dt>조치 내용</dt><dd>{issue.action_note}</dd></div>
          <div><dt>조치 결과</dt><dd>{issue.action_result}</dd></div>
          <div><dt>해결 시각</dt><dd>{issue.resolved_at ? time(issue.resolved_at) : "–"}</dd></div>
        </dl>
      )}

      {issue.history?.length > 0 && (
        <details className="issue-history" open={issue.history.some((h) => h.action === "REOPEN")}>
          <summary>조치 이력 {issue.history.length}건</summary>
          <ol>
            {issue.history.map((h, index) => (
              <li key={index} className={`history-${h.action.toLowerCase()}`}>
                <div className="history-head">
                  <strong>{HISTORY_LABEL[h.action] ?? h.action}</strong>
                  <span className="muted small">
                    {h.actor_name}({h.actor_role === "reviewer" ? "팀장" : `${RECIPIENT_GROUPS[issue.department]} 담당`}) · {time(h.created_at)}
                  </span>
                </div>
                {h.note && <p>{h.note}</p>}
              </li>
            ))}
          </ol>
        </details>
      )}

      {reviewer && !memoOpen && (
        <div className="issue-review compact">
          {issue.note && <p className="muted small">팀장 메모: {issue.note}</p>}
          <div className="actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMemoOpen(true)}>
              {issue.note ? "메모 고치기" : "메모 쓰기"}
            </button>
            {resolved && (
              <button type="button" className="btn btn-ghost btn-sm danger" onClick={() => setMemoOpen(true)}>
                조치 중으로 되돌리기…
              </button>
            )}
          </div>
        </div>
      )}
      {reviewer && memoOpen && (
        <div className="issue-review">
          <label className="field">
            <span>팀장 메모 <em>(담당 부서에 보입니다)</em></span>
            <textarea rows={2} maxLength={1000} value={memo} onChange={(e) => setMemo(e.target.value)} />
          </label>
          <div className="actions">
            <button type="button" className="btn" disabled={busy || memo === (issue.note ?? "")} onClick={() => send({ note: memo })}>메모 저장</button>
            {issue.status === "RESOLVED" && (
              <button type="button" className="btn btn-ghost danger" disabled={busy} onClick={() => send({ status: "IN_PROGRESS", note: memo })}>
                조치 중으로 되돌리기
              </button>
            )}
            <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => { setMemo(issue.note ?? ""); setMemoOpen(false); }}>닫기</button>
          </div>
        </div>
      )}
      </>
      )}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
    </article>
  );
}

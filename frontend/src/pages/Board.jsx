// 화면 1. CS보고게시판 — API-05. 역할별 목록(서버가 범위를 정한다).
// 생성 중인 보고서가 있으면 3초마다 다시 조회한다. 승인·게시 관련 표시는 해당 단계에서 더한다.
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import Empty from "../components/Empty.jsx";
import StatusBadge, { RiskBadge, RuleChips, RuleLegend, TrackCriteria, TrackTag } from "../components/StatusBadge.jsx";
import { POLL_INTERVAL_MS } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";

// 검토자 필터 (화면 1): 서버 쿼리로 바꾼다
const FILTERS = [
  ["", "전체", {}],
  ["pending", "팀장 검토 대기", { status: "PENDING_APPROVAL" }],
  ["review", "검토 필요", { review_required: "true" }],
  ["auto", "자동 게시", { track: "AUTO" }],
];
const md = (iso) => iso.slice(5).replace("-", "/");
const monthOf = (r) => r.period_start.slice(0, 7); // 보고서가 다루는 기간의 시작 달
const monthLabel = (ym) => `${ym.slice(0, 4)}년 ${Number(ym.slice(5))}월`;

export default function Board() {
  const role = useAuthStore((s) => s.role);
  const navigate = useNavigate();
  const [items, setItems] = useState(null);
  const [risk, setRisk] = useState({ max: 100, threshold: 80 });
  const [error, setError] = useState("");
  const [retrying, setRetrying] = useState(null); // 다시 생성 요청 중인 실패 보고서 번호
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState("period_desc");
  const [month, setMonth] = useState(""); // "" = 전체 기간

  const load = useCallback(async () => {
    const params = new URLSearchParams({ ...FILTERS.find(([key]) => key === filter)[2], sort });
    try {
      const data = await api(`/reports?${params}`);
      setItems(data.items);
      setRisk({
        max: data.risk_max, threshold: data.risk_threshold,
        r2: data.r2_min_count, r3Rate: data.r3_increase_rate, r3Count: data.r3_min_count,
      });
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, [filter, sort]);

  useEffect(() => {
    load();
  }, [load]);

  // 생성 실패 보고서를 같은 입력으로 다시 만든다(입력은 서버가 실패 보고서에서 가져온다). 새 보고서 행이 생긴다
  const retry = async (e, id) => {
    e.stopPropagation();
    setRetrying(id);
    let message = "";
    try {
      await api("/reports", { method: "POST", body: { retry_of: id } });
    } catch (err) {
      message = err.message; // 예: 이미 다시 생성한 보고서(409)
    }
    setRetrying(null);
    await load(); // 목록을 새로 받으면 오류 문구가 지워지므로, 받은 뒤에 거부 사유를 보여 준다
    if (message) setError(message);
  };

  const generating = items?.some((r) => r.status === "GENERATING");
  // 지난 달 보고서를 찾아볼 수 있게 달별로 고른다. 달 목록은 받은 보고서에서 만든다
  const months = [...new Set((items ?? []).map(monthOf))].sort().reverse();
  const shown = (items ?? []).filter((r) => !month || monthOf(r) === month);
  const grouped = sort === "period_desc" && !month; // 전체 기간을 기간 순으로 볼 때만 달 머리줄을 넣는다
  useEffect(() => {
    if (!generating) return undefined;
    const timer = setInterval(load, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [generating, load]);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>CS보고게시판</h1>
          <p>
            {role === "uploader" && "내가 요청한 보고서입니다."}
            {role === "reviewer" && "전체 보고서입니다."}
            {role === "recipient" && "우리 그룹에 게시된 보고서입니다."}
          </p>
        </div>
        {role === "uploader" && <Link className="btn btn-primary" to="/upload">새 보고서</Link>}
      </div>

      <div className="section-head">
        {role === "reviewer" ? (
          <div className="tabs" role="group" aria-label="보고서 필터">
            {FILTERS.map(([key, label]) => (
              <button key={key} type="button" className="tab" aria-pressed={filter === key} onClick={() => setFilter(key)}>
                {label}
              </button>
            ))}
          </div>
        ) : <span />}
        <div className="filters">
          <label className="inline">
            <span>기간</span>
            <select className="select-sm" value={month} onChange={(e) => setMonth(e.target.value)}>
              <option value="">전체 ({items?.length ?? 0}건)</option>
              {months.map((ym) => (
                <option key={ym} value={ym}>{monthLabel(ym)} ({items.filter((r) => monthOf(r) === ym).length}건)</option>
              ))}
            </select>
          </label>
          <label className="inline">
            <span>정렬</span>
            <select className="select-sm" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="period_desc">기간 최근 순</option>
              <option value="created_desc">만든 순서(최근)</option>
              <option value="risk_desc">위험도 높은 순</option>
            </select>
          </label>
        </div>
      </div>

      <TrackCriteria max={risk.max} threshold={risk.threshold} />
      <RuleLegend criteria={risk} />
      <IssueCallout role={role} />

      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {!items ? (
        !error && <p className="muted">불러오는 중…</p>
      ) : shown.length === 0 ? (
        <Empty title="보고서가 없습니다">
          {role === "uploader" ? "‘새 보고서’에서 상담기록 파일을 올려 만들 수 있습니다." : "조건에 맞는 보고서가 없습니다."}
        </Empty>
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr><th>기간</th><th>상태</th><th>구분</th><th>판정 사유</th><th>위험도</th><th className="actions-cell" /></tr>
            </thead>
            <tbody>
              {shown.map((r, index) => {
                const open = r.status !== "GENERATING" && r.status !== "GENERATION_FAILED";
                const newMonth = grouped && (index === 0 || monthOf(shown[index - 1]) !== monthOf(r));
                return [
                  newMonth && (
                    <tr key={`m-${monthOf(r)}`} className="month-row">
                      <td colSpan={6}>{monthLabel(monthOf(r))}</td>
                    </tr>
                  ),
                  <tr key={r.id} className={open ? "clickable" : ""} onClick={open ? () => navigate(`/reports/${r.id}`) : undefined}>
                    <td>
                      {open ? (
                        <Link to={`/reports/${r.id}`} className="row-link" onClick={(e) => e.stopPropagation()}>
                          {md(r.period_start)} ~ {md(r.period_end)}
                        </Link>
                      ) : (
                        <strong>{md(r.period_start)} ~ {md(r.period_end)}</strong>
                      )}
                      {role === "recipient" && !r.is_read && <span className="tag">새 글</span>}
                      {r.status === "REJECTED" && r.rejected_reason && <div className="muted small">반려 사유: {r.rejected_reason}</div>}
                      {r.resubmit_of && <div className="small"><span className="tag resubmit">재상신</span> 반려된 #{r.resubmit_of}을 다시 작성</div>}
                      {r.status === "REJECTED" && r.resubmitted_as && (
                        <div className="small muted">다시 작성함 → #{r.resubmitted_as}</div>
                      )}
                    </td>
                    <td data-label="상태">
                      <StatusBadge status={r.status} track={r.track} />
                      {r.status === "GENERATING" && <span className="spinner" aria-hidden="true" />}
                    </td>
                    <td data-label="구분"><TrackTag track={r.track} /></td>
                    <td data-label="판정 사유"><RuleChips rules={r.review_rules} /></td>
                    <td data-label="위험도"><RiskBadge score={r.risk_score} max={risk.max} threshold={risk.threshold} /></td>
                    <td className="actions-cell">
                      {r.status === "GENERATION_FAILED" && role === "uploader" && (
                        r.retried_as ? (
                          <Link className="small" to={`/reports/${r.retried_as}`} onClick={(e) => e.stopPropagation()}>다시 생성함 → #{r.retried_as}</Link>
                        ) : (
                          <button type="button" className="btn btn-sm" disabled={retrying === r.id} onClick={(e) => retry(e, r.id)}>
                            {retrying === r.id ? "요청하는 중…" : "다시 생성"}
                          </button>
                        )
                      )}
                      {r.status === "REJECTED" && role === "uploader" && (
                        <Link className="btn btn-sm" to={`/upload?resubmit=${r.id}`} onClick={(e) => e.stopPropagation()}>다시 작성</Link>
                      )}
                    </td>
                  </tr>,
                ];
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

// 수신자: 우리 부서에 조치할 이슈가 있으면 게시판에서 바로 알린다(조치는 담당 부서가 직접 입력한다)
function IssueCallout({ role }) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (role !== "recipient") return;
    api("/issues")
      .then((d) => setCount(d.items.filter((i) => i.status !== "RESOLVED").length))
      .catch(() => {});
  }, [role]);
  if (role !== "recipient" || count === 0) return null;
  return (
    <p className="alert alert-warn callout">
      우리 부서가 조치할 이슈가 {count}건 있습니다. <Link to="/issues">조치내용 입력하기</Link>
    </p>
  );
}

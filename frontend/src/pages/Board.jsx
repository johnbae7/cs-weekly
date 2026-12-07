// 화면 1. CS보고게시판 — API-05. 역할별 목록(서버가 범위를 정한다).
// 생성 중인 보고서가 있으면 3초마다 다시 조회한다. 승인·게시 관련 표시는 해당 단계에서 더한다.
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import Empty from "../components/Empty.jsx";
import StatusBadge, { RiskBadge, RuleChips, RuleLegend, TrackCriteria } from "../components/StatusBadge.jsx";
import { POLL_INTERVAL_MS } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";
import { actionableCount } from "../utils/issueAccess.js";

// 검토자 필터 (화면 1): 서버 쿼리로 바꾼다
const FILTERS = [
  ["", "전체", {}],
  ["pending", "팀장 검토 대기", { status: "PENDING_APPROVAL" }],
  ["review", "검토 필요", { review_required: "true" }],
  ["auto", "자동 게시", { track: "AUTO" }],
];
const GUIDE_KEY = "cs-board-guide"; // 안내를 접었는지(화면 표시 설정일 뿐, 개인정보·토큰 아님)
const md = (iso) => iso.slice(5).replace("-", "/");
const monthOf = (r) => r.period_start.slice(0, 7); // 보고서가 다루는 기간의 시작 달
const monthLabel = (ym) => `${ym.slice(0, 4)}년 ${Number(ym.slice(5))}월`;
const pad2 = (n) => String(n).padStart(2, "0");
const madeAt = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
};
// 연결된 보고서를 #번호 대신 사람이 읽는 이름으로: 같은 주면 'N차', 다른 주면 '기간 N차', 볼 수 없으면 '이전 보고서'
const refName = (ref, r) => {
  if (!ref) return "이전 보고서";
  return ref.week_key === r.week_key ? `${ref.version}차` : `${md(ref.period_start)}~${md(ref.period_end)} ${ref.version}차`;
};
// 한 주에 한 줄(2026-12-02 팀장 결정 A안): 같은 주 보고서를 묶고, 게시된 것(없으면 가장 최근 것)을 대표 줄로 둔다.
// 서버가 기간 최근 순·번호 큰 순으로 주므로 묶음 안에서도 최근 것이 앞에 온다
function groupByWeek(list) {
  const groups = [];
  const byWeek = new Map();
  for (const r of list) {
    if (!byWeek.has(r.week_key)) {
      const group = { week: r.week_key, members: [] };
      byWeek.set(r.week_key, group);
      groups.push(group);
    }
    byWeek.get(r.week_key).members.push(r);
  }
  return groups.map(({ week, members }) => {
    const main = members.find((m) => m.published_at) ?? members[0];
    return { week, main, others: members.filter((m) => m !== main) };
  });
}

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
  const [guideOpen, setGuideOpen] = useState(() => {
    try {
      return window.localStorage.getItem(GUIDE_KEY) !== "closed";
    } catch {
      return true; // 저장소를 쓸 수 없으면 늘 펼친다
    }
  });
  const rememberGuide = (open) => {
    setGuideOpen(open);
    try {
      if (open) window.localStorage.removeItem(GUIDE_KEY);
      else window.localStorage.setItem(GUIDE_KEY, "closed");
    } catch {
      /* 기억하지 못해도 화면은 그대로 동작한다 */
    }
  };
  const [monthsShown, setMonthsShown] = useState(3);
  const [openWeeks, setOpenWeeks] = useState(() => new Set()); // 펼친 주(이 주의 다른 보고서)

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
      await api("/reports", { method: "POST", body: { retry_of: id }, done: "다시 생성을 요청했습니다." });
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
  // 같은 주 묶기는 '전체'를 기간 순으로 볼 때만 한다. 필터(팀장 검토 대기 등)나 다른 정렬에서는 보고서를 모두 펼쳐 보인다
  const byWeek = filter === "" && sort === "period_desc";
  const allGroups = byWeek ? groupByWeek(shown) : shown.map((r) => ({ week: r.week_key, main: r, others: [] }));
  // 전체 기간을 기간 순으로 볼 때는 최근 3개월(보고서가 있는 달 기준)만 먼저 보여 준다. '이전 달 더 보기'로 3개월씩 더 편다
  const recentMonths = grouped ? months.slice(0, monthsShown) : months;
  const groups = grouped ? allGroups.filter((g) => recentMonths.includes(monthOf(g.main))) : allGroups;
  const hiddenMonths = grouped ? months.length - recentMonths.length : 0;
  const toggleWeek = (week) =>
    setOpenWeeks((prev) => {
      const next = new Set(prev);
      if (next.has(week)) next.delete(week);
      else next.add(week);
      return next;
    });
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

      {/* 게시 기준·판정 사유 안내: 처음에는 펼쳐 두고, 접은 상태만 이 브라우저에 기억한다 */}
      <details className="fold guide" open={guideOpen} onToggle={(e) => rememberGuide(e.currentTarget.open)}>
        <summary>게시 기준과 판정 사유 안내</summary>
        <TrackCriteria max={risk.max} threshold={risk.threshold} />
        <RuleLegend criteria={risk} />
      </details>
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
          <table className="table board">
            <thead>
              <tr><th>기간</th><th>상태</th><th>판정 사유</th><th>위험도</th><th className="actions-cell" /></tr>
            </thead>
            <tbody>
              {groups.map((g, index) => {
                const r = g.main;
                const newMonth = grouped && (index === 0 || monthOf(groups[index - 1].main) !== monthOf(r));
                const expanded = openWeeks.has(g.week);
                const pending = g.others.filter((o) => o.status === "PENDING_APPROVAL").length;
                return [
                  newMonth && (
                    <tr key={`m-${monthOf(r)}`} className="month-row">
                      <td colSpan={5}>{monthLabel(monthOf(r))}</td>
                    </tr>
                  ),
                  <ReportRow key={r.id} r={r} role={role} risk={risk} retrying={retrying} onRetry={retry} navigate={navigate} />,
                  g.others.length > 0 && (
                    <tr key={`t-${g.week}`} className="week-toggle">
                      <td colSpan={5}>
                        <button type="button" onClick={() => toggleWeek(g.week)} aria-expanded={expanded}>
                          이 주의 다른 보고서 {g.others.length}건 {expanded ? "접기 ▴" : "보기 ▾"}
                        </button>
                        {role === "reviewer" && pending > 0 && <span className="muted small"> 팀장 검토 대기 {pending}건 포함</span>}
                      </td>
                    </tr>
                  ),
                  ...(expanded
                    ? g.others.map((o) => (
                        <ReportRow key={o.id} r={o} role={role} risk={risk} retrying={retrying} onRetry={retry} navigate={navigate} sub />
                      ))
                    : []),
                ];
              })}
            </tbody>
          </table>
          {hiddenMonths > 0 && (
            <div className="more-row">
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMonthsShown((n) => n + 3)}>
                이전 달 더 보기 ({hiddenMonths}개월 남음)
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// 게시판 한 줄. 같은 주에 보고서가 여럿이면 'N차 · 만든 시각'을 붙이고, 연결된 보고서는 #번호 대신 차수로 적는다
function ReportRow({ r, role, risk, retrying, onRetry, navigate, sub = false }) {
  const open = r.status !== "GENERATING" && r.status !== "GENERATION_FAILED";
  return (
    <tr className={`${open ? "clickable" : ""}${sub ? " sub-row" : ""}`} onClick={open ? () => navigate(`/reports/${r.id}`) : undefined}>
      <td>
        {open ? (
          <Link to={`/reports/${r.id}`} className="row-link" onClick={(e) => e.stopPropagation()}>
            {md(r.period_start)} ~ {md(r.period_end)}
          </Link>
        ) : (
          <strong>{md(r.period_start)} ~ {md(r.period_end)}</strong>
        )}
        {role === "recipient" && !r.is_read && <span className="tag">새 글</span>}
        {r.mock_text && <span className="tag mock" title="AI 대신 정해진 시험용 문장이 들어간 보고서입니다(숫자는 실제 집계)">시험용 문장</span>}
        {r.week_versions > 1 && <div className="muted small">{r.version}차 · {madeAt(r.created_at)} 만듦</div>}
        {r.status === "REJECTED" && r.rejected_reason && <div className="muted small">반려 사유: {r.rejected_reason}</div>}
        {r.resubmit_of && (
          <div className="small"><span className="tag resubmit">재상신</span> {refName(r.resubmit_of_ref, r)}(반려)를 다시 작성</div>
        )}
        {r.status === "REJECTED" && r.resubmitted_as && (
          <div className="small muted">다시 작성함 → {refName(r.resubmitted_as_ref, r)}</div>
        )}
      </td>
      <td data-label="상태">
        <StatusBadge status={r.status} track={r.track} />
        {r.status === "GENERATING" && <span className="spinner" aria-hidden="true" />}
      </td>
      <td data-label="판정 사유"><RuleChips rules={r.review_rules} /></td>
      <td data-label="위험도"><RiskBadge score={r.risk_score} max={risk.max} threshold={risk.threshold} /></td>
      <td className="actions-cell">
        {r.status === "GENERATION_FAILED" && role === "uploader" && (
          r.retried_as ? (
            <Link className="small" to={`/reports/${r.retried_as}`} onClick={(e) => e.stopPropagation()}>
              다시 생성함 → {refName(r.retried_as_ref, r)}
            </Link>
          ) : (
            <button type="button" className="btn btn-sm" disabled={retrying === r.id} onClick={(e) => onRetry(e, r.id)}>
              {retrying === r.id ? "요청하는 중…" : "다시 생성"}
            </button>
          )
        )}
        {r.status === "GENERATION_FAILED" && role === "reviewer" && r.retried_as && (
          <span className="small muted">다시 생성함 → {refName(r.retried_as_ref, r)}</span>
        )}
        {r.status === "REJECTED" && role === "uploader" && (
          <Link className="btn btn-sm" to={`/upload?resubmit=${r.id}`} onClick={(e) => e.stopPropagation()}>다시 작성</Link>
        )}
      </td>
    </tr>
  );
}

// 수신자: 우리 부서에 조치할 이슈가 있으면 게시판에서 바로 알린다(조치는 담당 부서가 직접 입력한다)
function IssueCallout({ role }) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (role !== "recipient") return;
    api("/issues")
      .then((d) => setCount(actionableCount(d.items))) // 직접 조치할 수 있는 이슈만(경영진이 읽기만 하는 다른 부서 이슈는 빼고)
      .catch(() => {});
  }, [role]);
  if (role !== "recipient" || count === 0) return null;
  return (
    <p className="alert alert-warn callout">
      우리 부서가 조치할 이슈가 {count}건 있습니다. <Link to="/issues">조치내용 입력하기</Link>
    </p>
  );
}

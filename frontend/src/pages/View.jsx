// 게시물 열람 전용 화면(2026-12-02 팀장 지시). 휴대폰에서 메일 링크로 보고서를 쉽게 보기 위한 화면이다.
// - /view: 내가 볼 수 있는 게시 보고서 목록, /view/:id: 보고서 열람
// - 사이드바·관리 메뉴 없이 보고서만 보여 준다. API는 그대로(API-05·06·22·25·27), 권한 검사는 서버가 한다.
// - 읽음은 수신자가 게시된 보고서를 열 때만 기록한다(API-22). 작성자·팀장은 기록하지 않는다(열람 현황이 부풀지 않게).
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client.js";
import Brand from "../components/Brand.jsx";
import { CompareChart, ReportTrend } from "../components/ChartPanel.jsx";
import Empty from "../components/Empty.jsx";
import ReportView from "../components/ReportView.jsx";
import { reportStatusLabel } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";
import { viewIssueButton } from "../utils/issueAccess.js";
import { newerReportNotice } from "../utils/newerReport.js";

const md = (iso) => (iso ? `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}` : "");

// 위쪽 막대는 화면 맨 위에 고정된다. 목록에서는 서비스 이름, 보고서에서는 ReportBar(목록 버튼·주차·게시 방식·비교 기준)를 둔다
function ViewShell({ bar, children }) {
  return (
    <div className="view-shell">
      <header className="view-top">
        {bar ?? (
          <Link to="/view" className="view-brand" aria-label="게시된 보고서 목록">
            <Brand />
          </Link>
        )}
        <Link to="/" className="btn btn-ghost btn-sm view-menu">전체 메뉴</Link>
      </header>
      <main className="view-main">{children}</main>
    </div>
  );
}

// 보고서 화면의 고정 막대: 중간·맨 아래를 보고 있어도 목록으로 돌아가는 버튼과 어떤 보고서인지가 늘 보인다
function ReportBar({ report }) {
  const compare = report?.metrics_json?.compare;
  return (
    <div className="view-bar">
      <Link to="/view" className="btn btn-ghost btn-sm view-back" aria-label="보고서 목록으로">← 목록</Link>
      <div className="view-bar-text">
        <h1 className="view-bar-title">
          {report ? (
            <>
              {report.week_key} <span className="muted">({md(report.period_start)}~{md(report.period_end)})</span>
            </>
          ) : (
            "보고서"
          )}
        </h1>
        {report && (
          <div className="view-bar-meta">
            <span className="badge plain">{reportStatusLabel(report.status, report.track)}</span>
            {report.compare_week_key && (
              <span className="tag">
                비교 기준 {report.compare_week_key.slice(5)}
                {compare?.reference_only ? " · 참고용" : ""}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function ViewList() {
  const role = useAuthStore((s) => s.role);
  const group = useAuthStore((s) => s.group);
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [issues, setIssues] = useState(null);
  // 담당 부서에 끝나지 않은 이슈가 있으면 '이슈 조치하기', 경영진에게는 '이슈·추이 현황'을 항상 보여 준다(읽기 전용)
  const issueButton = viewIssueButton({ role, group }, issues);

  useEffect(() => {
    // 서버가 역할별로 거른 목록에서 게시된 것만 보여 준다(수신자는 원래 게시된 것만 받는다)
    api("/reports?sort=period_desc")
      .then((data) => setItems(data.items.filter((r) => r.published_at)))
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    if (role !== "recipient") return;
    api("/issues")
      .then((d) => setIssues(d.items))
      .catch(() => {});
  }, [role]);

  return (
    <ViewShell>
      <h1 className="view-title">게시된 보고서</h1>
      {issueButton && (
        <Link className={`btn ${issueButton.readOnly ? "" : "btn-primary "}view-issue-btn`} to="/issues">
          {issueButton.label}
        </Link>
      )}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {!items ? (
        !error && <p className="muted">불러오는 중…</p>
      ) : items.length === 0 ? (
        <Empty title="아직 게시된 보고서가 없습니다" />
      ) : (
        <ul className="view-list">
          {items.map((r) => (
            <li key={r.id}>
              <Link to={`/view/${r.id}`} className="view-card">
                <div className="view-card-head">
                  <strong>
                    {r.week_key} <span className="muted">({md(r.period_start)}~{md(r.period_end)})</span>
                  </strong>
                  {role === "recipient" && !r.is_read && <span className="tag">새 글</span>}
                </div>
                <div className="muted small">{reportStatusLabel(r.status, r.track)}</div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </ViewShell>
  );
}

export function ViewReport() {
  const { id } = useParams();
  const role = useAuthStore((s) => s.role);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [weeks, setWeeks] = useState(null);

  useEffect(() => {
    setReport(null);
    setError("");
    api(`/reports/${id}`)
      .then(setReport)
      .catch((e) =>
        setError(
          e.status === 403 || e.status === 404
            ? "이 보고서를 볼 수 없습니다. 아직 게시되지 않았거나 우리 그룹에 게시된 보고서가 아닙니다."
            : e.message,
        ),
      );
  }, [id]);

  // 4주 추이: 이 보고서 주까지, 보는 사람이 볼 수 있는 주 가운데 최근 4개(API-27 report_id).
  // 보고서를 연 뒤에만 부른다(볼 수 없는 보고서에서 차단 기록이 두 번 남지 않게)
  const loadedId = report?.id;
  useEffect(() => {
    setWeeks(null);
    if (!loadedId) return;
    api(`/trends?weeks=4&report_id=${loadedId}`).then((d) => setWeeks(d.weeks)).catch(() => setWeeks(null));
  }, [loadedId]);

  const published = Boolean(report?.published_at);
  useEffect(() => {
    if (role !== "recipient" || !published) return; // 작성자·팀장은 읽음을 남기지 않는다
    api(`/reports/${id}/reads`, { method: "POST" }).catch(() => {});
  }, [role, published, id]);

  if (error) {
    return (
      <ViewShell bar={<ReportBar />}>
        <p className="alert alert-error" role="alert">{error}</p>
        <Link className="btn view-bottom-btn" to="/view">보고서 목록으로</Link>
      </ViewShell>
    );
  }
  if (!report) {
    return (
      <ViewShell bar={<ReportBar />}>
        <p className="muted">불러오는 중…</p>
      </ViewShell>
    );
  }

  const compare = report.metrics_json?.compare;
  const newer = newerReportNotice(report, "/view"); // 지난 보고서면 더 최신 보고서 안내(서버가 고른다, 열람은 그대로)
  return (
    <ViewShell bar={<ReportBar report={report} />}>
      {newer && (
        <div className="alert newer-note" role="status">
          <span>{newer.text}</span>
          <Link className="btn btn-sm" to={newer.to}>{newer.button}</Link>
        </div>
      )}
      {role !== "recipient" && (
        <div className="view-meta">
          <Link to={`/reports/${report.id}`} className="small view-detail-link">상세 화면(검토·관리)</Link>
        </div>
      )}

      {report.report_html && (
        <div className="card view-card-body">
          <ReportView html={report.report_html} />
        </div>
      )}
      {compare && (
        <div className="card card-pad section">
          <CompareChart compare={compare} surge={report.r3_types} />
        </div>
      )}
      {weeks?.length > 0 && report.report_html && (
        <div className="card card-pad section">
          <ReportTrend weeks={weeks} />
        </div>
      )}
      {/* 끝까지 읽은 뒤 바로 다음 행동: 목록으로(위쪽 고정 막대에도 같은 버튼이 있다) */}
      <Link className="btn view-bottom-btn" to="/view">보고서 목록으로</Link>
    </ViewShell>
  );
}

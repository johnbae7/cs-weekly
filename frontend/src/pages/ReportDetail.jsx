// 화면 3. 보고서 상세 — API-06. 본문(8개 절)은 iframe sandbox, 기간 비교 그래프는 metrics_json으로 그린다.
// 검토자·1트랙·팀장 검토 대기일 때만 문장 수정·승인·반려(ReviewPanel)를 보여 준다. 2트랙은 버튼이 없다.
// 검토자에게는 게시 뒤 열람 현황·재알림과 전달 이력·재전달을 보여 준다. 수신자는 읽기 전용이고 열 때 읽음이 기록된다.
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client.js";
import { CompareChart, ReportTrend } from "../components/ChartPanel.jsx";
import ReportView from "../components/ReportView.jsx";
import ReviewPanel from "../components/ReviewPanel.jsx";
import DeliveryTable from "../components/DeliveryTable.jsx";
import ReadStatus from "../components/ReadStatus.jsx";
import StatusBadge, { PublishConditions, RiskBadge, RULE_LABEL, RuleChips } from "../components/StatusBadge.jsx";
import { POLL_INTERVAL_MS } from "../constants/status.js";

const md = (iso) => (iso ? `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}` : "");
import { useAuthStore } from "../store/authStore.js";
import { useIsMobile } from "../hooks/useIsMobile.js";
import { newerReportNotice } from "../utils/newerReport.js";

// 연결된 보고서를 #번호 대신 '같은 주 N차(반려된 보고서)'로 적는다. 다른 주면 기간을 붙인다(게시판과 같은 표기)
const refLabel = (ref, report) => {
  if (!ref) return "반려된 보고서";
  const where = ref.week_key === report.week_key ? "같은 주" : `${md(ref.period_start)}~${md(ref.period_end)}`;
  return `${where} ${ref.version}차 보고서(반려)`;
};

export default function ReportDetail() {
  const { id } = useParams();
  const role = useAuthStore((s) => s.role);
  const isMobile = useIsMobile(); // '열람 화면으로 보기'는 휴대폰에서만(PC는 열람 화면 없이 이 화면을 쓴다)
  const [report, setReport] = useState(null);
  const [weeks, setWeeks] = useState(null);
  const [error, setError] = useState("");
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState("");
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try {
      setReport(await api(`/reports/${id}`));
    } catch (e) {
      setError(e.status === 404 ? "보고서를 찾을 수 없습니다." : e.message);
    }
  }, [id]);
  useEffect(() => {
    load();
  }, [load]);

  // 4주 추이: 이 보고서 주까지, 보는 사람이 볼 수 있는 주 가운데 최근 4개(끝 주는 이 보고서가 쓴 업로드)
  useEffect(() => {
    api(`/trends?weeks=4&report_id=${id}`).then((d) => setWeeks(d.weeks)).catch(() => setWeeks(null));
  }, [id]);

  // 수신자가 게시된 보고서를 열면 읽음을 기록한다(API-22). 같은 보고서는 한 번만 호출한다
  const published = Boolean(report?.published_at);
  useEffect(() => {
    if (role !== "recipient" || !published) return;
    api(`/reports/${id}/reads`, { method: "POST" }).catch(() => {});
  }, [role, published, id]);

  const generating = report?.status === "GENERATING";
  // 생성 실패 보고서를 같은 입력으로 다시 만든다(작성자 본인·한 번만, 서버가 다시 검사한다). 새 보고서로 이동한다
  const retry = async () => {
    setRetrying(true);
    try {
      const created = await api("/reports", { method: "POST", body: { retry_of: Number(id) }, done: "다시 생성을 요청했습니다." });
      navigate(`/reports/${created.id}`);
    } catch (e) {
      setRetryError(e.message);
    }
    setRetrying(false);
  };
  // 생성 중이거나 게시 중(메일 발송 중)이면 3초마다 다시 조회한다
  const inProgress = generating || report?.status === "APPROVED" || report?.status === "AUTO_APPROVED";
  useEffect(() => {
    if (!inProgress) return undefined;
    const timer = setInterval(load, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [inProgress, load]);

  if (error) {
    return (
      <section>
        <p className="alert alert-error" role="alert">{error}</p>
        <Link className="btn" to="/">CS보고게시판으로</Link>
      </section>
    );
  }
  if (!report) return <p className="muted">불러오는 중…</p>;

  const compare = report.metrics_json?.compare;
  const newer = newerReportNotice(report, "/reports"); // 지난 보고서면 더 최신 보고서 안내(서버가 고른다, 열람은 그대로)
  const rules = [...new Set(report.review_reasons.map((r) => r.rule))];
  const reviewing = role === "reviewer" && report.status === "PENDING_APPROVAL" && report.track === "REVIEW";
  const reasonList = report.review_reasons.length > 0 && (
    <div className={reviewing ? "card card-pad reasons" : "reasons fold-body"}>
      <h2>검토가 필요한 이유</h2>
      <ul>
        {report.review_reasons.map((r, i) => (
          <li key={i}>
            <span className="badge plain warn">{RULE_LABEL[r.rule] ?? r.rule}</span> {r.detail}
          </li>
        ))}
      </ul>
    </div>
  );
  return (
    <section>
      <div className="page-head">
        <div>
          <span className="detail-links">
            <Link to="/" className="muted small">← CS보고게시판</Link>
            {isMobile && <Link to={`/view/${id}`} className="small">열람 화면으로 보기</Link>}
          </span>
          <h1 style={{ marginTop: 6 }}>
            {report.week_key} ({md(report.period_start)}~{md(report.period_end)}) 보고서
            {report.compare_week_key && (
              <span className="tag compare-tag">
                비교 기준 {report.compare_week_key.slice(5)} ({md(report.compare_period_start)}~{md(report.compare_period_end)})
                {compare?.reference_only ? " · 참고용" : ""}
              </span>
            )}
          </h1>
          {/* 판정 한 줄 요약: 게시 방식·상태, 판정 사유 칩, 위험도. 자세한 조건은 아래 '게시 조건과 판정 사유'(접힘) */}
          <p className="meta">
            <StatusBadge status={report.status} track={report.track} />
            {report.mock_text && (
              <span className="tag mock" title="AI 대신 정해진 시험용 문장이 들어간 보고서입니다(숫자는 실제 집계)">시험용 문장</span>
            )}
            {rules.length > 0 && (
              <>
                <span className="muted small">판정 사유</span>
                <RuleChips rules={rules} />
              </>
            )}
            <span className="muted small">위험도</span>
            <RiskBadge score={report.risk_score} max={report.risk_max} threshold={report.risk_threshold} />
          </p>
        </div>
      </div>

      {newer && (
        <div className="alert newer-note" role="status">
          <span>{newer.text}</span>
          <Link className="btn btn-sm" to={newer.to}>{newer.button}</Link>
        </div>
      )}
      {generating && <p className="alert alert-ok">보고서를 만들고 있습니다. 끝나면 자동으로 표시됩니다.</p>}
      {report.status === "GENERATION_FAILED" && (
        <div className="alert alert-error rejected-note">
          <span>
            보고서를 만들지 못했습니다. 같은 입력으로 다시 만들 수 있습니다.
            {retryError && <> {retryError}</>}
          </span>
          {report.retried_as ? (
            <Link className="btn btn-sm" to={`/reports/${report.retried_as}`}>다시 생성한 보고서 보기{report.retried_as_ref ? ` (${report.retried_as_ref.version}차)` : ""}</Link>
          ) : (
            role === "uploader" && (
              <button type="button" className="btn btn-sm" onClick={retry} disabled={retrying}>
                {retrying ? "요청하는 중…" : "다시 생성"}
              </button>
            )
          )}
        </div>
      )}

      {/* 팀장이 검토할 차례이면 사유를 본문 위에 그대로 보여 준다(사유 확인 → 승인) */}
      {reviewing && reasonList}

      {reviewing && (
        <ReviewPanel key={report.id} report={report} onChanged={load} />
      )}
      {report.status === "REJECTED" && (
        <div className="alert alert-error rejected-note">
          <span>반려된 보고서입니다. 사유: {report.rejected_reason}</span>
          {role === "uploader" && (
            <Link className="btn btn-sm" to={`/upload?resubmit=${report.id}`}>다시 작성</Link>
          )}
        </div>
      )}
      {report.resubmit_of && (
        <p className="alert alert-warn">
          <Link to={`/reports/${report.resubmit_of}`}>{refLabel(report.resubmit_of_ref, report)}</Link>를 다시 작성한 보고서입니다. 다시 작성한 보고서는 팀장이 확인한 뒤 게시합니다.
        </p>
      )}
      {report.status === "DELIVERY_FAILED" && (
        <p className="alert alert-warn">게시되었지만 일부 수신자에게 메일을 보내지 못했습니다.</p>
      )}

      {report.report_html && (
        <div className="card section report-card">
          <ReportView html={report.report_html} expandable />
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

      {report.track && (
        <details className="card card-pad section fold">
          <summary>게시 조건과 판정 사유</summary>
          <PublishConditions
            rules={rules}
            score={report.risk_score}
            reason={(report.risk_reasons ?? []).find((r) => r && "s_r2" in r)?.reason}
            max={report.risk_max}
            threshold={report.risk_threshold}
            track={report.track}
            status={report.status}
          />
          {!reviewing && reasonList}
        </details>
      )}

      {/* 승인됐지만 게시가 시작되지 않은 보고서도 전달 이력·재전달(게시 다시 실행)을 보여 준다(T7-4-6 보완) */}
      {role === "reviewer" && (published || ["APPROVED", "AUTO_APPROVED"].includes(report.status)) && (
        <>
          {published && <ReadStatus reportId={report.id} mockText={report.mock_text} />}
          <DeliveryTable
            reportId={report.id}
            status={report.status}
            publishedAt={report.published_at}
            approvedAt={report.approved_at}
            staleMinutes={report.redeliver_stale_minutes}
            mockText={report.mock_text}
            onChanged={load}
          />
        </>
      )}
    </section>
  );
}

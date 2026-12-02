// 화면 3 검토·승인 (검토자, 1트랙, 팀장 검토 대기일 때만) — API-07 문장 수정, API-08 승인, API-09 반려
// 버튼 숨김은 편의 기능이고 권한·상태 검사는 서버가 한다. 숫자 절은 입력칸을 만들지 않는다.
import { useState } from "react";
import { api } from "../api/client.js";
import Dialog from "./Dialog.jsx";

export default function ReviewPanel({ report, onChanged }) {
  const [mode, setMode] = useState("view"); // view | edit
  const [confirmed, setConfirmed] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const hasReasons = report.review_reasons.length > 0;

  const run = async (call) => {
    setBusy(true);
    setError("");
    try {
      await call();
      await onChanged();
      return true;
    } catch (e) {
      setError(e.message);
      if (e.status === 409) await onChanged(); // 다른 사람이 먼저 처리했다: 최신 상태를 다시 읽는다
      return false;
    } finally {
      setBusy(false);
    }
  };

  const approve = () => run(() => api(`/reports/${report.id}/approve`, { method: "POST", body: { reasons_confirmed: confirmed }, done: "승인했습니다. 게시를 시작합니다." }));
  const reject = async () => {
    const ok = await run(() => api(`/reports/${report.id}/reject`, { method: "POST", body: { reason }, done: "반려했습니다." }));
    if (ok) setRejecting(false);
  };

  if (mode === "edit") {
    return (
      <SectionsForm
        report={report}
        busy={busy}
        error={error}
        onCancel={() => {
          setMode("view");
          setError("");
        }}
        onSave={async (sections) => {
          const ok = await run(() => api(`/reports/${report.id}`, { method: "PATCH", body: { sections }, done: "문장을 저장했습니다." }));
          if (ok) setMode("view");
        }}
      />
    );
  }

  return (
    <div className="card card-pad section review-bar">
      <div>
        <h2>검토·승인</h2>
        <label className="check">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>{hasReasons ? "위 판정 사유와 위험도를 확인했습니다" : "보고서 내용과 위험도를 확인했습니다"}</span>
        </label>
        {error && <p className="alert alert-error" role="alert">{error}</p>}
      </div>
      <div className="row-actions">
        <button type="button" className="btn" onClick={() => setMode("edit")} disabled={busy}>문장 수정</button>
        <button type="button" className="btn btn-ghost danger" onClick={() => setRejecting(true)} disabled={busy}>반려</button>
        <button type="button" className="btn btn-primary" onClick={approve} disabled={busy || !confirmed} title={confirmed ? "" : "확인 표시를 해야 승인할 수 있습니다"}>
          승인하고 게시
        </button>
      </div>

      {rejecting && (
        <Dialog title="보고서 반려" confirmLabel="반려" danger busy={busy} onConfirm={reject} onClose={() => setRejecting(false)}>
          <p>반려하면 이 보고서는 게시되지 않습니다. 사유는 작성자의 CS보고게시판에 표시됩니다.</p>
          <label className="field">
            <span>반려 사유</span>
            <textarea rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} required autoFocus />
          </label>
          {error && <p className="alert alert-error" role="alert">{error}</p>}
        </Dialog>
      )}
    </div>
  );
}

function SectionsForm({ report, busy, error, onSave, onCancel }) {
  const s = report.sections_json ?? {};
  const [summary, setSummary] = useState(s.summary ?? "");
  const [complaints, setComplaints] = useState((s.complaints ?? []).map((c) => ({ title: c.title, detail: c.detail })));
  const [actions, setActions] = useState((s.next_actions ?? []).join("\n"));
  const [comparison, setComparison] = useState(s.comparison_text ?? "");
  const hasCompare = Boolean(report.metrics_json?.compare);

  const setComplaint = (index, key, value) =>
    setComplaints((list) => list.map((c, i) => (i === index ? { ...c, [key]: value } : c)));

  const submit = (e) => {
    e.preventDefault();
    onSave({
      summary,
      complaints,
      next_actions: actions.split("\n").map((a) => a.trim()).filter(Boolean),
      ...(hasCompare ? { comparison_text: comparison } : {}),
    });
  };

  return (
    <form className="card card-pad section" onSubmit={submit}>
      <h2>문장 수정</h2>
      <p className="muted small">문장만 고칠 수 있습니다. 숫자 표는 서버가 계산한 값이라 고칠 수 없고, 문장에 집계와 다른 숫자를 쓰면 저장되지 않습니다.</p>
      <label className="field">
        <span>이번 기간 요약 <em>(3줄까지)</em></span>
        <textarea rows={4} value={summary} onChange={(e) => setSummary(e.target.value)} required />
      </label>
      {complaints.length > 0 && (
        <fieldset className="fieldset">
          <legend>주요 불만 TOP3 <em>(근거 상담ID는 그대로 유지됩니다)</em></legend>
          {complaints.map((c, i) => (
            <div key={i} className="form-grid tight">
              <label className="field">
                <span>{i + 1}번 제목</span>
                <input value={c.title} maxLength={200} onChange={(e) => setComplaint(i, "title", e.target.value)} required />
              </label>
              <label className="field">
                <span>{i + 1}번 설명</span>
                <input value={c.detail} maxLength={500} onChange={(e) => setComplaint(i, "detail", e.target.value)} required />
              </label>
            </div>
          ))}
        </fieldset>
      )}
      <label className="field">
        <span>다음 확인 사항 <em>(한 줄에 하나, 5개까지)</em></span>
        <textarea rows={4} value={actions} onChange={(e) => setActions(e.target.value)} />
      </label>
      {hasCompare && (
        <label className="field">
          <span>기간 비교 문장</span>
          <textarea rows={2} maxLength={500} value={comparison} onChange={(e) => setComparison(e.target.value)} />
        </label>
      )}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="btn" onClick={onCancel} disabled={busy}>취소</button>
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "저장하는 중…" : "저장"}</button>
      </div>
    </form>
  );
}

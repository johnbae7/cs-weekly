// 화면 2. 업로드·생성 — API-02(업로드), API-14(목록·비교 기준), API-04(생성 요청)
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import Empty from "../components/Empty.jsx";

const EXTRA_MAX = 200; // 추가 요청 글자 수(서버도 검사한다)
const MAX_BYTES = 5 * 1024 * 1024; // 안내용. 최종 판정은 서버가 한다
const ACCEPT = [".csv", ".xlsx"];

const size = (bytes) => (bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)}MB` : `${Math.max(1, Math.round(bytes / 1024))}KB`);
const period = (u) => `${u.period_start.slice(5).replace("-", "/")} ~ ${u.period_end.slice(5).replace("-", "/")}`;

export default function UploadCreate() {
  const input = useRef(null);
  const [file, setFile] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null); // 성공한 업로드
  const [failure, setFailure] = useState(null); // {message, errors, truncated}
  const [uploads, setUploads] = useState(null);

  const load = useCallback(async () => {
    try {
      setUploads((await api("/uploads")).items);
    } catch {
      setUploads([]);
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const pick = (picked) => {
    setResult(null);
    setFailure(null);
    if (!picked) return setFile(null);
    const name = picked.name.toLowerCase();
    if (!ACCEPT.some((ext) => name.endsWith(ext))) {
      setFile(null);
      return setFailure({ message: "CSV(.csv) 또는 엑셀(.xlsx) 파일만 올릴 수 있습니다." });
    }
    if (picked.size > MAX_BYTES) {
      setFile(null);
      return setFailure({ message: "파일이 너무 큽니다. 5MB 이하만 올릴 수 있습니다." });
    }
    setFile(picked);
  };

  const submit = async () => {
    if (!file) return;
    setBusy(true);
    setFailure(null);
    const body = new FormData();
    body.append("file", file);
    try {
      setResult(await api("/uploads", { method: "POST", body }));
      setFile(null);
      if (input.current) input.current.value = "";
      load();
    } catch (e) {
      setFailure({ message: e.message, errors: e.errors, truncated: e.truncated });
    }
    setBusy(false);
  };

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>새 보고서</h1>
          <p>상담기록 파일을 올리면 형식과 15개 열을 검사한 뒤 저장합니다.</p>
        </div>
      </div>

      <div className="card card-pad">
        <h2>1. 상담기록 파일 올리기</h2>
        <label
          className={`dropzone ${dragging ? "over" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            pick(e.dataTransfer.files[0]);
          }}
        >
          <input ref={input} type="file" accept={ACCEPT.join(",")} className="sr-only" onChange={(e) => pick(e.target.files[0])} />
          {file ? (
            <>
              <strong>{file.name}</strong>
              <span className="muted small">{size(file.size)} · 다른 파일을 고르려면 누르십시오</span>
            </>
          ) : (
            <>
              <strong>파일을 끌어다 놓거나 눌러서 선택</strong>
              <span className="muted small">CSV 또는 엑셀(.xlsx, 첫 시트) · 5MB, 5,000행까지</span>
            </>
          )}
        </label>
        <div className="actions">
          <button type="button" className="btn btn-primary" onClick={submit} disabled={!file || busy}>
            {busy ? "검사하는 중…" : "업로드"}
          </button>
        </div>

        {result && (
          <div className="result" role="status">
            <p className="alert alert-ok">저장했습니다. 상담 {result.row_count.toLocaleString()}건</p>
            <dl className="kv">
              <div><dt>파일</dt><dd>{result.file_name}</dd></div>
              <div><dt>기간</dt><dd>{result.period_start} ~ {result.period_end}</dd></div>
              <div><dt>주차</dt><dd>{result.week_key}</dd></div>
              <div><dt>형식</dt><dd>{result.file_type.toUpperCase()}{result.encoding ? ` · ${result.encoding}` : ""}</dd></div>
            </dl>
            {result.overlap_warning && (
              <p className="alert alert-warn">이 기간과 겹치는 업로드가 이미 있습니다. 같은 파일을 두 번 올린 것은 아닌지 확인하십시오.</p>
            )}
          </div>
        )}

        {failure && (
          <div className="result" role="alert">
            <p className="alert alert-error">{failure.message}</p>
            {failure.errors?.length > 0 && (
              <div className="card table-wrap">
                <table className="table">
                  <thead><tr><th style={{ width: 90 }}>행</th><th>사유</th></tr></thead>
                  <tbody>
                    {failure.errors.map((e, i) => (
                      <tr key={i}>
                        <td data-label="행">{e.row ?? "–"}</td>
                        <td>{e.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {failure.truncated && <p className="muted small" style={{ marginTop: 8 }}>오류가 많아 처음 50건만 표시했습니다.</p>}
          </div>
        )}
      </div>

      <GenerateForm uploads={uploads ?? []} preferredId={result?.id} />

      <div className="section">
        <div className="section-head">
          <h2>올린 파일<span className="count">{uploads?.length ?? 0}</span></h2>
        </div>
        {!uploads ? (
          <p className="muted">불러오는 중…</p>
        ) : uploads.length === 0 ? (
          <Empty title="아직 올린 파일이 없습니다" />
        ) : (
          <div className="card table-wrap">
            <table className="table">
              <thead>
                <tr><th>주차</th><th>기간</th><th>파일</th><th className="num">행 수</th><th>올린 날</th></tr>
              </thead>
              <tbody>
                {uploads.map((u) => (
                  <tr key={u.id}>
                    <td><strong>{u.week_key}</strong>{u.overlap_warning && <span className="badge warn" style={{ marginLeft: 8 }}>기간 겹침</span>}</td>
                    <td data-label="기간">{period(u)}</td>
                    <td data-label="파일">{u.file_name}</td>
                    <td data-label="행 수" className="num">{u.row_count.toLocaleString()}</td>
                    <td data-label="올린 날">{new Date(u.created_at).toLocaleDateString("ko-KR")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}

// 직전 기간: 대상보다 먼저 끝난 업로드 중 가장 최근 것
function previousOf(target, uploads) {
  return uploads
    .filter((u) => u.id !== target.id && u.period_end < target.period_start)
    .sort((a, b) => (a.period_end < b.period_end ? 1 : -1))[0];
}

function GenerateForm({ uploads, preferredId }) {
  const navigate = useNavigate();
  const [targetId, setTargetId] = useState("");
  const [compareId, setCompareId] = useState("");
  const [extra, setExtra] = useState("");
  const [requestReview, setRequestReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // 방금 올린 파일이 있으면 그것을, 없으면 가장 최근 기간을 대상으로 잡는다
  useEffect(() => {
    if (uploads.length === 0) return;
    setTargetId((current) => String(preferredId ?? (current || uploads[0].id)));
  }, [uploads, preferredId]);

  const target = uploads.find((u) => String(u.id) === targetId);
  // 대상이 바뀌면 비교 기준 기본값을 직전 기간으로
  useEffect(() => {
    if (!target) return;
    const previous = previousOf(target, uploads);
    setCompareId(previous ? String(previous.id) : "");
  }, [targetId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (uploads.length === 0) return null;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/reports", {
        method: "POST",
        body: {
          upload_id: Number(targetId),
          compare_upload_id: compareId ? Number(compareId) : null,
          extra_request: extra.trim() || null,
          request_review: requestReview,
        },
      });
      navigate("/"); // 게시판에서 '생성 중' → 완료를 본다
    } catch (err) {
      setError(err.errors?.map((x) => x.reason.replace(/^Value error, /, "")).join(" ") || err.message);
      setBusy(false);
    }
  };

  const label = (u) => `${u.week_key} (${period(u)}) · ${u.row_count.toLocaleString()}건 · ${u.file_name}`;
  return (
    <form className="card card-pad section" onSubmit={submit}>
      <h2>2. 보고서 만들기</h2>
      <div className="form-grid">
        <label className="field">
          <span>대상 기간</span>
          <select value={targetId} onChange={(e) => setTargetId(e.target.value)}>
            {uploads.map((u) => <option key={u.id} value={u.id}>{label(u)}</option>)}
          </select>
        </label>
        <label className="field">
          <span>비교 기준 <em>(기본: 직전 기간)</em></span>
          <select value={compareId} onChange={(e) => setCompareId(e.target.value)}>
            <option value="">비교하지 않음</option>
            {uploads.filter((u) => String(u.id) !== targetId).map((u) => <option key={u.id} value={u.id}>{label(u)}</option>)}
          </select>
          <small className="muted">직전 기간이 아닌 주를 고르면 숫자와 그래프만 비교하고(참고용), 문의 급증 판정은 하지 않습니다.</small>
        </label>
      </div>
      <label className="field">
        <span>추가 요청 <em>(선택 · {extra.length}/{EXTRA_MAX}자)</em></span>
        <textarea
          rows={3}
          maxLength={EXTRA_MAX}
          value={extra}
          onChange={(e) => setExtra(e.target.value)}
          placeholder="예: 배송 지연 문의를 자세히 봐 주세요"
        />
      </label>
      <label className="check">
        <input type="checkbox" checked={requestReview} onChange={(e) => setRequestReview(e.target.checked)} />
        <span>팀장 검토 요청 <em className="muted">체크하면 자동 게시되지 않고 팀장 승인을 거칩니다</em></span>
      </label>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={busy || !targetId}>
          {busy ? "요청하는 중…" : "보고서 생성"}
        </button>
      </div>
    </form>
  );
}

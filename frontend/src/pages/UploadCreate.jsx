// 화면 2. 업로드·생성 — API-02(업로드), API-14(목록·비교 기준), API-04(생성 요청)
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client.js";
import Empty from "../components/Empty.jsx";
import { reportStatusLabel } from "../constants/status.js";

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
  const [showOlder, setShowOlder] = useState(false); // 같은 주의 이전 업로드도 목록에 보일지
  const [listLimit, setListLimit] = useState(8); // 올린 파일은 최근 8개만 먼저 보여 준다
  const [params] = useSearchParams();
  const resubmitId = params.get("resubmit");
  const [resubmit, setResubmit] = useState(null); // 다시 작성할 반려 보고서
  const [resubmitError, setResubmitError] = useState("");

  useEffect(() => {
    if (!resubmitId) return setResubmit(null);
    api(`/reports/${resubmitId}`)
      .then((r) => (r.status === "REJECTED" ? setResubmit(r) : setResubmitError("반려된 보고서만 다시 작성할 수 있습니다.")))
      .catch((e) => setResubmitError(e.message));
  }, [resubmitId]);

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
      setResult(await api("/uploads", { method: "POST", body, done: "파일을 저장했습니다." }));
      setFile(null);
      if (input.current) input.current.value = "";
      load();
    } catch (e) {
      setFailure({ message: e.message, errors: e.errors, truncated: e.truncated });
    }
    setBusy(false);
  };

  const { latest, older } = splitByWeek(uploads ?? []);
  const olderIds = new Set(older.map((u) => u.id));
  const listed = showOlder ? uploads ?? [] : latest;
  return (
    <section>
      <div className="page-head">
        <div>
          <h1>{resubmitId ? "보고서 다시 작성" : "새 보고서"}</h1>
          <p>상담기록 파일을 올리면 형식과 15개 열을 검사한 뒤 저장합니다.</p>
        </div>
      </div>

      {resubmitError && <p className="alert alert-error" role="alert">{resubmitError}</p>}
      {resubmit && (
        <div className="card card-pad resubmit-card">
          <h2>반려된 보고서 다시 작성 <span className="muted small">{resubmit.week_key?.slice(5)}{resubmit.week_versions > 1 ? ` · ${resubmit.version}차` : ""}</span></h2>
          <p className="resubmit-reason"><strong>반려 사유</strong> {resubmit.rejected_reason}</p>
          <ul className="muted small">
            <li>숫자가 틀렸거나 자료가 빠졌으면 고친 파일을 아래 1번에서 다시 올리고, 2번의 대상 기간을 새 파일로 고르십시오.</li>
            <li>요약 방향이 문제였다면 2번의 추가 요청을 고쳐 다시 만드십시오. 이전에 쓴 값을 채워 두었습니다.</li>
            <li>다시 만든 보고서는 새 보고서로 만들어지고, 위험도와 상관없이 팀장이 확인한 뒤 게시합니다. 원래 보고서는 반려 상태로 남습니다.</li>
          </ul>
          <Link className="small" to={`/reports/${resubmit.id}`}>반려된 보고서 보기</Link>
        </div>
      )}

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
              <div><dt>오류</dt><dd>{(result.summary?.error_rows ?? 0).toLocaleString()}행</dd></div>
              <div>
                <dt>기간 겹침</dt>
                <dd>{result.overlap_warning ? <span className="badge warn">겹침 있음</span> : <span className="badge ok">겹침 없음</span>}</dd>
              </div>
            </dl>
            {result.overlap_warning && (
              <p className="alert alert-warn">이 기간과 겹치는 업로드가 이미 있습니다. 같은 파일을 두 번 올린 것은 아닌지 확인하십시오.</p>
            )}
            {result.summary && <UploadSummary summary={result.summary} />}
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

      <GenerateForm uploads={uploads ?? []} preferredId={result?.id} resubmit={resubmit} />

      <div className="section">
        <div className="section-head">
          <h2>올린 파일<span className="count">{latest.length}</span></h2>
          {older.length > 0 && (
            <button type="button" className="link small" onClick={() => setShowOlder((v) => !v)} aria-expanded={showOlder}>
              {showOlder ? "이전 업로드 숨기기" : `이전 업로드 ${older.length}개 보기`}
            </button>
          )}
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
                {listed.slice(0, listLimit).map((u) => (
                  <tr key={u.id} className={olderIds.has(u.id) ? "sub-row" : ""}>
                    <td>
                      <strong>{u.week_key}</strong>
                      {olderIds.has(u.id) && <span className="tag">이전 업로드</span>}
                      {u.overlap_warning && !olderIds.has(u.id) && <span className="badge warn" style={{ marginLeft: 8 }}>기간 겹침</span>}
                    </td>
                    <td data-label="기간">{period(u)}</td>
                    <td data-label="파일">{u.file_name}</td>
                    <td data-label="행 수" className="num">{u.row_count.toLocaleString()}</td>
                    <td data-label="올린 날">{new Date(u.created_at).toLocaleDateString("ko-KR")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {listed.length > listLimit && (
              <div className="more-row">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setListLimit((n) => n + 16)}>
                  더 보기 ({listed.length - listLimit}개 남음)
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

// 업로드 확인 요약: 유형·채널별 건수만 보여 준다(개인정보·문의 원문은 서버가 보내지 않는다)
function UploadSummary({ summary }) {
  const block = (title, items) => (
    <div>
      <strong className="small">{title}</strong>
      <ul className="count-list">
        {items.map((i) => (
          <li key={i.name} className={i.count ? "" : "muted"}>
            <span>{i.name}</span>
            <span className="num">{i.count.toLocaleString()}건</span>
          </li>
        ))}
      </ul>
    </div>
  );
  return (
    <div className="upload-summary">
      {block("문의 유형별", summary.by_type)}
      {block("채널별", summary.by_channel)}
    </div>
  );
}

const monthLabel = (iso) => `${iso.slice(0, 4)}년 ${Number(iso.slice(5, 7))}월`;

// 업로드를 기간이 시작하는 달로 묶는다. 최근 달·최근 주부터(게시판의 달별 묶음과 같은 모양)
function byMonth(uploads) {
  const groups = new Map();
  [...uploads]
    .sort((a, b) => (a.period_start < b.period_start ? 1 : a.period_start > b.period_start ? -1 : b.id - a.id))
    .forEach((u) => {
      const key = u.period_start.slice(0, 7);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(u);
    });
  return [...groups.entries()].map(([key, items]) => ({ label: monthLabel(key), items }));
}

// 같은 주(week_key)를 여러 번 올렸으면 가장 나중 것(번호가 큰 것)과 이전 것으로 나눈다
function splitByWeek(uploads) {
  const newest = new Map();
  uploads.forEach((u) => {
    if (!newest.has(u.week_key) || newest.get(u.week_key).id < u.id) newest.set(u.week_key, u);
  });
  const latest = uploads.filter((u) => newest.get(u.week_key) === u);
  return { latest, older: uploads.filter((u) => newest.get(u.week_key) !== u) };
}

// 직전 기간: 대상보다 먼저 끝난 업로드 중 가장 최근 것
function previousOf(target, uploads) {
  return uploads
    .filter((u) => u.id !== target.id && u.period_end < target.period_start)
    .sort((a, b) => (a.period_end < b.period_end ? 1 : -1))[0];
}

function GenerateForm({ uploads, preferredId, resubmit }) {
  const navigate = useNavigate();
  const [allFiles, setAllFiles] = useState(false); // 같은 주의 이전 업로드도 고를지
  const [targetId, setTargetId] = useState("");
  const [compareId, setCompareId] = useState("");
  const [extra, setExtra] = useState("");
  const [requestReview, setRequestReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reportOf, setReportOf] = useState({}); // 업로드 번호 → 그 업로드로 만든 가장 최근 보고서

  // 이미 보고서가 있는 주를 목록에 표시한다("W21 · #51 반려"). 작성자는 본인 보고서만 받는다
  useEffect(() => {
    api("/reports?sort=created_desc")
      .then((data) => {
        const map = {};
        data.items.forEach((r) => {
          if (r.upload_id && !(map[r.upload_id]?.id > r.id)) map[r.upload_id] = r;
        });
        setReportOf(map);
      })
      .catch(() => setReportOf({}));
  }, [uploads.length]);

  // 대상 기간은 비워 두고 직접 고르게 한다(엉뚱한 주로 만드는 실수 방지).
  // 방금 올린 파일이 있으면 그것을, 다시 작성이면 원래 주를 미리 고른다
  useEffect(() => {
    if (uploads.length === 0) return;
    const original = resubmit && uploads.some((u) => u.id === resubmit.upload_id) ? resubmit.upload_id : null;
    setTargetId((current) => String(preferredId ?? (current || original || "")));
  }, [uploads, preferredId, resubmit]);

  // 다시 작성: 원래 대상 기간과 이전 추가 요청을 한 번 채우고 팀장 검토를 켠다
  // (서버도 다시 작성한 보고서는 늘 팀장 검토로 보낸다). 보고서와 파일 목록 중 늦게 온 쪽에 맞춰 한 번만 채운다
  const filled = useRef(null);
  useEffect(() => {
    if (!resubmit || uploads.length === 0 || filled.current === resubmit.id) return;
    filled.current = resubmit.id;
    if (!preferredId && uploads.some((u) => u.id === resubmit.upload_id)) setTargetId(String(resubmit.upload_id));
    setExtra(resubmit.extra_request ?? "");
    setRequestReview(true);
  }, [resubmit, uploads, preferredId]);

  const target = uploads.find((u) => String(u.id) === targetId);
  // 대상이 바뀌면 비교 기준 기본값을 직전 기간으로. 다시 작성의 원래 대상이면 이전 비교 기준을 쓴다
  useEffect(() => {
    if (!target) return setCompareId("");
    if (resubmit && target.id === resubmit.upload_id) {
      setCompareId(resubmit.compare_upload_id ? String(resubmit.compare_upload_id) : "");
      return;
    }
    const previous = previousOf(target, splitByWeek(uploads).latest); // 직전 주도 가장 나중 파일로
    setCompareId(previous ? String(previous.id) : "");
  }, [targetId, resubmit]); // eslint-disable-line react-hooks/exhaustive-deps

  if (uploads.length === 0) return null;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/reports", {
        method: "POST",
        done: "보고서 생성을 요청했습니다.",
        body: {
          upload_id: Number(targetId),
          compare_upload_id: compareId ? Number(compareId) : null,
          extra_request: extra.trim() || null,
          request_review: requestReview,
          resubmit_of: resubmit ? resubmit.id : null,
        },
      });
      navigate("/"); // 게시판에서 '생성 중' → 완료를 본다
    } catch (err) {
      setError(err.errors?.map((x) => x.reason.replace(/^Value error, /, "")).join(" ") || err.message);
      setBusy(false);
    }
  };

  // 같은 주에 여러 번 올렸으면 가장 나중 파일만 고르게 한다(화면 정리일 뿐, 서버는 이전 파일도 받는다).
  // 지금 고른 것, 다시 작성의 원래 파일, 방금 올린 파일은 이전 업로드여도 남긴다
  const keep = new Set([Number(targetId), Number(compareId), resubmit?.upload_id, preferredId].filter(Boolean));
  const { latest, older } = splitByWeek(uploads);
  const choices = allFiles ? uploads : [...latest, ...older.filter((u) => keep.has(u.id))];
  const hiddenCount = older.filter((u) => !keep.has(u.id)).length;
  const label = (u) => {
    const report = reportOf[u.id];
    const mark = report
      ? ` · ${report.week_versions > 1 ? `${report.version}차 ` : ""}${reportStatusLabel(report.status, report.track)}`
      : "";
    return `${u.week_key.slice(5)} (${period(u)}) · ${u.row_count.toLocaleString()}건 · ${u.file_name}${mark}`;
  };
  const options = (list) =>
    byMonth(list).map((g) => (
      <optgroup key={g.label} label={g.label}>
        {g.items.map((u) => <option key={u.id} value={u.id}>{label(u)}</option>)}
      </optgroup>
    ));
  return (
    <form className="card card-pad section" onSubmit={submit}>
      <h2>2. 보고서 만들기</h2>
      <div className="form-grid">
        <label className="field">
          <span>대상 기간</span>
          <select value={targetId} onChange={(e) => setTargetId(e.target.value)} required>
            <option value="">대상 기간을 고르십시오</option>
            {options(choices)}
          </select>
          <small className="muted">
            이미 보고서가 있는 주에는 상태가 붙습니다. 같은 주는 가장 나중에 올린 파일만 보입니다.
            {hiddenCount > 0 && (
              <>
                {" "}
                <button type="button" className="link" onClick={() => setAllFiles((v) => !v)}>
                  {allFiles ? "이전 업로드 숨기기" : `이전 업로드 ${hiddenCount}개 보기`}
                </button>
              </>
            )}
          </small>
        </label>
        <label className="field">
          <span>비교 기준 <em>(기본: 직전 기간)</em></span>
          <select value={compareId} onChange={(e) => setCompareId(e.target.value)} disabled={!target}>
            <option value="">{target ? "비교하지 않음" : "대상 기간을 먼저 고르십시오"}</option>
            {options(choices.filter((u) => String(u.id) !== targetId))}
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
        <input
          type="checkbox"
          checked={requestReview || Boolean(resubmit)}
          disabled={Boolean(resubmit)}
          onChange={(e) => setRequestReview(e.target.checked)}
        />
        <span>
          팀장 검토 요청{" "}
          <em className="muted">
            {resubmit ? "다시 작성한 보고서는 늘 팀장이 확인합니다" : "체크하면 자동 게시되지 않고 팀장 승인을 거칩니다"}
          </em>
        </span>
      </label>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={busy || !targetId}>
          {busy ? "요청하는 중…" : resubmit ? "다시 작성해 생성" : "보고서 생성"}
        </button>
      </div>
    </form>
  );
}

// 화면 3 전달 이력(검토자) — API-15 조회, API-10 재전달. 받는 주소는 서버가 허용 목록에서 정한다.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";
import { RECIPIENT_GROUPS } from "../constants/status.js";
import { canRedeliver, redeliverHint } from "../utils/redeliver.js";

const time = (iso) => new Date(iso).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });

export default function DeliveryTable({ reportId, status, onChanged }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setRows((await api(`/reports/${reportId}/deliveries`)).items);
    } catch (e) {
      setError(e.message);
    }
  }, [reportId]);
  useEffect(() => {
    load();
  }, [load, status]);

  const redeliver = async () => {
    setBusy(true);
    setError("");
    try {
      const { queued } = await api(`/reports/${reportId}/deliveries`, { method: "POST", done: "재전달을 요청했습니다." });
      setNotice(queued > 0 ? `${queued}명에게 다시 보내는 중입니다.` : "다시 보낼 대상이 없습니다.");
      setTimeout(async () => {
        await load();
        await onChanged?.();
      }, 1500);
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };

  const failed = rows?.filter((r) => r.status === "FAILED").length ?? 0;
  return (
    <div className="card card-pad section">
      <div className="section-head">
        <h2>전달 이력<span className="count">{rows?.length ?? 0}</span></h2>
        <button type="button" className="btn btn-sm" onClick={redeliver} disabled={busy || !canRedeliver(status)} title={redeliverHint(status) || undefined}>
          받지 못한 수신자에게 재전달
        </button>
      </div>
      {redeliverHint(status) && <p className="muted" role="status">{redeliverHint(status)}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {status === "DELIVERY_FAILED" && failed > 0 && <p className="alert alert-warn">메일 발송에 실패한 기록이 있습니다. 재전달을 눌러 다시 보내십시오.</p>}
      {!rows ? (
        <p className="muted">불러오는 중…</p>
      ) : rows.length === 0 ? (
        <p className="muted">아직 보낸 메일이 없습니다.</p>
      ) : (
        <div className="table-wrap bordered">
          <table className="table">
            <thead><tr><th>수신자</th><th>그룹</th><th>결과</th><th>시각</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><strong>{r.name ?? "–"}</strong><div className="muted small">{r.email}</div></td>
                  <td data-label="그룹">{RECIPIENT_GROUPS[r.recipient_group] ?? "–"}</td>
                  <td data-label="결과">
                    <span className={`badge ${r.status === "SENT" ? "ok" : "bad"}`}>{r.status === "SENT" ? "성공" : "실패"}</span>
                    {r.error && <div className="muted small">{r.error}</div>}
                  </td>
                  <td data-label="시각">{time(r.sent_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// 화면 3 열람 현황(검토자) — API-23 조회, API-24 미열람 재알림
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";
import { RECIPIENT_GROUPS } from "../constants/status.js";
import { MOCK_RESEND_HINT, canRemind } from "../utils/redeliver.js";

const time = (iso) => new Date(iso).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });

export default function ReadStatus({ reportId, mockText }) {
  const blocked = !canRemind({ mockText });
  const [groups, setGroups] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setGroups((await api(`/reports/${reportId}/reads`)).groups);
    } catch (e) {
      setError(e.message);
    }
  }, [reportId]);
  useEffect(() => {
    load();
  }, [load]);

  const remind = async () => {
    setBusy(true);
    setError("");
    try {
      const { queued } = await api(`/reports/${reportId}/remind`, { method: "POST", done: "다시 알림을 요청했습니다." });
      setNotice(queued > 0 ? `읽지 않은 ${queued}명에게 다시 알렸습니다.` : "다시 알릴 대상이 없습니다.");
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };

  const unread = groups?.reduce((sum, g) => sum + (g.total - g.read_count), 0) ?? 0;
  return (
    <div className="card card-pad section">
      <div className="section-head">
        <h2>열람 현황</h2>
        <button type="button" className="btn btn-sm" onClick={remind} disabled={busy || unread === 0 || blocked} title={blocked ? MOCK_RESEND_HINT : undefined}>
          미열람 재알림{unread > 0 ? ` (${unread}명)` : ""}
        </button>
      </div>
      {blocked && <p className="muted" role="status">{MOCK_RESEND_HINT}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {!groups ? (
        <p className="muted">불러오는 중…</p>
      ) : (
        <div className="read-groups">
          {groups.map((g) => (
            <div key={g.recipient_group} className="read-group">
              <div className="read-head">
                <strong>{RECIPIENT_GROUPS[g.recipient_group]}</strong>
                <span className={g.total > 0 && g.read_count === g.total ? "ok-text" : "muted"}>{g.read_count}/{g.total}</span>
              </div>
              <div className="meter" role="img" aria-label={`${g.total}명 중 ${g.read_count}명 읽음`}>
                <span style={{ width: g.total ? `${(g.read_count / g.total) * 100}%` : 0 }} />
              </div>
              <ul>
                {g.members.length === 0 && <li className="muted small">대상 계정이 없습니다</li>}
                {g.members.map((m, i) => (
                  <li key={i}>
                    <span>{m.name ?? "–"}</span>
                    <span className={m.is_read ? "muted small" : "badge plain warn"}>{m.is_read ? time(m.first_read_at) : "미열람"}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

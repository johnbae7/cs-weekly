// 화면 7. 열람 승인(사용자 관리) — API-18, 19, 20, 21. 검토자 전용.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";
import Dialog from "../components/Dialog.jsx";
import Empty from "../components/Empty.jsx";
import { RECIPIENT_GROUPS, ROLES, USER_STATUS } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";

// 상태별로 할 수 있는 조치 (docs/prd.md 4.1). 서버가 다시 검사한다.
const ACTIONS = {
  ACTIVE: [["DISABLED", "비활성화"], ["SUSPENDED", "중지"], ["DELETED", "삭제"]],
  DISABLED: [["ACTIVE", "활성화"], ["DELETED", "삭제"]],
  SUSPENDED: [["ACTIVE", "복구"], ["DELETED", "삭제"]],
};
const BADGE = { ACTIVE: "ok", DISABLED: "warn", SUSPENDED: "bad", REJECTED: "bad" };
const FILTERS = [["", "전체"], ["ACTIVE", "활성"], ["DISABLED", "열람 비활성"], ["SUSPENDED", "중지"], ["REJECTED", "거절"], ["DELETED", "삭제"]];

const day = (iso) => new Date(iso).toLocaleDateString("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit" });

export default function AdminUsers() {
  const myId = useAuthStore((s) => s.userId);
  const [users, setUsers] = useState(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);
  const [toDelete, setToDelete] = useState(null);
  const [toEdit, setToEdit] = useState(null); // 역할·수신 그룹을 바꿀 계정

  const load = useCallback(async () => {
    try {
      setUsers((await api("/admin/users")).items);
    } catch (e) {
      setError(e.message);
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const run = async (id, call) => {
    setBusyId(id);
    setError("");
    try {
      await call();
    } catch (e) {
      setError(e.message);
    }
    await load();
    setBusyId(null);
  };
  const changeStatus = (user, status) =>
    run(user.id, () => api(`/admin/users/${user.id}/status`, { method: "PATCH", body: { status } }));

  if (!users) return error ? <p className="alert alert-error" role="alert">{error}</p> : <p className="muted">불러오는 중…</p>;
  const pending = users.filter((u) => u.status === "PENDING");
  const rest = users.filter((u) => u.status !== "PENDING");
  const shown = rest.filter((u) => !filter || u.status === filter);
  const countOf = (status) => (status ? rest.filter((u) => u.status === status).length : rest.length);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>열람 승인</h1>
          <p>가입한 계정의 역할과 수신 그룹을 정해 열람을 승인하고, 계정 상태를 관리합니다.</p>
        </div>
      </div>
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      <div className="section-head">
        <h2>승인 대기<span className="count">{pending.length}</span></h2>
      </div>
      {pending.length === 0 ? (
        <Empty title="승인을 기다리는 계정이 없습니다" />
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr><th>사용자</th><th>소속</th><th>가입일</th><th>역할 · 수신 그룹</th><th className="actions-cell">처리</th></tr>
            </thead>
            <tbody>
              {pending.map((u) => <PendingRow key={u.id} user={u} busy={busyId === u.id} run={run} />)}
            </tbody>
          </table>
        </div>
      )}

      <div className="section">
        <div className="section-head">
          <h2>사용자<span className="count">{rest.length}</span></h2>
          <div className="tabs" role="group" aria-label="상태 필터">
            {FILTERS.filter(([s]) => !s || countOf(s) > 0).map(([status, label]) => (
              <button key={status} type="button" className="tab" aria-pressed={filter === status} onClick={() => setFilter(status)}>
                {label} {countOf(status)}
              </button>
            ))}
          </div>
        </div>
        {shown.length === 0 ? (
          <Empty title="해당하는 사용자가 없습니다" />
        ) : (
          <div className="card table-wrap">
            <table className="table">
              <thead>
                <tr><th>사용자</th><th>소속</th><th>역할</th><th>상태</th><th className="actions-cell">관리</th></tr>
              </thead>
              <tbody>
                {shown.map((u) => {
                  const deleted = u.status === "DELETED";
                  return (
                    <tr key={u.id}>
                      <td>
                        <UserCell name={deleted ? "삭제된 사용자" : u.name} sub={deleted ? "" : u.email} me={u.id === myId} />
                      </td>
                      <td data-label="소속">{u.department || "–"}</td>
                      <td data-label="역할">
                        {u.role ? ROLES[u.role] : "–"}
                        {u.recipient_group && <span className="muted"> · {RECIPIENT_GROUPS[u.recipient_group]}</span>}
                      </td>
                      <td data-label="상태"><span className={`badge ${BADGE[u.status] ?? ""}`}>{USER_STATUS[u.status]}</span></td>
                      <td className="actions-cell">
                        <span className="row-actions">
                          {u.status === "ACTIVE" && (
                            <button type="button" className="btn btn-sm btn-ghost" disabled={busyId === u.id} onClick={() => setToEdit(u)}>
                              역할 변경
                            </button>
                          )}
                          {(ACTIONS[u.status] ?? []).map(([status, label]) => (
                            <button
                              key={status}
                              type="button"
                              className={`btn btn-sm btn-ghost ${status === "DELETED" ? "danger" : ""}`}
                              disabled={busyId === u.id}
                              onClick={() => (status === "DELETED" ? setToDelete(u) : changeStatus(u, status))}
                            >
                              {label}
                            </button>
                          ))}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {toDelete && (
        <Dialog
          title="계정을 삭제할까요?"
          confirmLabel="삭제"
          danger
          onClose={() => setToDelete(null)}
          onConfirm={() => {
            const user = toDelete;
            setToDelete(null);
            changeStatus(user, "DELETED");
          }}
        >
          <p>
            <strong>{toDelete.name}</strong> ({toDelete.email}) 계정을 삭제합니다. 되돌릴 수 없고, 이 주소로는 메일이 가지 않습니다.
            열람 기록과 조치 기록은 남습니다.
          </p>
        </Dialog>
      )}
      {toEdit && (
        <RoleDialog
          user={toEdit}
          onClose={() => setToEdit(null)}
          onSave={(role, group) => {
            const user = toEdit;
            setToEdit(null);
            run(user.id, () =>
              api(`/admin/users/${user.id}/role`, {
                method: "PATCH",
                body: { role, recipient_group: role === "recipient" ? group : null },
              }),
            );
          }}
        />
      )}
    </section>
  );
}

// 열람 승인된 계정의 역할·수신 그룹 변경(승인 때 잘못 골랐거나 담당이 바뀐 경우)
function RoleDialog({ user, onClose, onSave }) {
  const [role, setRole] = useState(user.role ?? "recipient");
  const [group, setGroup] = useState(user.recipient_group ?? "cs");
  return (
    <Dialog title="역할 변경" confirmLabel="변경" onClose={onClose} onConfirm={() => onSave(role, group)}>
      <p>
        <strong>{user.name}</strong> ({user.email}) 계정의 역할을 바꿉니다. 바꾸면 바로 적용됩니다.
      </p>
      <label className="field">
        <span>역할</span>
        <select value={role} onChange={(e) => setRole(e.target.value)}>
          {Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      {role === "recipient" && (
        <label className="field">
          <span>수신 그룹(팀)</span>
          <select value={group} onChange={(e) => setGroup(e.target.value)}>
            {Object.entries(RECIPIENT_GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      )}
      <p className="muted small">
        작성자는 파일을 올리고 보고서를 만듭니다. 검토자(팀장)는 승인과 계정 관리를 합니다. 수신자는 자기 그룹에 게시된 보고서를 봅니다.
        수신자가 아니게 되면 이 주소로 가던 알림 메일도 멈춥니다.
      </p>
    </Dialog>
  );
}

function UserCell({ name, sub, me }) {
  return (
    <div className="cell-user">
      <span className="avatar" aria-hidden="true">{(name ?? "?").slice(0, 1)}</span>
      <div>
        <div className="name">
          {name}
          {me && <span className="tag">나</span>}
        </div>
        {sub && <div className="sub">{sub}</div>}
      </div>
    </div>
  );
}

function PendingRow({ user, busy, run }) {
  // 역할은 기본값 없이 직접 고르게 한다(무심코 '수신자'로 승인되지 않게)
  const [role, setRole] = useState("");
  const [group, setGroup] = useState("cs");
  const approve = () =>
    run(user.id, () =>
      api(`/admin/users/${user.id}/approve`, {
        method: "POST",
        body: { role, recipient_group: role === "recipient" ? group : null },
      }),
    );
  const reject = () => run(user.id, () => api(`/admin/users/${user.id}/reject`, { method: "POST" }));

  return (
    <tr>
      <td><UserCell name={user.name} sub={user.email} /></td>
      <td data-label="소속">{user.department || "–"}</td>
      <td data-label="가입일">{day(user.created_at)}</td>
      <td>
        <span className="row-actions" style={{ justifyContent: "flex-start" }}>
          <select className="select-sm" aria-label={`${user.name} 역할`} value={role} onChange={(e) => setRole(e.target.value)} disabled={busy}>
            <option value="">역할 선택</option>
            {Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          {role === "recipient" && (
            <select className="select-sm" aria-label={`${user.name} 수신 그룹`} value={group} onChange={(e) => setGroup(e.target.value)} disabled={busy}>
              {Object.entries(RECIPIENT_GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          )}
        </span>
      </td>
      <td className="actions-cell">
        <span className="row-actions">
          <button type="button" className="btn btn-sm btn-primary" onClick={approve} disabled={busy || !role} title={role ? "" : "역할을 먼저 고르십시오"}>승인</button>
          <button type="button" className="btn btn-sm" onClick={reject} disabled={busy}>거절</button>
        </span>
      </td>
    </tr>
  );
}

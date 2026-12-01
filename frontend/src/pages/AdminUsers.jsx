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
  const [recipientsKey, setRecipientsKey] = useState(0); // 값이 바뀌면 수신자 목록을 다시 불러온다

  const load = useCallback(async () => {
    try {
      // 평소 목록에는 삭제된 계정이 없다. '삭제' 탭에서 볼 수 있게 따로 불러와 붙인다
      const [live, gone] = await Promise.all([api("/admin/users"), api("/admin/users?status=DELETED")]);
      setUsers([...live.items, ...gone.items]);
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
    setRecipientsKey((k) => k + 1); // 승인·상태 변경으로 수신자 목록이 바뀔 수 있다
    setBusyId(null);
  };
  const changeStatus = (user, status) =>
    run(user.id, () => api(`/admin/users/${user.id}/status`, { method: "PATCH", body: { status } }));

  if (!users) return error ? <p className="alert alert-error" role="alert">{error}</p> : <p className="muted">불러오는 중…</p>;
  const pending = users.filter((u) => u.status === "PENDING");
  const rest = users.filter((u) => u.status !== "PENDING");
  // '전체'에는 삭제된 계정을 넣지 않는다(이름·이메일이 지워진 빈 행이다). '삭제' 탭에서만 본다
  const alive = rest.filter((u) => u.status !== "DELETED");
  const shown = filter ? rest.filter((u) => u.status === filter) : alive;
  const countOf = (status) => (status ? rest.filter((u) => u.status === status).length : alive.length);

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
          <h2>사용자<span className="count">{alive.length}</span></h2>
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
                              역할·소속 변경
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

      <RecipientList key={recipientsKey} />
      <datalist id="department-list">
        {["CS팀", "상품·물류", "경영진"].map((d) => <option key={d} value={d} />)}
      </datalist>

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
          onSave={(role, group, department) => {
            const user = toEdit;
            setToEdit(null);
            run(user.id, async () => {
              await api(`/admin/users/${user.id}/role`, {
                method: "PATCH",
                body: { role, recipient_group: role === "recipient" ? group : null, department },
              });
            });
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
  const [department, setDepartment] = useState(user.department ?? "");
  return (
    <Dialog title="역할·소속 변경" confirmLabel="변경" onClose={onClose} onConfirm={() => onSave(role, group, department)}>
      <p>
        <strong>{user.name}</strong> ({user.email}) 계정의 역할과 소속을 바꿉니다. 바꾸면 바로 적용됩니다.
      </p>
      <label className="field">
        <span>소속 <em>(화면에 표시되는 팀 이름)</em></span>
        <input value={department} onChange={(e) => setDepartment(e.target.value)} maxLength={50} placeholder="예: CS팀" list="department-list" />
      </label>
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
        수신자로 정하면 아래 ‘메일 수신자 목록’에 자동으로 들어가고, 수신자가 아니게 되면 알림 메일이 멈춥니다.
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


// 메일 수신자 목록(API-11). 게시 알림은 이 목록에서 '발송'으로 켜진 주소로만 간다.
// 수신자로 승인하면 자동으로 들어온다. 계정이 없는 주소(공용 메일함 등)는 여기서 직접 넣는다.
function RecipientList() {
  const [rows, setRows] = useState(null);
  const [draft, setDraft] = useState({ recipient_group: "cs", name: "", email: "" });
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api("/recipients").then((d) => setRows(d.items)).catch((e) => setError(e.message));
  }, []);

  const change = (email, patch) => {
    setRows((list) => list.map((r) => (r.email === email ? { ...r, ...patch } : r)));
    setDirty(true);
    setSaved(false);
  };
  const add = (e) => {
    e.preventDefault();
    const email = draft.email.trim().toLowerCase();
    if (!draft.name.trim() || !email) return;
    if (rows.some((r) => r.email === email)) return setError("이미 목록에 있는 이메일입니다. 아래 표에서 고치십시오.");
    setRows((list) => [...list, { ...draft, name: draft.name.trim(), email, active: true, id: `new-${email}` }]);
    setDraft({ recipient_group: draft.recipient_group, name: "", email: "" });
    setDirty(true);
    setSaved(false);
    setError("");
  };
  const save = async () => {
    setBusy(true);
    setError("");
    try {
      const items = rows.map(({ recipient_group, name, email, active }) => ({ recipient_group, name, email, active }));
      setRows((await api("/recipients", { method: "PUT", body: { items } })).items);
      setDirty(false);
      setSaved(true);
    } catch (e) {
      setError(e.errors?.map((x) => x.reason.replace(/^Value error, /, "")).join(" ") || e.message);
    }
    setBusy(false);
  };

  return (
    <div className="section">
      <div className="section-head">
        <h2>메일 수신자 목록{rows && <span className="count">{rows.filter((r) => r.active).length}</span>}</h2>
        <button type="button" className="btn btn-sm btn-primary" onClick={save} disabled={!dirty || busy}>
          {busy ? "저장하는 중…" : "변경 저장"}
        </button>
      </div>
      <p className="muted small" style={{ marginTop: 0 }}>
        보고서 게시 알림은 여기서 ‘발송’이 켜진 주소로만 갑니다. 자동 게시는 CS팀과 상품·물류, 승인 후 게시는 경영진까지 받습니다.
        수신자로 승인한 계정은 자동으로 들어옵니다. 담당자가 바뀌면 이전 주소의 발송을 끄고 새 주소를 넣으십시오.
        열람 확인(누가 읽었는지)은 같은 이메일로 가입해 수신자로 승인된 계정만 집계됩니다.
      </p>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {saved && !dirty && <p className="alert alert-ok" role="status">저장했습니다.</p>}
      {!rows ? (
        <p className="muted">불러오는 중…</p>
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr><th>수신 그룹(팀)</th><th>이름</th><th>이메일</th><th>발송</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.email} className={r.active ? "" : "muted"}>
                  <td data-label="수신 그룹">
                    <select className="select-sm" aria-label={`${r.email} 수신 그룹`} value={r.recipient_group} onChange={(e) => change(r.email, { recipient_group: e.target.value })}>
                      {Object.entries(RECIPIENT_GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select>
                  </td>
                  <td data-label="이름">
                    <input className="input-sm" aria-label={`${r.email} 이름`} value={r.name} maxLength={50} onChange={(e) => change(r.email, { name: e.target.value })} />
                  </td>
                  <td data-label="이메일">{r.email}</td>
                  <td data-label="발송">
                    <label className="check">
                      <input type="checkbox" checked={r.active} onChange={(e) => change(r.email, { active: e.target.checked })} />
                      <span>{r.active ? "발송" : "발송 안 함"}</span>
                    </label>
                  </td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={4} className="muted">수신자가 없습니다.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      <form className="card card-pad" style={{ marginTop: 12 }} onSubmit={add}>
        <strong className="small">수신자 추가</strong>
        <div className="form-grid">
          <label className="field">
            <span>수신 그룹(팀)</span>
            <select value={draft.recipient_group} onChange={(e) => setDraft({ ...draft, recipient_group: e.target.value })}>
              {Object.entries(RECIPIENT_GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label className="field">
            <span>이름</span>
            <input value={draft.name} maxLength={50} onChange={(e) => setDraft({ ...draft, name: e.target.value })} required />
          </label>
          <label className="field">
            <span>이메일</span>
            <input type="email" value={draft.email} maxLength={254} onChange={(e) => setDraft({ ...draft, email: e.target.value })} placeholder="name@example.com" required />
          </label>
        </div>
        <div className="actions">
          <button type="submit" className="btn btn-sm">목록에 추가</button>
          <span className="muted small">추가한 뒤 위의 ‘변경 저장’을 눌러야 반영됩니다.</span>
        </div>
      </form>
    </div>
  );
}

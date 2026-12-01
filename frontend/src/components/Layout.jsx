import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { ROLES } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";
import Brand from "./Brand.jsx";
import Dialog from "./Dialog.jsx";

// 공통 상단 메뉴: 게시판, 새 보고서, 열람 승인(검토자), 사용자 이름, 탈퇴, 로그아웃.
// 메뉴 숨김은 편의 기능이고 권한 검사는 백엔드가 한다.
export default function Layout({ children }) {
  const { name, role, status, logout } = useAuthStore();
  const navigate = useNavigate();
  const [withdrawOpen, setWithdrawOpen] = useState(false);
  const approved = status === "ACTIVE";

  const signOut = () => {
    // 먼저 이동하고 로그인 정보를 지운다(반대로 하면 보호 화면이 next를 붙여 /login으로 보낸다)
    navigate("/login", { replace: true });
    logout();
  };

  return (
    <div className="app">
      <header className="topbar">
        <Brand />
        <nav className="menu" aria-label="주 메뉴">
          {approved && <NavLink to="/" end>게시판</NavLink>}
          {approved && role === "uploader" && <NavLink to="/upload">새 보고서</NavLink>}
          {approved && role !== "uploader" && <NavLink to="/issues">이슈·추이</NavLink>}
          {approved && <NavLink to="/compare/weeks">주 비교</NavLink>}
          {approved && <NavLink to="/compare/months">월 비교</NavLink>}
          {approved && role === "reviewer" && <NavLink to="/admin/users">열람 승인</NavLink>}
          <NavLink to="/help">사용 방법</NavLink>
        </nav>
        <div className="account">
          <span className="who">
            <span className="avatar" aria-hidden="true">{(name ?? "?").slice(0, 1)}</span>
            <span className="who-text">
              <div className="who-name">{name}</div>
              <div className="who-role">{role ? ROLES[role] : "열람 승인 전"}</div>
            </span>
          </span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={signOut}>
            로그아웃
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWithdrawOpen(true)}>
            탈퇴
          </button>
        </div>
      </header>
      <main className="page">{children}</main>
      {withdrawOpen && <WithdrawDialog onClose={() => setWithdrawOpen(false)} onDone={signOut} />}
    </div>
  );
}

function WithdrawDialog({ onClose, onDone }) {
  const hasPassword = useAuthStore((s) => s.hasPassword);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      // API-28: 비밀번호가 있는 계정은 현재 비밀번호를, Google 계정은 방금 로그인했는지를 서버가 확인한다
      await api("/auth/me", { method: "DELETE", body: { password }, redirectOn401: false });
      onDone();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <Dialog title="탈퇴" confirmLabel="탈퇴" danger busy={busy} onConfirm={submit} onClose={onClose}>
      <p>탈퇴하면 이 계정으로 다시 로그인할 수 없고 되돌릴 수 없습니다. 열람 기록과 조치 기록은 남습니다.</p>
      {hasPassword ? (
        <label className="field">
          <span>현재 비밀번호</span>
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required autoFocus />
        </label>
      ) : (
        <p className="muted small">Google 계정으로 로그인한 경우 로그인한 지 10분 안에만 탈퇴할 수 있습니다. 지났다면 다시 로그인해 주십시오.</p>
      )}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
    </Dialog>
  );
}

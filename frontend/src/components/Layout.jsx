import { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { passwordChecks } from "../constants/password.js";
import { ROLES } from "../constants/status.js";
import { useAuthStore } from "../store/authStore.js";
import Brand from "./Brand.jsx";
import Dialog from "./Dialog.jsx";

// 기간 비교 화면(주간·월간)을 묶는 메뉴 이름. 화면 머리의 표시와 같게 쓴다
export const COMPARE_GROUP = "기간 분석";

// 공통 사이드바: 업무(CS보고게시판, 새 보고서, 이슈·추이), 기간 분석(주간·월간 비교 분석),
// 관리(열람 승인), 도움말, 아래에 사용자 이름과 비밀번호 변경·로그아웃·탈퇴.
// 휴대폰에서는 위쪽 [메뉴] 버튼으로 연다. 메뉴 숨김은 편의 기능이고 권한 검사는 백엔드가 한다.
export default function Layout({ children }) {
  const { name, role, status, logout } = useAuthStore();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const [withdrawOpen, setWithdrawOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const hasPassword = useAuthStore((s) => s.hasPassword);
  const approved = status === "ACTIVE";

  const leave = () => {
    // 먼저 이동하고 로그인 정보를 지운다(반대로 하면 보호 화면이 next를 붙여 /login으로 보낸다)
    navigate("/login", { replace: true });
    logout();
  };
  const signOut = () => {
    // 서버에서 이 계정의 토큰을 무효로 만든다. 실패해도(이미 만료 등) 화면에서는 로그아웃한다
    api("/auth/logout", { method: "POST", redirectOn401: false }).catch(() => {});
    leave();
  };

  const close = () => setMenuOpen(false);

  // 휴대폰에서 메뉴가 열려 있으면 Esc로 닫는다
  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKey = (e) => e.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  return (
    <div className={`app app-shell${menuOpen ? " menu-open" : ""}`}>
      {/* 휴대폰: 위쪽 줄에 이름과 메뉴 버튼만 두고, 사이드바는 버튼을 눌러 연다 */}
      <header className="mobilebar">
        <Brand />
        <button
          type="button"
          className="btn btn-ghost btn-sm menu-toggle"
          aria-expanded={menuOpen}
          aria-controls="sidebar"
          onClick={() => setMenuOpen((v) => !v)}
        >
          {menuOpen ? "닫기" : "메뉴"}
        </button>
      </header>

      <aside id="sidebar" className="sidebar">
        <div className="sidebar-brand"><Brand /></div>
        <nav className="side-nav" aria-label="주 메뉴" onClick={(e) => e.target.closest("a") && close()}>
          {approved && (
            <div className="nav-group">
              <div className="nav-label">업무</div>
              <NavLink to="/" end>CS보고게시판</NavLink>
              {role === "uploader" && <NavLink to="/upload">새 보고서</NavLink>}
              {role !== "uploader" && <NavLink to="/issues">이슈·추이</NavLink>}
            </div>
          )}
          {approved && (
            <div className="nav-group">
              <div className="nav-label">{COMPARE_GROUP}</div>
              <NavLink to="/compare/weeks">주간 비교 분석</NavLink>
              <NavLink to="/compare/months">월간 비교 분석</NavLink>
            </div>
          )}
          {approved && role === "reviewer" && (
            <div className="nav-group">
              <div className="nav-label">관리</div>
              <NavLink to="/admin/users">열람 승인</NavLink>
            </div>
          )}
          <div className="nav-group">
            <div className="nav-label">도움말</div>
            <NavLink to="/help">사용 방법</NavLink>
          </div>
        </nav>
        <div className="side-account">
          <span className="who">
            <span className="avatar" aria-hidden="true">{(name ?? "?").slice(0, 1)}</span>
            <span className="who-text">
              <div className="who-name">{name}</div>
              <div className="who-role">{role ? ROLES[role] : "열람 승인 전"}</div>
            </span>
          </span>
          <div className="side-actions">
            {hasPassword && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => { close(); setPasswordOpen(true); }}>
                비밀번호 변경
              </button>
            )}
            <button type="button" className="btn btn-ghost btn-sm" onClick={signOut}>
              로그아웃
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { close(); setWithdrawOpen(true); }}>
              탈퇴
            </button>
          </div>
        </div>
      </aside>
      {menuOpen && <div className="scrim" aria-hidden="true" onClick={close} />}

      <main className="page">{children}</main>
      {withdrawOpen && <WithdrawDialog onClose={() => setWithdrawOpen(false)} onDone={leave} />}
      {passwordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />}
    </div>
  );
}

function PasswordDialog({ onClose }) {
  const login = useAuthStore((s) => s.login);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const checks = passwordChecks(next);

  const submit = async () => {
    if (checks.some((c) => !c.ok)) return setError("비밀번호 규칙을 확인하십시오.");
    if (next !== confirm) return setError("새 비밀번호 확인이 일치하지 않습니다.");
    setBusy(true);
    setError("");
    try {
      // 바꾸면 이전 토큰은 모두 무효가 되고 새 토큰을 받는다(다른 기기는 다시 로그인해야 한다)
      const data = await api("/auth/password", {
        method: "POST",
        body: { current_password: current, new_password: next },
        redirectOn401: false,
      });
      login(data);
      onClose();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <Dialog title="비밀번호 변경" confirmLabel="변경" busy={busy} onConfirm={submit} onClose={onClose}>
      <p className="muted small">바꾸면 다른 기기에서는 다시 로그인해야 합니다.</p>
      <label className="field">
        <span>현재 비밀번호</span>
        <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoFocus />
      </label>
      <label className="field">
        <span>새 비밀번호</span>
        <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
      </label>
      <ul className="checklist">
        {checks.map((c) => (
          <li key={c.label} className={c.ok ? "ok" : ""}>
            {c.label}
            <span className="sr-only">{c.ok ? " 충족" : " 미충족"}</span>
          </li>
        ))}
      </ul>
      <label className="field">
        <span>새 비밀번호 확인</span>
        <input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
      </label>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
    </Dialog>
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

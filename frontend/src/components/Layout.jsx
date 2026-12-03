import { useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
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
  const [accountOpen, setAccountOpen] = useState(false);
  const [withdrawOpen, setWithdrawOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const hasPassword = useAuthStore((s) => s.hasPassword);
  const approved = status === "ACTIVE";

  const leave = (to = "/login") => {
    // 이동을 먼저 끝낸 뒤 로그인 정보를 지운다. 둘이 한 번에 처리되면 보호 화면이 토큰이 없다고 보고
    // /login(안내 없음)으로 다시 보내 '탈퇴가 처리되었습니다' 같은 안내가 사라진다
    flushSync(() => navigate(to, { replace: true }));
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
            <NavGroup id="work" label="업무" paths={["/", "/upload", "/issues", "/reports"]}>
              <NavLink to="/" end>CS보고게시판</NavLink>
              {role === "uploader" && <NavLink to="/upload">새 보고서</NavLink>}
              {role !== "uploader" && <NavLink to="/issues">이슈·추이</NavLink>}
            </NavGroup>
          )}
          {approved && (
            <NavGroup id="compare" label={COMPARE_GROUP} paths={["/compare"]}>
              <NavLink to="/compare/weeks">주간 비교 분석</NavLink>
              <NavLink to="/compare/months">월간 비교 분석</NavLink>
            </NavGroup>
          )}
          {approved && role === "reviewer" && (
            <NavGroup id="admin" label="관리" paths={["/admin"]}>
              <NavLink to="/admin/users">열람 승인</NavLink>
            </NavGroup>
          )}
          <NavGroup id="help" label="도움말" paths={["/help"]}>
            <NavLink to="/help">사용 방법</NavLink>
          </NavGroup>
        </nav>
        <div className="side-account">
          {accountOpen && (
            <div id="account-actions" className="account-actions">
              {hasPassword && (
                <button type="button" onClick={() => { close(); setAccountOpen(false); setPasswordOpen(true); }}>
                  비밀번호 변경
                </button>
              )}
              <button type="button" onClick={signOut}>로그아웃</button>
              <button type="button" className="danger" onClick={() => { close(); setAccountOpen(false); setWithdrawOpen(true); }}>
                탈퇴
              </button>
            </div>
          )}
          <button
            type="button"
            className="who who-toggle"
            aria-expanded={accountOpen}
            aria-controls="account-actions"
            onClick={() => setAccountOpen((v) => !v)}
          >
            <span className="avatar" aria-hidden="true">{(name ?? "?").slice(0, 1)}</span>
            <span className="who-text">
              <span className="who-name">{name}</span>
              <span className="who-role">{role ? ROLES[role] : "열람 승인 전"}</span>
            </span>
            <span className={`chevron${accountOpen ? " open" : ""}`} aria-hidden="true" />
            <span className="sr-only">계정 메뉴 {accountOpen ? "접기" : "펼치기"}</span>
          </button>
        </div>
      </aside>
      {menuOpen && <div className="scrim" aria-hidden="true" onClick={close} />}

      <main className="page">{children}</main>
      {withdrawOpen && <WithdrawDialog onClose={() => setWithdrawOpen(false)} onDone={() => leave("/login?withdrawn=1")} />}
      {passwordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />}
    </div>
  );
}

// 접었다 펼 수 있는 메뉴 묶음. 접은 상태는 이 브라우저에만 기억한다(저장이 막혀 있으면 기억하지 않음).
// 접혀 있는 묶음의 화면으로 이동하면(메일 링크 등) 그 묶음을 다시 편다.
const COLLAPSED_KEY = "nav-collapsed";
function readCollapsed() {
  try {
    return JSON.parse(localStorage.getItem(COLLAPSED_KEY) || "[]");
  } catch {
    return [];
  }
}
function saveCollapsed(id, collapsed) {
  try {
    const rest = readCollapsed().filter((x) => x !== id);
    localStorage.setItem(COLLAPSED_KEY, JSON.stringify(collapsed ? [...rest, id] : rest));
  } catch {
    /* 저장하지 못해도 이번 화면에서는 접고 편다 */
  }
}

function NavGroup({ id, label, paths, children }) {
  const { pathname } = useLocation();
  const [collapsed, setCollapsed] = useState(() => readCollapsed().includes(id));
  const current = paths.some((p) => (p === "/" ? pathname === "/" : pathname.startsWith(p)));
  const open = !collapsed;

  // 이동한 화면이 접힌 묶음 안에 있으면 편다(접은 채로 두면 지금 위치가 메뉴에서 안 보인다)
  useEffect(() => {
    if (current && collapsed) {
      setCollapsed(false);
      saveCollapsed(id, false);
    }
  }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    saveCollapsed(id, next);
  };

  return (
    <div className="nav-group">
      <button type="button" className="nav-label" aria-expanded={open} aria-controls={`nav-${id}`} onClick={toggle}>
        <span>{label}</span>
        <span className={`chevron${open ? " open" : ""}`} aria-hidden="true" />
      </button>
      {open && <div id={`nav-${id}`} className="nav-items">{children}</div>}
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
        done: "비밀번호를 바꿨습니다.",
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

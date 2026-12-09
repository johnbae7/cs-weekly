import { useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, loginPath, startPath } from "./api/client.js";
import Layout from "./components/Layout.jsx";
import ServerUnreachable from "./components/ServerUnreachable.jsx";
import { useIsMobile } from "./hooks/useIsMobile.js";
import AdminUsers from "./pages/AdminUsers.jsx";
import Board from "./pages/Board.jsx";
import Compare from "./pages/Compare.jsx";
import Help from "./pages/Help.jsx";
import Issues from "./pages/Issues.jsx";
import Login from "./pages/Login.jsx";
import OAuthCallback from "./pages/OAuthCallback.jsx";
import { Forgot, ResetPassword } from "./pages/PasswordReset.jsx";
import Pending from "./pages/Pending.jsx";
import ReportDetail from "./pages/ReportDetail.jsx";
import Signup from "./pages/Signup.jsx";
import UploadCreate from "./pages/UploadCreate.jsx";
import { ViewList, ViewReport } from "./pages/View.jsx";
import { useAuthStore } from "./store/authStore.js";
import { restoreFailure, retryDelayMs } from "./utils/sessionRestore.js";

// 화면 이동만 여기서 정한다. 권한 검사는 백엔드가 한다.
// - 로그인 안 됨 → /login (원래 주소를 next로 넘겨 로그인 뒤 돌아온다)
// - 열람 승인 전·거절·비활성 → 안내 화면
// - roles가 있으면 그 역할만, 아니면 게시판으로
// - anyStatus: 열람 승인 전 계정도 볼 수 있는 화면(사용 방법)
// - bare: 사이드바 없이 그리는 화면(열람 전용 /view)
function Protected({ roles, anyStatus, bare, children }) {
  const { token, role, status } = useAuthStore();
  const location = useLocation();
  if (!token) return <Navigate to={loginPath(location.pathname + location.search)} replace />;
  if (status !== "ACTIVE" && !anyStatus) return <Layout><Pending /></Layout>;
  if (roles && !roles.includes(role)) return <Navigate to="/" replace />;
  return bare ? children : <Layout>{children}</Layout>;
}

// 휴대폰에서 수신자가 예전 메일 링크(/reports/{id})로 들어오면 열람 전용 화면으로 넘긴다.
// PC(웹)는 이전과 같은 상세 화면. 작성자·팀장은 어느 폭에서나 상세(검토·관리) 화면
function ReportRoute() {
  const role = useAuthStore((s) => s.role);
  const isMobile = useIsMobile();
  const { id } = useParams();
  return role === "recipient" && isMobile ? <Navigate to={`/view/${id}`} replace /> : <ReportDetail />;
}

// 열람 전용 화면은 휴대폰 전용. PC(웹) 폭에서 열면 이전 화면(사이드바가 있는 게시판·상세)으로 보낸다.
// 메일 링크(/view/{id})는 하나로 두고, 여는 기기에 따라 모양만 다르게 보여 준다
function ViewRoute({ list }) {
  const isMobile = useIsMobile();
  const { id } = useParams();
  if (!isMobile) return <Navigate to={list ? "/" : `/reports/${id}`} replace />;
  return list ? <ViewList /> : <ViewReport />;
}

// 새로고침하면 메모리의 로그인 정보가 사라진다. 로그인 때 서버가 심은 HttpOnly 세션 쿠키로 한 번 되살린다.
// 쿠키는 화면 스크립트가 읽을 수 없고, 접근 토큰은 계속 메모리에만 둔다. 되살리는 동안은 화면을 그리지 않는다.
// 서버에 닿지 못했으면(서버 중지·네트워크 끊김·5xx) 로그인이 풀린 것이 아니므로 로그인 화면으로 보내지 않는다.
// 주소를 그대로 둔 채 안내를 보여 주고 간격을 늘려 가며 다시 시도한다(판정은 utils/sessionRestore.js, 2026-12-07)
function useRestoreSession() {
  const navigate = useNavigate();
  // phase: "restoring"(되살리는 중) → "ready"(화면을 그린다) 또는 "unreachable"(서버에 닿지 못함, 다시 시도한다)
  const [phase, setPhase] = useState(() => (useAuthStore.getState().token ? "ready" : "restoring"));
  const [attempt, setAttempt] = useState(0); // 올리면 다시 시도한다
  const [failures, setFailures] = useState(0); // 서버에 닿지 못한 횟수(자동 재시도 간격을 정한다)
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (phase === "ready") return undefined;
    let alive = true; // 다시 시도하거나 화면이 사라지면 앞선 요청의 결과는 버린다
    setBusy(true);
    api("/auth/session", { method: "POST", redirectOn401: false })
      .then((data) => {
        if (!alive) return;
        useAuthStore.getState().login(data);
        // 설치한 앱(PWA)은 '/'에서 시작한다. 로그인 직후와 같은 첫 화면 규칙을 적용한다(휴대폰 수신자 → /view)
        const reload = performance.getEntriesByType?.("navigation")[0]?.type === "reload";
        const to = startPath(window.location.pathname, data.user?.role, reload);
        if (to !== window.location.pathname) navigate(to, { replace: true });
        setPhase("ready");
      })
      .catch((err) => {
        if (!alive) return;
        if (restoreFailure(err) === "unreachable") {
          setFailures((n) => n + 1);
          setPhase("unreachable");
        } else {
          setPhase("ready"); // 쿠키가 없거나 만료·로그아웃됨: 로그인 화면으로 간다
        }
      })
      .finally(() => {
        if (alive) setBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [attempt]); // eslint-disable-line react-hooks/exhaustive-deps

  // 서버에 닿지 못한 동안에는 버튼을 누르지 않아도 다시 시도한다(5초부터 늘려 60초까지)
  useEffect(() => {
    if (phase !== "unreachable" || busy) return undefined;
    const timer = setTimeout(() => setAttempt((n) => n + 1), retryDelayMs(failures));
    return () => clearTimeout(timer);
  }, [phase, busy, failures]);

  return {
    phase,
    busy,
    retry: () => setAttempt((n) => n + 1),
    // 다시 시도를 그만두고 로그인 화면으로 간다. 진행 중이던 요청의 결과는 버린다(attempt를 올려 앞선 요청을 끊는다)
    toLogin: () => {
      setPhase("ready");
      setAttempt((n) => n + 1);
    },
  };
}

export default function App() {
  const session = useRestoreSession();
  if (session.phase === "restoring") return <p className="muted center restoring">불러오는 중…</p>;
  if (session.phase === "unreachable") {
    return <ServerUnreachable busy={session.busy} onRetry={session.retry} onLogin={session.toLogin} />;
  }
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route path="/forgot" element={<Forgot />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/oauth/callback" element={<OAuthCallback />} />
      <Route path="/" element={<Protected><Board /></Protected>} />
      <Route path="/upload" element={<Protected roles={["uploader"]}><UploadCreate /></Protected>} />
      <Route path="/reports/:id" element={<Protected><ReportRoute /></Protected>} />
      <Route path="/view" element={<Protected bare><ViewRoute list /></Protected>} />
      <Route path="/view/:id" element={<Protected bare><ViewRoute /></Protected>} />
      <Route path="/issues" element={<Protected roles={["reviewer", "recipient"]}><Issues /></Protected>} />
      <Route path="/compare/weeks" element={<Protected><Compare key="weeks" mode="weeks" /></Protected>} />
      <Route path="/compare/months" element={<Protected><Compare key="months" mode="months" /></Protected>} />
      <Route path="/help" element={<Protected anyStatus><Help /></Protected>} />
      <Route path="/admin/users" element={<Protected roles={["reviewer"]}><AdminUsers /></Protected>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

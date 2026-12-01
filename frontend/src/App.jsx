import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { loginPath } from "./api/client.js";
import Layout from "./components/Layout.jsx";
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
import { useAuthStore } from "./store/authStore.js";

// 화면 이동만 여기서 정한다. 권한 검사는 백엔드가 한다.
// - 로그인 안 됨 → /login (원래 주소를 next로 넘겨 로그인 뒤 돌아온다)
// - 열람 승인 전·거절·비활성 → 안내 화면
// - roles가 있으면 그 역할만, 아니면 게시판으로
// - anyStatus: 열람 승인 전 계정도 볼 수 있는 화면(사용 방법)
function Protected({ roles, anyStatus, children }) {
  const { token, role, status } = useAuthStore();
  const location = useLocation();
  if (!token) return <Navigate to={loginPath(location.pathname + location.search)} replace />;
  if (status !== "ACTIVE" && !anyStatus) return <Layout><Pending /></Layout>;
  if (roles && !roles.includes(role)) return <Navigate to="/" replace />;
  return <Layout>{children}</Layout>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route path="/forgot" element={<Forgot />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/oauth/callback" element={<OAuthCallback />} />
      <Route path="/" element={<Protected><Board /></Protected>} />
      <Route path="/upload" element={<Protected roles={["uploader"]}><UploadCreate /></Protected>} />
      <Route path="/reports/:id" element={<Protected><ReportDetail /></Protected>} />
      <Route path="/issues" element={<Protected roles={["reviewer", "recipient"]}><Issues /></Protected>} />
      <Route path="/compare/weeks" element={<Protected><Compare key="weeks" mode="weeks" /></Protected>} />
      <Route path="/compare/months" element={<Protected><Compare key="months" mode="months" /></Protected>} />
      <Route path="/help" element={<Protected anyStatus><Help /></Protected>} />
      <Route path="/admin/users" element={<Protected roles={["reviewer"]}><AdminUsers /></Protected>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

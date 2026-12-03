// Google 로그인에서 돌아오는 화면. 주소의 # 뒤에 실려 온 60초짜리 교환권을 우리 접근 토큰으로 바꾼다.
// # 뒤는 서버로 전송되지 않는다. 읽은 즉시 주소에서 지운다.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, landingPath, safeNext } from "../api/client.js";
import AuthShell from "../components/AuthShell.jsx";
import { useAuthStore } from "../store/authStore.js";

export default function OAuthCallback() {
  const navigate = useNavigate();
  const login = useAuthStore((s) => s.login);
  const [failed, setFailed] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // 개발 모드의 이중 실행으로 교환권을 두 번 쓰지 않게
    started.current = true;
    const params = new URLSearchParams(window.location.hash.slice(1));
    const ticket = params.get("ticket");
    const next = safeNext(params.get("next"));
    window.history.replaceState(null, "", window.location.pathname);
    if (!ticket) {
      setFailed(true);
      return;
    }
    api("/auth/google/exchange", { method: "POST", body: { ticket }, redirectOn401: false })
      .then((data) => {
        login(data);
        navigate(landingPath(next, data.user.role), { replace: true });
      })
      .catch(() => setFailed(true));
  }, [login, navigate]);

  return (
    <AuthShell>
      {failed ? (
        <>
          <h1>로그인하지 못했습니다</h1>
          <p className="muted">Google 로그인을 마치지 못했습니다. 다시 시도해 주십시오.</p>
          <Link className="btn btn-primary btn-block" to="/login">로그인 화면으로</Link>
        </>
      ) : (
        <p className="muted">로그인하는 중…</p>
      )}
    </AuthShell>
  );
}

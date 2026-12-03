// 화면 4. 로그인 — API-01
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, landingPath, safeNext } from "../api/client.js";
import AuthShell from "../components/AuthShell.jsx";
import GoogleButton from "../components/GoogleButton.jsx";
import { useAuthStore } from "../store/authStore.js";

export default function Login() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const login = useAuthStore((s) => s.login);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [challenge, setChallenge] = useState(null); // 검토자 2단계 인증: { ticket, sent_to, expires_in }
  const [code, setCode] = useState("");

  // 메일 링크로 왔으면 로그인 뒤 원래 보고서로 (앱 안의 경로만 허용)
  const next = safeNext(params.get("next"));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api("/auth/login", { method: "POST", body: { email, password }, redirectOn401: false });
      if (data.mfa_required) {
        // 검토자는 메일로 받은 코드를 한 번 더 입력해야 토큰을 받는다
        setChallenge(data);
        setCode("");
        setBusy(false);
        return;
      }
      login(data);
      navigate(landingPath(next, data.user.role), { replace: true });
    } catch (err) {
      setError(err.message); // 실패 문구는 서버가 하나로 준다
      setBusy(false);
    }
  };

  const verify = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api("/auth/login/verify", {
        method: "POST",
        body: { ticket: challenge.ticket, code },
        redirectOn401: false,
      });
      login(data);
      navigate(next, { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  if (challenge) {
    return (
      <AuthShell>
        <form onSubmit={verify}>
          <h1>인증 코드 확인</h1>
          <p className="muted">
            {challenge.sent_to}(으)로 6자리 코드를 보냈습니다. {Math.round(challenge.expires_in / 60)}분 안에 입력해 주십시오.
          </p>
          {error && <p className="alert alert-error" role="alert">{error}</p>}
          <label className="field">
            <span>인증 코드</span>
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              placeholder="6자리 숫자"
              required
              autoFocus
            />
          </label>
          <button type="submit" className="btn btn-primary btn-block" disabled={busy || code.length !== 6}>
            {busy ? "확인하는 중…" : "확인"}
          </button>
          <p className="auth-foot">
            코드를 받지 못했나요?{" "}
            <button type="button" className="link" onClick={() => { setChallenge(null); setError(""); }}>
              다시 로그인
            </button>
          </p>
        </form>
      </AuthShell>
    );
  }

  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>로그인</h1>
        <p className="muted">{next !== "/" ? "로그인하면 보고서로 이동합니다." : "CS보고서를 열람하려면 로그인하십시오."}</p>
        {params.get("withdrawn") && <p className="alert alert-ok" role="status">탈퇴가 처리되었습니다.</p>}
        {params.get("joined") && <p className="alert alert-ok">가입되었습니다. 로그인하십시오.</p>}
        {params.get("reset") && <p className="alert alert-ok">비밀번호를 바꿨습니다. 새 비밀번호로 로그인하십시오.</p>}
        {params.get("oauth_error") && !error && (
          <p className="alert alert-error" role="alert">Google 계정으로 로그인하지 못했습니다. 다시 시도하거나 이메일로 로그인해 주십시오.</p>
        )}
        {error && <p className="alert alert-error" role="alert">{error}</p>}
        <label className="field">
          <span>이메일</span>
          <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" required autoFocus />
        </label>
        <label className="field">
          <span>비밀번호</span>
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
          {busy ? "로그인 중…" : "로그인"}
        </button>
        <GoogleButton next={next} />
        <p className="auth-foot">
          계정이 없으신가요? <Link to="/signup">회원가입</Link> · <Link to="/forgot">비밀번호를 잊으셨나요?</Link>
        </p>
      </form>
    </AuthShell>
  );
}

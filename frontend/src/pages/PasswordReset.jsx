// 비밀번호 찾기: /forgot(메일 요청), /reset-password#ticket=…(메일 링크로 들어와 새 비밀번호 정하기)
// ticket은 주소의 # 뒤에 있어 서버 기록에 남지 않는다. 읽은 뒤 주소에서 지운다.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import AuthShell from "../components/AuthShell.jsx";
import { passwordChecks } from "../constants/password.js";

export function Forgot() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/password/forgot", { method: "POST", body: { email }, redirectOn401: false });
      setDone(true);
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  };

  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>비밀번호 찾기</h1>
        {done ? (
          <>
            <p className="alert alert-ok" role="status">
              가입된 이메일이면 비밀번호를 다시 정하는 링크를 보냈습니다. 메일함(스팸함 포함)을 확인해 주십시오. 링크는 30분 동안 쓸 수 있습니다.
            </p>
            <p className="auth-foot"><Link to="/login">로그인으로 돌아가기</Link></p>
          </>
        ) : (
          <>
            <p className="muted">가입한 이메일을 입력하면 비밀번호를 다시 정하는 링크를 보내 드립니다.</p>
            {error && <p className="alert alert-error" role="alert">{error}</p>}
            <label className="field">
              <span>이메일</span>
              <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" required autoFocus />
            </label>
            <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
              {busy ? "보내는 중…" : "재설정 메일 보내기"}
            </button>
            <p className="auth-foot"><Link to="/login">로그인으로 돌아가기</Link></p>
          </>
        )}
      </form>
    </AuthShell>
  );
}

export function ResetPassword() {
  const navigate = useNavigate();
  // 주소의 # 뒤에서 ticket을 한 번만 읽는다(처음 그릴 때). 효과 안에서 읽으면 개발 모드에서 두 번 실행되어
  // 두 번째에는 이미 주소에서 지운 뒤라 빈 값이 된다
  const [ticket] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get("ticket") ?? "");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const checks = passwordChecks(password);

  useEffect(() => {
    if (ticket) window.history.replaceState(null, "", window.location.pathname); // 주소창·방문 기록에 남기지 않는다
  }, [ticket]);

  const submit = async (e) => {
    e.preventDefault();
    if (checks.some((c) => !c.ok)) return setError("비밀번호 규칙을 확인하십시오.");
    if (password !== confirm) return setError("비밀번호 확인이 일치하지 않습니다.");
    setBusy(true);
    setError("");
    try {
      await api("/auth/password/reset", { method: "POST", body: { ticket, new_password: password }, redirectOn401: false });
      navigate("/login?reset=1", { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>새 비밀번호 정하기</h1>
        {error && <p className="alert alert-error" role="alert">{error}</p>}
        {!ticket && !error && (
          <p className="alert alert-error" role="alert">
            메일의 링크로 들어와야 합니다.
            <br />
            링크가 만료됐다면 다시 요청해 주십시오.
          </p>
        )}
        <label className="field">
          <span>새 비밀번호</span>
          <input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required autoFocus />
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
        <button type="submit" className="btn btn-primary btn-block" disabled={busy || !ticket}>
          {busy ? "변경하는 중…" : "비밀번호 변경"}
        </button>
        <p className="auth-foot"><Link to="/forgot">링크 다시 받기</Link> · <Link to="/login">로그인</Link></p>
      </form>
    </AuthShell>
  );
}

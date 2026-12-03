// 화면 5. 회원가입 — API-17. 역할 선택 칸은 없다(역할·그룹은 팀장이 열람 승인 때 지정).
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import AuthShell from "../components/AuthShell.jsx";
import GoogleButton from "../components/GoogleButton.jsx";
import { passwordChecks } from "../constants/password.js";

export default function Signup() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "", confirm: "", department: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const checks = passwordChecks(form.password);
  const mismatch = form.confirm.length > 0 && form.password !== form.confirm;

  const submit = async (e) => {
    e.preventDefault();
    if (checks.some((c) => !c.ok)) return setError("비밀번호 규칙을 확인하십시오.");
    if (form.password !== form.confirm) return setError("비밀번호 확인이 일치하지 않습니다.");
    setBusy(true);
    setError("");
    try {
      await api("/auth/signup", {
        method: "POST",
        body: { name: form.name, email: form.email, password: form.password, department: form.department || null },
        redirectOn401: false,
      });
      navigate("/login?joined=1", { replace: true });
    } catch (err) {
      const detail = err.errors?.map((x) => x.reason.replace(/^Value error, /, "")).join(" ");
      setError(detail || err.message);
      setBusy(false);
    }
  };

  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>회원가입</h1>
        <p className="muted">가입 후 바로 로그인할 수 있습니다. 보고서는 팀장이 열람을 승인한 뒤 볼 수 있습니다.</p>
        {error && <p className="alert alert-error" role="alert">{error}</p>}
        <label className="field">
          <span>이름</span>
          <input value={form.name} onChange={set("name")} maxLength={50} autoComplete="name" required autoFocus />
          <small className="muted">같은 이름이 이미 있으면 가입되지 않습니다. 그때는 소속이나 구분을 붙여 주십시오(예: 홍길동(CS팀)).</small>
        </label>
        <label className="field">
          <span>이메일</span>
          <input type="email" value={form.email} onChange={set("email")} autoComplete="email" placeholder="name@example.com" required />
        </label>
        <label className="field">
          <span>비밀번호</span>
          <input type="password" value={form.password} onChange={set("password")} autoComplete="new-password" aria-describedby="pw-rules" required />
        </label>
        <ul className="checklist" id="pw-rules">
          {checks.map((c) => (
            <li key={c.label} className={c.ok ? "ok" : ""}>
              {c.label}
              <span className="sr-only">{c.ok ? " 충족" : " 미충족"}</span>
            </li>
          ))}
        </ul>
        <label className="field">
          <span>비밀번호 확인</span>
          <input type="password" value={form.confirm} onChange={set("confirm")} autoComplete="new-password" aria-invalid={mismatch} required />
        </label>
        {mismatch && <p className="alert alert-error">비밀번호 확인이 일치하지 않습니다.</p>}
        <label className="field">
          <span>소속</span>
          <input value={form.department} onChange={set("department")} maxLength={50} placeholder="예: CS팀" list="signup-departments" required />
          <datalist id="signup-departments">
            {["CS팀", "상품·물류", "경영진"].map((d) => <option key={d} value={d} />)}
          </datalist>
        </label>
        <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
          {busy ? "가입 중…" : "가입"}
        </button>
        <GoogleButton label="Google 계정으로 가입" />
        <p className="auth-foot">
          이미 계정이 있으신가요? <Link to="/login">로그인</Link>
        </p>
      </form>
    </AuthShell>
  );
}

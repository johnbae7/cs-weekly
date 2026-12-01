// Google 로그인 버튼. 서버가 Google 로그인을 쓰도록 설정됐을 때만 보인다(GET /api/auth/providers).
// 누르면 서버의 시작 주소로 이동하고, 서버가 Google 로그인 화면으로 보낸다. 비밀값은 화면에 없다.
import { useEffect, useState } from "react";
import { api, safeNext } from "../api/client.js";

export default function GoogleButton({ next = "/", label = "Google 계정으로 로그인" }) {
  const [enabled, setEnabled] = useState(false);
  useEffect(() => {
    api("/auth/providers", { redirectOn401: false }).then((p) => setEnabled(Boolean(p.google))).catch(() => {});
  }, []);
  if (!enabled) return null;

  const start = () => {
    const target = safeNext(next);
    window.location.assign(`/api/auth/google/start${target === "/" ? "" : `?next=${encodeURIComponent(target)}`}`);
  };
  return (
    <>
      <div className="divider"><span>또는</span></div>
      <button type="button" className="btn btn-block btn-google" onClick={start}>
        <span className="g-mark" aria-hidden="true">G</span>
        {label}
      </button>
    </>
  );
}
